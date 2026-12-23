"""Self-tests for the writing-latex skill (stdlib unittest, offline, deterministic)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / "skills" / "writing-latex"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
sys.path.insert(0, str(SCRIPTS))

from latex_io import canon, load_json  # noqa: E402
from tex_build import build_plan, emit_result, extract_contract, run_compare  # noqa: E402
from tex_log import correlate_errors, parse_log  # noqa: E402
from tex_repair import repair_project, verify_repair  # noqa: E402
from tex_rules import normalize_spec  # noqa: E402
from tex_scan import audit_project  # noqa: E402

BS = chr(92)
SAMPLE = ASSETS / "sample_project"
SPEC = normalize_spec(load_json(ASSETS / "spec.json"))


def _tmpdir():
    base = os.environ.get("PUBLIC_TMP") or None
    return tempfile.mkdtemp(prefix="wl-test-", dir=base)


def _write(root, files):
    root = Path(root)
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    return root


def _sample_project(parent):
    dest = Path(parent) / "sample_project"
    shutil.copytree(SAMPLE, dest)
    (dest / "refs_bib.txt").rename(dest / "refs.bib")
    return dest


def _doc(body, preamble=None):
    lines = list(preamble or [BS + "documentclass{article}"])
    lines += [BS + "begin{document}", body, BS + "end{document}"]
    return "\n".join(lines) + "\n"


def _run_cli(*args):
    cmd = [sys.executable, "-B", "-X", "utf8", str(SCRIPTS / "latexcheck.py")] + [str(a) for a in args]
    cp = subprocess.run(cmd, capture_output=True, encoding="utf-8", timeout=120)
    return cp.returncode, cp.stdout + cp.stderr


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(_tmpdir())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.sample = _sample_project(self.tmp)


class SampleAuditTests(_Base):
    def test_sample_audit_counts(self):
        rep = audit_project(str(self.sample), spec=SPEC)
        self.assertEqual(rep["main"], "main.tex")
        self.assertEqual(rep["summary"]["counts"], {"error": 17, "warning": 3, "info": 5})
        self.assertEqual(rep["summary"]["fixable"], 10)
        self.assertEqual(rep["summary"]["manual_errors"], 8)
        self.assertEqual(rep["summary"]["gate"], "blocked")
        self.assertEqual(rep["summary"]["files_scanned"], 3)
        ids = [i["id"] for i in rep["issues"]]
        self.assertEqual(ids[0], "I001")
        self.assertEqual(len(ids), len(set(ids)))

    def test_issue_locations(self):
        rep = audit_project(str(self.sample), spec=SPEC)
        got = {(i["code"], i["file"], i["line"]) for i in rep["issues"]}
        expected = [
            ("TEXT_SPECIAL_CHAR", "sections/methods.tex", 4),
            ("ALIGN_TAB_OUTSIDE", "sections/methods.tex", 5),
            ("CITE_UNDEFINED", "sections/methods.tex", 5),
            ("DOUBLE_SCRIPT", "sections/results.tex", 9),
            ("MATH_DOLLAR_ODD", "sections/results.tex", 12),
            ("ENV_NEEDS_PKG", "sections/results.tex", 3),
            ("TABULAR_TOO_MANY_COLS", "main.tex", 38),
            ("PKG_ORDER_CLEVEREF", "main.tex", 7),
            ("PKG_DUPLICATE", "main.tex", 6),
            ("HARDCODED_REF", "main.tex", 24),
            ("REF_UNDEFINED", "main.tex", 43),
            ("MISSING_END_DOCUMENT", "main.tex", 51),
            ("BIB_ENTRIES_UNUSED", "refs.bib", 8),
        ]
        for want in expected:
            self.assertIn(want, got)
        template = [i for i in rep["issues"] if i["code"] == "TEMPLATE_REQUIRED_MISSING"]
        self.assertEqual(len(template), 3)

    def test_deterministic_across_directories(self):
        rep1 = audit_project(str(self.sample), spec=SPEC)
        copy = _sample_project(self.tmp / "copy")
        rep2 = audit_project(str(copy), spec=SPEC)
        self.assertEqual(canon(rep1), canon(rep2))
        self.assertNotIn(str(self.tmp), canon(rep2))
        out1, out2 = self.tmp / "o1", self.tmp / "o2"
        r1 = repair_project(str(self.sample), spec=SPEC, out_dir=str(out1))
        r2 = repair_project(str(copy), spec=SPEC, out_dir=str(out2))
        self.assertEqual(canon(r1["changes"]), canon(r2["changes"]))
        for name in ("changes.json", "manifest.json", "report.json"):
            self.assertEqual((out1 / name).read_bytes(), (out2 / name).read_bytes())
            self.assertNotIn(str(self.tmp), (out1 / name).read_text("utf-8"))

    def test_repair_verify_and_repaired_content(self):
        out = self.tmp / "out"
        res = repair_project(str(self.sample), spec=SPEC, out_dir=str(out))
        ver = verify_repair(str(out))
        self.assertTrue(ver["ok"], ver["errors"])
        self.assertEqual(ver["checks"], {"manifest_match": True, "replay_match": True,
                                          "no_remaining_fixable": True, "no_introduced_errors": True})
        self.assertEqual(res["post"]["summary"]["counts"]["error"], 5)
        self.assertEqual(res["post"]["summary"]["fixable"], 0)
        self.assertEqual(len(res["changes"]), 10)
        self.assertEqual(res["unapplied"], [])
        rules = [c["rule"] for c in res["changes"]]
        for rule in ("remove_duplicate_package", "append_end_document", "move_after_hyperref", "add_package"):
            self.assertIn(rule, rules)
        text = (out / "repaired" / "main.tex").read_text("utf-8")
        lines = text.split("\n")
        usepkg = BS + "usepackage"
        for pkg in ("amsmath", "booktabs", "siunitx", "graphicx", "cleveref", "hyperref"):
            self.assertEqual(sum(1 for l in lines if l.strip() == usepkg + "{" + pkg + "}"), 1, pkg)
        self.assertLess(lines.index(usepkg + "{hyperref}"), lines.index(usepkg + "{cleveref}"))
        self.assertEqual(lines[-2], BS + "end{document}")
        for name in ("changes.json", "manifest.json", "report.json"):
            self.assertTrue((out / name).is_file())
        self.assertEqual(len(res["manifest"]["files"]), 4)

    def test_verify_detects_tampering(self):
        out = self.tmp / "out"
        repair_project(str(self.sample), spec=SPEC, out_dir=str(out))
        p = out / "repaired" / "main.tex"
        p.write_text(p.read_text("utf-8") + "\n% edited after repair\n", encoding="utf-8")
        ver = verify_repair(str(out))
        self.assertFalse(ver["ok"])
        self.assertFalse(ver["checks"]["manifest_match"])
        self.assertTrue(any("hash or size mismatch" in e for e in ver["errors"]))

    def test_repair_refuses_nonempty_output(self):
        out = self.tmp / "out"
        repair_project(str(self.sample), spec=SPEC, out_dir=str(out))
        with self.assertRaises(ValueError):
            repair_project(str(self.sample), spec=SPEC, out_dir=str(out))
        with self.assertRaises(ValueError):
            repair_project(str(self.sample), spec=SPEC, out_dir=str(self.tmp))


class LogTests(_Base):
    def _report(self):
        files = ["main.tex", "sections/methods.tex", "sections/results.tex"]
        rep = parse_log((ASSETS / "sample_log.txt").read_text("utf-8"), files)
        return correlate_errors(rep, str(self.sample))

    def test_sample_log_counts_and_flags(self):
        rep = self._report()
        self.assertEqual(rep["counts"], {"errors": 14, "root_errors": 11, "cascades": 3, "warnings": 7})
        self.assertTrue(rep["rerun_suggested"])
        self.assertTrue(rep["bibtex_suggested"])
        self.assertEqual(rep["first_root_cause"], "E001")
        self.assertEqual(rep["warning_by_code"], {"CITE_UNDEFINED": 1, "LABEL_DUPLICATE": 1, "NO_BBL": 1,
                                                   "OVERFULL": 1, "REF_UNDEFINED": 1, "RERUN": 1,
                                                   "UNDEFINED_REFERENCES": 1})

    def test_sample_log_attribution(self):
        rep = self._report()
        by_id = {e["id"]: e for e in rep["errors"]}
        self.assertEqual((by_id["E001"]["file"], by_id["E001"]["line"], by_id["E001"]["line_verified"]),
                         ("sections/methods.tex", 4, True))
        self.assertEqual((by_id["E002"]["file"], by_id["E002"]["line"]), ("sections/methods.tex", 5))
        self.assertEqual((by_id["E003"]["file"], by_id["E003"]["line"]), ("sections/results.tex", 3))
        self.assertEqual((by_id["E008"]["file"], by_id["E008"]["line"]), ("main.tex", 35))
        self.assertEqual((by_id["E012"]["file"], by_id["E012"]["line"]), ("main.tex", 44))
        self.assertTrue(by_id["E013"]["cascade"])
        self.assertEqual(by_id["E013"]["cascade_of"], "E012")
        located = [e for e in rep["errors"] if e.get("file") and e.get("line")]
        self.assertEqual(len(located), 12)
        self.assertTrue(all(e.get("line_verified") for e in located))
        self.assertEqual(rep["files_opened"][:1], ["main.tex"])
        self.assertIn("sections/methods.tex", rep["files_opened"])

    def test_file_line_error_format(self):
        text = "This is pdfTeX\n(./main.tex\n./sections/results.tex:3: Environment align undefined.\n" \
               "./sections/results.tex:8: Missing $ inserted.\n)\n./main.tex:12: Undefined control sequence.\n"
        rep = parse_log(text, ["main.tex", "sections/results.tex"])
        es = rep["errors"]
        self.assertEqual([(e["file"], e["line"], e["source"]) for e in es],
                         [("sections/results.tex", 3, "file-line"), ("sections/results.tex", 8, "file-line"),
                          ("main.tex", 12, "file-line")])
        self.assertEqual([e["cascade"] for e in es], [False, True, False])
        self.assertEqual(es[1]["cascade_of"], "E001")
        self.assertEqual(es[2]["cascade_of"], None)

    def test_wrapped_log_line_is_rejoined(self):
        full = "LaTeX Warning: Reference `very:long:label:name:for:wrapping:check' on page 1 undefined on input line 12."
        self.assertGreater(len(full), 79)
        text = "This is pdfTeX\n(./main.tex\n" + full[:79] + "\n" + full[79:] + "\n)\n"
        rep = parse_log(text, ["main.tex"])
        self.assertEqual(rep["warning_by_code"], {"REF_UNDEFINED": 1})
        self.assertEqual(rep["warnings"][0]["key"], "very:long:label:name:for:wrapping:check")
        self.assertEqual(rep["warnings"][0]["file"], "main.tex")


class PlanEmitTests(_Base):
    def test_plan_from_spec_and_magic_comment(self):
        plan = build_plan(str(self.sample), spec=SPEC)
        self.assertEqual((plan["engine"], plan["engine_source"]), ("pdflatex", "spec"))
        self.assertEqual((plan["bib_backend"], plan["bib_source"]), ("bibtex", "bibliography database present"))
        self.assertEqual([s["name"] for s in plan["steps"]],
                         ["diagnose", "bibliography", "build", "resolve-references"])
        self.assertIn("main.pdf", plan["expected_outputs"])
        self.assertEqual(plan["inputs"]["file_count"], 4)
        self.assertTrue(plan["reproducibility"])
        self.assertEqual(plan["latexmk_alternative"]["tool"], "latexmk")
        plan2 = build_plan(str(self.sample))
        self.assertEqual((plan2["engine"], plan2["engine_source"]), ("pdflatex", "magic comment"))

    def test_plan_engine_heuristic_for_fontspec(self):
        root = _write(self.tmp / "p", {"main.tex": _doc("Hi.", [BS + "documentclass{article}",
                                                               BS + "usepackage{fontspec}"])})
        plan = build_plan(str(root))
        self.assertEqual(plan["engine"], "xelatex")
        self.assertTrue(plan["engine_source"].startswith("package heuristic"))
        self.assertEqual((plan["bib_backend"], plan["bib_source"]), ("none", "no bibliography commands found"))
        self.assertEqual([s["name"] for s in plan["steps"]], ["diagnose", "build", "resolve-references"])

    def test_contract_shapes(self):
        c1 = extract_contract({"case_id": "x1", "output_contract": {"a": 1, "b": 2}})
        c2 = extract_contract({"id": "x2", "output_contract": ["a", "b"]})
        c3 = extract_contract({"task_id": "x3", "outputs": [{"name": "a"}, {"field": "b"}]})
        c4 = extract_contract({"case": {"case_id": "x4"}, "output_contract": {"fields": [{"key": "a"}]}})
        c5 = extract_contract({"case_id": "x5"})
        self.assertEqual((c1["case_id"], c1["fields"]), ("x1", ["a", "b"]))
        self.assertEqual((c2["case_id"], c2["fields"]), ("x2", ["a", "b"]))
        self.assertEqual((c3["case_id"], c3["fields"]), ("x3", ["a", "b"]))
        self.assertEqual((c4["case_id"], c4["fields"]), ("x4", ["a"]))
        self.assertEqual((c5["case_id"], c5["fields"]), ("x5", []))

    def _clean(self):
        root = self.tmp / "clean"
        root.mkdir()
        (root / "main.tex").write_text(_doc("Hello."), encoding="utf-8")
        return audit_project(str(root))

    def test_emit_clean_complete(self):
        audit = self._clean()
        self.assertEqual(audit["summary"]["counts"]["error"], 0)
        case = {"case_id": "c-clean", "output_contract": {"status": "s", "summary": "s",
                                                         "unknown_field": "u", "sources": "l"}}
        r = emit_result(case, audit=audit)
        self.assertEqual(r["case_id"], "c-clean")
        self.assertEqual(r["status"], "partial")
        self.assertIsNone(r["unknown_field"])
        self.assertEqual(r["unfilled_contract_fields"], ["unknown_field"])
        self.assertEqual(r["contract_fill"], {"total": 4, "filled": 3, "missing": ["unknown_field"]})
        self.assertEqual(r["contract_warnings"], [])
        self.assertEqual(r["sources"], ["main.tex"])
        self.assertEqual(r["target_artifacts"], ["result.json"])
        r2 = emit_result({"case_id": "c-clean2", "output_contract": ["status", "summary"]}, audit=audit)
        self.assertEqual(r2["status"], "complete")
        self.assertEqual(r2["contract_fill"], {"total": 2, "filled": 2, "missing": []})

    def test_emit_explicit_fields_and_blocked(self):
        out = self.tmp / "out"
        res = repair_project(str(self.sample), spec=SPEC, out_dir=str(out))
        ver = verify_repair(str(out))
        case = {"case_id": "c-blocked", "output_contract": {"change_log": "x", "manual_review": "x",
                                                             "repaired_dir": "x", "flavour": "x"}}
        r = emit_result(case, audit=res["post"], repair=res, verify=ver,
                        fields={"flavour": "vanilla"}, out_path=str(out / "result.json"))
        self.assertEqual(r["status"], "blocked")
        self.assertTrue(r["manual_review"])
        self.assertEqual(r["flavour"], "vanilla")
        self.assertEqual(len(r["changes"]), len(res["changes"]))
        self.assertEqual(r["repaired_dir"]["path"], "repaired/")
        self.assertTrue(r["verification"]["ok"])
        self.assertEqual(r["contract_fill"]["filled"], 4)
        self.assertIn("changes.json", r["target_artifacts"])
        self.assertIn("repaired/", r["target_artifacts"])
        self.assertTrue((out / "result.json").is_file())
        self.assertNotIn(str(self.tmp), (out / "result.json").read_text("utf-8"))
        loaded = load_json(out / "result.json")
        self.assertEqual(loaded["case_id"], "c-blocked")

    def test_compare_naive_vs_full(self):
        log_text = (ASSETS / "sample_log.txt").read_text("utf-8")
        cmp_ = run_compare(str(self.sample), spec=SPEC, log_text=log_text)
        ns, fs = cmp_["naive_static"], cmp_["full_static"]
        self.assertEqual((ns["static_error_count"], ns["located_error_count"]), (2, 0))
        self.assertEqual(ns["codes"], ["ENV_COUNT_MISMATCH", "REF_UNDEFINED"])
        self.assertEqual((fs["static_error_count"], fs["located_error_count"], fs["files_scanned"]), (17, 17, 3))
        self.assertEqual(fs["fixable_count"], 10)
        lg = cmp_["log"]
        self.assertEqual((lg["naive"]["errors"], lg["naive"]["located_errors"]), (1, 0))
        self.assertEqual(lg["naive"]["warnings"], 0)
        full = lg["full"]
        self.assertEqual((full["errors"], full["root_errors"], full["cascades"], full["warnings"]), (14, 11, 3, 7))
        self.assertEqual(full["located_errors"], 12)
        self.assertEqual(lg["delta"]["errors_found"], 13)
        self.assertEqual(lg["delta"]["root_causes"], 10)
        self.assertEqual(lg["delta"]["cascades_separated"], 3)
        self.assertEqual(lg["delta"]["warnings_found"], 7)
        self.assertEqual(lg["delta"]["located_errors"], 12)
        self.assertEqual(cmp_["delta"], {"static_errors_found": 15, "located_errors": 17, "files_scanned": 2})


class CliTests(_Base):
    def test_cli_check_and_repair_flow(self):
        rc, out = _run_cli("check", "--project", self.sample, "--spec", ASSETS / "spec.json")
        self.assertEqual(rc, 1)
        self.assertIn("gate: blocked", out)
        outdir = self.tmp / "rep"
        rc, out = _run_cli("repair", "--project", self.sample, "--spec", ASSETS / "spec.json", "--out", outdir, "--verify")
        self.assertEqual(rc, 0, out)
        self.assertIn("verify: ok=True", out)
        rc, out = _run_cli("verify", "--out", outdir)
        self.assertEqual(rc, 0)
        casep = self.tmp / "case.json"
        casep.write_text(json.dumps({"case_id": "cli-demo", "output_contract":
                                     ["fixed_project_dir", "build_plan", "log_findings", "mystery"]}), encoding="utf-8")
        resultp = self.tmp / "result.json"
        rc, out = _run_cli("emit", "--case", casep, "--out", resultp, "--repair-out", outdir,
                           "--log", ASSETS / "sample_log.txt", "--spec", ASSETS / "spec.json")
        self.assertEqual(rc, 0, out)
        data = json.loads(resultp.read_text("utf-8"))
        self.assertEqual(data["case_id"], "cli-demo")
        self.assertEqual(data["status"], "blocked")
        self.assertEqual(data["contract_fill"], {"total": 4, "filled": 3, "missing": ["mystery"]})
        self.assertIsNone(data["mystery"])
        self.assertEqual(data["fixed_project_dir"]["path"], "repaired/")
        self.assertTrue(data["log_findings"]["rerun_suggested"])
        self.assertIn("main.bbl", data["build_plan"]["expected_outputs"])
        self.assertNotIn(str(self.tmp), resultp.read_text("utf-8"))

    def test_cli_warning_gate_and_clean(self):
        root = _write(self.tmp / "warn", {"main.tex": _doc("See " + BS + "ref{nope}.")})
        rc, out = _run_cli("check", "--project", root)
        self.assertEqual(rc, 0, out)
        self.assertIn("gate: warnings", out)
        rc, out = _run_cli("check", "--project", root, "--fail-on", "warning")
        self.assertEqual(rc, 3, out)
        clean = _write(self.tmp / "ok", {"main.tex": _doc("Hello.")})
        rc, out = _run_cli("check", "--project", clean, "--fail-on", "warning")
        self.assertEqual(rc, 0, out)
        rc, out = _run_cli("plan", "--project", clean)
        self.assertEqual(rc, 0, out)
        self.assertIn("pdflatex", out)

    def test_cli_bad_inputs(self):
        rc, out = _run_cli("check", "--project", self.tmp / "does-not-exist")
        self.assertEqual(rc, 2)
        self.assertIn("error:", out)
        bad = self.tmp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        rc, out = _run_cli("check", "--project", self.sample, "--spec", bad)
        self.assertEqual(rc, 2)
        rc, out = _run_cli("plan", "--project", self.sample, "--main", "nope.tex")
        self.assertEqual(rc, 2)
        rc, out = _run_cli("emit", "--case", bad, "--out", self.tmp / "r.json")
        self.assertEqual(rc, 2)
        rc, out = _run_cli("verify", "--out", self.tmp / "missing-out")
        self.assertEqual(rc, 2)
        rc, out = _run_cli("log", "--log", self.tmp / "missing.log")
        self.assertEqual(rc, 2)


class EdgeCaseTests(_Base):
    def test_lexer_masks_verbatim_urls_and_comments(self):
        body = "\n".join([
            BS + "section{Intro}",
            "Text with " + BS + "url{https://example.invalid/a_b} and " + BS + "verb|a_b_c| and 50" + BS + "% done.",
            "% " + BS + "begin{itemize} and $unclosed in a comment",
            BS + "begin{verbatim}",
            BS + "begin{itemize} $ x_1_2 & " + BS + "end{tabular}",
            BS + "end{verbatim}",
            BS + "begin{lstlisting}",
            "code_x = $a_b",
            BS + "end{lstlisting}",
        ])
        root = _write(self.tmp / "lex", {"main.tex": _doc(body, [BS + "documentclass{article}",
                                                                    BS + "usepackage{listings}"])})
        rep = audit_project(str(root))
        codes = {i["code"] for i in rep["issues"]}
        self.assertFalse(codes & {"TEXT_SPECIAL_CHAR", "ENV_UNCLOSED", "ENV_MISMATCH_END", "ENV_UNMATCHED_END",
                                  "MATH_DOLLAR_ODD", "ALIGN_TAB_OUTSIDE", "DOUBLE_SCRIPT"})
        self.assertEqual(rep["summary"]["counts"]["error"], 0)

    def test_structure_and_math_edges(self):
        body = "\n".join([
            BS + "section{A}",
            "$x^2^3$ and $a_1_2$ and $b^2_3$",
            BS + "begin{itemize}",
            BS + "item one",
            BS + "end{enumerate}",
        ])
        root = _write(self.tmp / "edge", {"main.tex": _doc(body)})
        rep = audit_project(str(root))
        doubles = [i for i in rep["issues"] if i["code"] == "DOUBLE_SCRIPT"]
        self.assertEqual([i["line"] for i in doubles], [4, 4])
        env_issues = [i for i in rep["issues"] if i["code"].startswith("ENV_")]
        self.assertTrue(any(i["line"] == 7 for i in env_issues))
        root2 = _write(self.tmp / "edge2", {"main.tex": _doc(BS + "begin{center}\ncentred")})
        rep2 = audit_project(str(root2))
        unclosed = [i for i in rep2["issues"] if i["code"] == "ENV_UNCLOSED"]
        self.assertEqual(len(unclosed), 1)
        self.assertEqual(unclosed[0]["line"], 3)
        root3 = _write(self.tmp / "edge3", {"main.tex": _doc("unbalanced {brace and a_b & c")})
        codes3 = {i["code"] for i in audit_project(str(root3))["issues"]}
        self.assertIn("BRACE_UNCLOSED", codes3)
        self.assertIn("TEXT_SPECIAL_CHAR", codes3)

    def test_bib_citations_and_duplicate_keys(self):
        root = self.tmp / "bib"
        main = _doc("\n".join([BS + "cite{ok2020,missing2020}", BS + "bibliography{refs}"]))
        bib = "@article{ok2020,\n  title={T},\n  year={2020}\n}\n@article{ok2020,\n  title={Dup},\n  year={2021}\n}\n"
        _write(root, {"main.tex": main, "refs.bib": bib})
        rep = audit_project(str(root))
        codes = [(i["code"], i["file"], i["line"]) for i in rep["issues"] if i["severity"] in ("error", "warning")]
        self.assertIn(("BIB_DUPLICATE_KEY", "refs.bib", 5), codes)
        self.assertIn(("CITE_UNDEFINED", "main.tex", 3), codes)
        root2 = self.tmp / "bib2"
        _write(root2, {"main.tex": _doc(BS + "cite{a2020} " + BS + "bibliography{nope}")})
        codes2 = {i["code"] for i in audit_project(str(root2))["issues"]}
        self.assertIn("BIB_MISSING", codes2)

    def test_include_graphics_and_template_spec(self):
        root = self.tmp / "inc"
        main = _doc("\n".join([BS + "input{sections/a}", BS + "includegraphics{figs/missing}", BS + "usepackage{float}"]))
        _write(root, {"main.tex": main, "sections/a.tex": "Text with " + BS + "label{x}.\n",
                      "orphan.tex": "No body.\n", "figs/present.png": b"\x89PNG\r\n"})
        spec = {"required_sections": ["Conclusion"], "required_packages": ["amsmath"],
                "forbidden_packages": ["float"], "required_files": ["data.csv"]}
        rep = audit_project(str(root), spec=spec)
        codes = {i["code"] for i in rep["issues"]}
        for want in ("GRAPHICS_MISSING", "UNREACHABLE_TEX", "TEMPLATE_REQUIRED_MISSING",
                     "TEMPLATE_FORBIDDEN_PACKAGE", "LABEL_UNUSED"):
            self.assertIn(want, codes)
        req_missing = [i for i in rep["issues"] if i["code"] == "TEMPLATE_REQUIRED_MISSING"]
        self.assertEqual(len(req_missing), 3)
        self.assertEqual(rep["spec"]["required_sections"], ["Conclusion"])

    def test_invalid_spec_reports_template_invalid(self):
        with self.assertRaises(ValueError):
            normalize_spec({"required_sections": 5})
        rep = audit_project(str(self.sample), spec={"required_sections": 5})
        self.assertIn("TEMPLATE_INVALID", {i["code"] for i in rep["issues"]})

    def test_encoding_bom_crlf_preserved_in_repair(self):
        root = self.tmp / "enc"
        root.mkdir()
        lines = [BS + "documentclass{article}", BS + "usepackage{graphicx}", BS + "usepackage{graphicx}",
                 BS + "begin{document}", "Hi.", BS + "end{document}"]
        raw = b"\xef\xbb\xbf" + ("\r\n".join(lines) + "\r\n").encode("utf-8")
        (root / "main.tex").write_bytes(raw)
        rep = audit_project(str(root))
        self.assertEqual(rep["summary"]["counts"]["error"], 0)
        self.assertEqual(rep["summary"]["fixable"], 1)
        out = self.tmp / "enc-out"
        res = repair_project(str(root), out_dir=str(out))
        data = (out / "repaired" / "main.tex").read_bytes()
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(data.count(b"\r\n"), 5)
        self.assertEqual(data.count(b"\n"), 5)
        self.assertEqual(len(res["changes"]), 1)
        self.assertEqual(res["changes"][0]["rule"], "remove_duplicate_package")
        self.assertTrue(verify_repair(str(out))["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
