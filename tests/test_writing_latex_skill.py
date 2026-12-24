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
from tex_build import (build_plan, build_references_report, emit_result, extract_contract,  # noqa: E402
                       fill_result, render_report, run_compare)
from latexcheck import attempt_compile, build_parser  # noqa: E402
from tex_log import correlate_errors, parse_log  # noqa: E402
from tex_repair import repair_project, verify_repair  # noqa: E402
from tex_rules import normalize_spec  # noqa: E402
from tex_scan import audit_project  # noqa: E402
from tex_write import (brief_digest, build_writing_report, compact_writing, compose_project,  # noqa: E402
                       extract_constraints, gather_materials, render_brief)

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
        self.assertEqual(rep["summary"]["fixable"], 12)
        self.assertEqual(rep["summary"]["manual_errors"], 6)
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
        self.assertEqual(res["post"]["summary"]["counts"]["error"], 3)
        self.assertEqual(res["post"]["summary"]["fixable"], 0)
        self.assertEqual(res["post"]["summary"]["manual_errors"], 3)
        self.assertEqual(len(res["changes"]), 12)
        self.assertEqual(res["unapplied"], [])
        rules = [c["rule"] for c in res["changes"]]
        for rule in ("escape_text_special", "escape_alignment_tab", "remove_duplicate_package",
                     "append_end_document", "move_after_hyperref", "add_package"):
            self.assertIn(rule, rules)
        methods = (out / "repaired" / "sections" / "methods.tex").read_text("utf-8")
        self.assertIn("sample" + BS + "_id", methods)
        self.assertIn("ethanol " + BS + "& dried", methods)
        self.assertNotIn("sample_id", methods)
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
        self.assertEqual(fs["fixable_count"], 12)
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



class ReferenceAndContractTests(_Base):
    def test_references_report(self):
        rep = audit_project(str(self.sample), spec=SPEC)
        rr = build_references_report(rep)
        self.assertFalse(rr["consistent"])
        self.assertEqual(rr["bib_keys"], ["alpha2024", "beta2024"])
        self.assertEqual([c["key"] for c in rr["undefined_citations"]], ["ghost2024"])
        self.assertEqual([r["key"] for r in rr["undefined_references"]], ["tab:missing"])
        self.assertEqual([d["key"] for d in rr["duplicate_labels"]], ["sec:intro"])
        self.assertEqual(rr["unused_bib_entries"], ["beta2024"])
        self.assertEqual(rr["unused_labels"], ["sec:intro", "sec:methods"])
        self.assertEqual(rr["undefined_citations"][0]["file"], "sections/methods.tex")

    def test_contract_schema_wrapper_and_nested_pools(self):
        c = extract_contract({"case": {"id": "nested-1", "data": {"output_contract": {
            "type": "object", "required": ["a", "c"], "properties": {"a": {}, "b": {}}}}}})
        self.assertEqual((c["case_id"], c["fields"]), ("nested-1", ["a", "b", "c"]))
        c2 = extract_contract({"task_id": "t2", "input": {"deliverables": {
            "fields": ["change_log"], "required": ["summary"]}}})
        self.assertEqual((c2["case_id"], c2["fields"]), ("t2", ["change_log", "summary"]))

    def test_fill_result_merges_and_keeps_case_id(self):
        audit = audit_project(str(_write(self.tmp / "clean2", {"main.tex": _doc("Hello.")})))
        r = emit_result({"case_id": "fill-1", "output_contract": ["change_log", "mystery"]}, audit=audit)
        self.assertEqual(r["status"], "partial")
        updated = fill_result(r, {"mystery": "answer", "case_id": "hijack", "extra_note": 7})
        self.assertEqual(updated["case_id"], "fill-1")
        self.assertEqual(updated["mystery"], "answer")
        self.assertEqual(updated["extra_note"], 7)
        self.assertEqual(updated["status"], "complete")
        self.assertEqual(updated["contract_fill"], {"total": 3, "filled": 3, "missing": []})
        self.assertTrue(any("case_id is preserved" in w for w in updated["contract_warnings"]))
        self.assertIn("## Automatic changes", render_report(updated))


class ErrorKindTests(_Base):
    def test_log_error_kinds_and_hints(self):
        rep = parse_log((ASSETS / "sample_log.txt").read_text("utf-8"),
                        ["main.tex", "sections/methods.tex", "sections/results.tex"])
        self.assertEqual(rep["error_by_kind"], {"fatal": 2, "math_mode": 2, "math_script": 1,
                                                "table": 2, "undefined_command": 6,
                                                "undefined_environment": 1})
        kinds = {e["id"]: e.get("kind") for e in rep["errors"]}
        self.assertEqual(kinds["E003"], "undefined_environment")
        self.assertEqual(kinds["E006"], "math_script")
        self.assertTrue(all(e.get("hint") for e in rep["errors"]))

    def test_run_minimal_embedded_clean(self):
        inp = self.tmp / "input"
        inp.mkdir()
        tex = _doc("Hello.")
        (inp / "case.json").write_text(json.dumps({"case_id": "kind-1", "tex": tex}), encoding="utf-8")
        (inp / "task.md").write_text("task", encoding="utf-8")
        out, work = self.tmp / "output", self.tmp / "work"
        rc, text = _run_cli("run", "--case", inp / "case.json", "--task", inp / "task.md",
                            "--output", out, "--work", work, "--no-compile")
        self.assertEqual(rc, 0, text)
        data = load_json(out / "result.json")
        self.assertEqual(data["status"], "complete")
        self.assertIsNone(data["log"])
        self.assertTrue(data["verification"]["ok"])
        self.assertIn("No compiler log was supplied", " ".join(data["uncertainty"]))
        self.assertTrue((out / "references.json").is_file())
        self.assertIn("references.json", data["target_artifacts"])


class RunFlowTests(_Base):
    def _flow(self, inp, extra=None, out=None, work=None):
        out = Path(out) if out else self.tmp / "output"
        work = Path(work) if work else self.tmp / "work"
        args = ["run", "--case", inp / "case.json", "--task", inp / "task.md",
                "--output", out, "--work", work, "--no-compile"] + list(extra or [])
        rc, text = _run_cli(*args)
        return rc, text, out, work

    def _sample_input(self, case):
        inp = self.tmp / "input"
        inp.mkdir()
        proj = inp / "project"
        shutil.copytree(SAMPLE, proj)
        (proj / "refs_bib.txt").rename(proj / "refs.bib")
        shutil.copyfile(ASSETS / "spec.json", inp / "spec.json")
        shutil.copyfile(ASSETS / "sample_log.txt", inp / "main.log")
        (inp / "task.md").write_text("# task\n", encoding="utf-8")
        (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")
        return inp

    def test_run_end_to_end_sample_contract(self):
        case = {"case_id": "run-demo", "output_contract": {
            "repaired_project_dir": "path", "change_log": "list", "verification_report": "obj",
            "build_plan": "obj", "log_findings": "obj", "references_report": "obj",
            "issue_list": "list", "summary": "obj"}}
        inp = self._sample_input(case)
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        res = load_json(out / "result.json")
        self.assertEqual((res["case_id"], res["status"], res["summary"]["gate"]),
                         ("run-demo", "blocked", "blocked"))
        self.assertEqual(res["contract_fill"], {"total": 8, "filled": 8, "missing": []})
        self.assertEqual(res["unfilled_contract_fields"], [])
        self.assertEqual(len(res["changes"]), 12)
        self.assertEqual(res["repaired_project_dir"]["path"], "repaired/")
        self.assertEqual(res["repaired_project_dir"]["file_count"], 4)
        self.assertEqual(res["repaired_project_dir"]["modified_files"],
                         ["main.tex", "sections/methods.tex"])
        self.assertTrue(res["verification"]["ok"])
        self.assertEqual(res["verification"]["checks"],
                         {"manifest_match": True, "replay_match": True,
                          "no_remaining_fixable": True, "no_introduced_errors": True})
        self.assertEqual(res["log"]["counts"],
                         {"errors": 14, "root_errors": 11, "cascades": 3, "warnings": 7})
        self.assertEqual(res["log"]["source"], "main.log")
        self.assertEqual(len(res["log_findings"]["errors"]), 14)
        self.assertEqual(res["log_findings"]["counts"]["errors"], 14)
        self.assertEqual(res["log"]["errors"][0]["kind"], "math_mode")
        self.assertFalse(res["references_report"]["consistent"])
        self.assertEqual(res["references_report"]["unused_bib_entries"], ["beta2024"])
        self.assertTrue(res["issue_list"])
        self.assertEqual(res["build_plan"]["engine"], "pdflatex")
        self.assertIn("main.pdf", res["build_plan"]["expected_outputs"])
        self.assertFalse(res["compile"]["attempted"])
        self.assertIn("no-compile", res["compile"]["reason"])
        self.assertEqual(res["inputs"]["main"], "main.tex")
        self.assertEqual(res["inputs"]["spec_source"], "spec.json")
        self.assertEqual(res["inputs"]["log"], "main.log")
        self.assertEqual(res["inputs"]["project_files"],
                         ["main.tex", "refs.bib", "sections/methods.tex", "sections/results.tex"])
        self.assertEqual(res["hand_edits"]["count"], 0)
        self.assertIsNone(res["hand_edits"]["file"])
        self.assertIn(BS + "end{document}", res["tex"])
        self.assertNotIn(str(self.tmp), (out / "result.json").read_text("utf-8"))
        self.assertNotIn(str(self.tmp), (out / "report.md").read_text("utf-8"))
        for rel in ("result.json", "report.md", "audit.json", "plan.json", "references.json",
                    "log_report.json", "compile.json", "changes.json", "manifest.json",
                    "report.json", "repaired/main.tex", "repaired/sections/methods.tex"):
            self.assertTrue((out / rel).is_file(), rel)
        self.assertEqual(sorted(res["target_artifacts"]), sorted([
            "audit.json", "changes.json", "compile.json", "log_report.json", "manifest.json",
            "plan.json", "references.json", "repaired/", "report.json", "report.md",
            "result.json", "writing_report.json"]))
        self.assertTrue((out / "writing_report.json").is_file())
        self.assertEqual(load_json(out / "writing_report.json")["schema"], "writing-latex/writing/1")
        self.assertEqual(load_json(out / "manifest.json")["file_count"], 4)
        self.assertEqual(load_json(out / "audit.json")["summary"]["counts"]["error"], 3)
        report = (out / "report.md").read_text("utf-8")
        self.assertIn("## Automatic changes", report)
        self.assertIn("## Compiler log", report)
        self.assertIn("## References", report)

    def test_run_embedded_single_string_nested_contract_rerun_and_fill(self):
        tex = "\n".join([BS + "documentclass{article}", BS + "begin{document}",
                          BS + "section{Intro}", "Value sample_id here.", BS + "end{document}"]) + "\n"
        case = {"case_id": "emb-1", "task": "Review this manuscript.",
                "tex": tex,
                "log": "This is pdfTeX, Version 3.14\n(./main.tex\n! Missing $ inserted.\n"
                       "l.4 Value sample_id here.\n)\n",
                "spec": {"required_sections": ["Intro"]},
                "output_contract": {"type": "object", "properties": {
                    "repaired_project_dir": {}, "change_log": {}, "log_findings": {},
                    "build_plan": {}, "mystery": {}}}}
        inp = self.tmp / "input"
        inp.mkdir()
        (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")
        (inp / "task.md").write_text("# task\n", encoding="utf-8")
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        res = load_json(out / "result.json")
        self.assertEqual((res["case_id"], res["status"]), ("emb-1", "partial"))
        self.assertEqual(res["unfilled_contract_fields"], ["mystery"])
        self.assertEqual(res["inputs"]["project_source"], "embedded in case.json")
        self.assertEqual(res["inputs"]["embedded_files"], ["main.tex"])
        repaired = (out / "repaired" / "main.tex").read_text("utf-8")
        self.assertIn("sample" + BS + "_id", repaired)
        self.assertEqual([c["rule"] for c in res["changes"]], ["escape_text_special"])
        self.assertEqual(res["log"]["errors"][0]["file"], "main.tex")
        self.assertEqual(res["log"]["errors"][0]["line"], 4)
        self.assertEqual(res["log"]["errors"][0]["kind"], "math_mode")
        self.assertTrue(res["log"]["errors"][0]["line_verified"])
        self.assertTrue(res["repaired_project_dir"]["verified"])
        self.assertEqual(res["references"]["citation_count"], 0)
        self.assertTrue(res["references"]["consistent"])
        # rerun without edits: baseline verification still passes and no hand edits are claimed
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        res2 = load_json(out / "result.json")
        self.assertEqual(res2["hand_edits"]["count"], 0)
        self.assertTrue(res2["verification"]["ok"])
        self.assertTrue(res2["verification"]["checks"]["replay_match"])
        self.assertFalse((out / "hand_edits.json").exists())
        # patch the unfilled field through the fill command
        fields = self.tmp / "fields.json"
        fields.write_text(json.dumps({"mystery": "filled by hand", "case_id": "hijack"}), encoding="utf-8")
        rc, text = _run_cli("fill", "--result", out / "result.json", "--fields", fields)
        self.assertEqual(rc, 0, text)
        filled = load_json(out / "result.json")
        self.assertEqual(filled["case_id"], "emb-1")
        self.assertEqual(filled["mystery"], "filled by hand")
        self.assertEqual(filled["status"], "complete")
        self.assertEqual(filled["contract_fill"], {"total": 5, "filled": 5, "missing": []})
        self.assertTrue(any("case_id is preserved" in w for w in filled["contract_warnings"]))
        self.assertNotIn("Contract field(s) left null", (out / "report.md").read_text("utf-8"))

    def test_run_invalid_and_missing_case_resilient(self):
        inp = self.tmp / "badinput"
        inp.mkdir()
        (inp / "case.json").write_text("{not json", encoding="utf-8")
        (inp / "task.md").write_text("task", encoding="utf-8")
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        res = load_json(out / "result.json")
        self.assertEqual((res["case_id"], res["status"], res["summary"]["gate"]),
                         ("unknown", "blocked", "blocked"))
        self.assertEqual([m["code"] for m in res["manual_review"]], ["MAIN_NOT_FOUND"])
        self.assertTrue(any("could not be parsed" in u for u in res["uncertainty"]))
        self.assertTrue(any("MAIN_NOT_FOUND" in u for u in res["uncertainty"]))
        self.assertFalse((out / "repaired").exists())
        self.assertFalse((out / "hand_edits.json").exists())
        for rel in res["target_artifacts"]:
            self.assertTrue((out / rel).is_file(), rel)
        self.assertEqual(res["target_artifacts"],
                         ["audit.json", "compile.json", "report.md", "result.json"])
        # missing case file and empty input directory
        empty = self.tmp / "emptyinput"
        empty.mkdir()
        rc, text, out2, work2 = self._flow(empty, out=self.tmp / "output2", work=self.tmp / "work2")
        self.assertEqual(rc, 0, text)
        res2 = load_json(out2 / "result.json")
        self.assertEqual(res2["case_id"], "unknown")
        self.assertTrue(any("was not found" in u for u in res2["uncertainty"]))
        self.assertTrue(any("report.md" == a for a in res2["target_artifacts"]))

    def test_run_hand_edit_adoption(self):
        case = {"case_id": "hand-demo",
                "output_contract": ["change_log", "hand_edits", "verification_report", "summary"]}
        inp = self._sample_input(case)
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        first = load_json(out / "result.json")
        self.assertEqual(first["status"], "blocked")
        self.assertEqual(first["hand_edits"]["count"], 0)
        self.assertFalse((out / "hand_edits.json").exists())
        p_results = out / "repaired" / "sections" / "results.tex"
        t1 = p_results.read_bytes().decode("utf-8")
        self.assertIn("x__i = 1", t1)
        t1 = t1.replace("x__i = 1", "x_{i} = 1").replace("$E = mc^2.", "$E = mc^2$.")
        p_results.write_bytes(t1.encode("utf-8"))
        p_main = out / "repaired" / "main.tex"
        t2 = p_main.read_bytes().decode("utf-8")
        row = "Control & 0.10 & Baseline & Extra " + BS + BS
        self.assertIn(row, t2)
        t2 = t2.replace(row, "Control & 0.10 & Extra " + BS + BS)
        p_main.write_bytes(t2.encode("utf-8"))
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        res = load_json(out / "result.json")
        self.assertEqual(res["hand_edits"]["count"], 2)
        self.assertEqual(res["hand_edits"]["files"], ["main.tex", "sections/results.tex"])
        self.assertEqual(res["hand_edits"]["file"], "hand_edits.json")
        self.assertTrue(res["verification"]["ok"])
        self.assertEqual(res["verification"]["checks"],
                         {"verification_ran": True, "hand_edits_adopted": True,
                          "no_remaining_fixable": True, "no_introduced_errors": True,
                          "manifest_regenerated": True})
        self.assertEqual(res["status"], "complete")
        self.assertEqual(res["summary"]["gate"], "warnings")
        self.assertEqual(res["contract_fill"], {"total": 4, "filled": 4, "missing": []})
        self.assertEqual(res["summary"]["changes_applied"], 12)
        manifest_mod = [f["path"] for f in load_json(out / "manifest.json")["files"] if f["modified"]]
        self.assertEqual(manifest_mod, ["main.tex", "sections/methods.tex", "sections/results.tex"])
        hd = load_json(out / "hand_edits.json")
        self.assertEqual(len(hd["files"]), 2)
        by_file = {f["file"]: f for f in hd["files"]}
        self.assertEqual(by_file["sections/results.tex"]["lines_added"], 2)
        self.assertEqual(by_file["sections/results.tex"]["lines_removed"], 2)
        self.assertTrue(any(l.startswith("+") and "x_{i}" in l
                            for l in by_file["sections/results.tex"]["diff"]))
        self.assertFalse(by_file["main.tex"]["binary"])
        manifest = load_json(out / "manifest.json")
        self.assertEqual(manifest["hand_edited_files"], ["main.tex", "sections/results.tex"])
        changes_doc = load_json(out / "changes.json")
        self.assertEqual(changes_doc["hand_edited_files"], ["main.tex", "sections/results.tex"])
        self.assertEqual(len(changes_doc["changes"]), 12)
        self.assertIn("hand_edits.json", res["target_artifacts"])
        self.assertTrue(any("manually edited" in n for n in res["uncertainty"]))
        self.assertTrue(res["hand_edits"]["detected"])

    def test_run_resources_yaml_and_explicit_project(self):
        inp = self.tmp / "input"
        inp.mkdir()
        mat = inp / "materials"
        _write(mat, {"main.tex": _doc(BS + "section{Intro}\nValue sample_id here."),
                     "refs.bib": "@article{a2020,\n  title={T},\n  year={2020}\n}\n"})
        (inp / "resources.yaml").write_text(
            "resources:\n  - materials/main.tex\n  - materials/refs.bib\n", encoding="utf-8")
        (inp / "case.json").write_text(json.dumps(
            {"case_id": "res-1", "output_contract": ["repaired_project_dir", "change_log"]}), encoding="utf-8")
        (inp / "task.md").write_text("task", encoding="utf-8")
        rc, text, out, work = self._flow(inp)
        self.assertEqual(rc, 0, text)
        res = load_json(out / "result.json")
        self.assertEqual(res["inputs"]["resources_yaml"], "resources.yaml")
        self.assertEqual(res["inputs"]["project_files"], ["main.tex", "refs.bib"])
        self.assertEqual(res["inputs"]["main"], "main.tex")
        self.assertEqual(res["status"], "complete")
        self.assertEqual([c["rule"] for c in res["changes"]], ["escape_text_special"])
        self.assertIn("materials/main.tex", res["inputs"]["materials"])
        self.assertIsInstance(res["writing"]["source_mapping"]["number_map"], list)
        self.assertFalse((out / "repaired" / "resources.yaml").exists())
        # explicit --project override
        other = self.tmp / "explicit"
        _write(other, {"main.tex": _doc("Value other_id here.")})
        rc, text, out2, work2 = self._flow(
            inp, extra=["--project", other], out=self.tmp / "output-e", work=self.tmp / "work-e")
        self.assertEqual(rc, 0, text)
        res2 = load_json(out2 / "result.json")
        self.assertEqual(res2["inputs"]["project_source"], "explicit --project directory")
        self.assertEqual(res2["inputs"]["project_files"], ["main.tex"])
        self.assertIn("other" + BS + "_id", (out2 / "repaired" / "main.tex").read_text("utf-8"))

    def test_run_defaults_and_compile_skipped(self):
        args = build_parser().parse_args(["run"])
        self.assertEqual((args.case, args.task, args.output, args.work, args.no_compile),
                         ("/input/case.json", "/input/task.md", "/app/output", "/app/work", False))
        args2 = build_parser().parse_args(["fill", "--fields", "fields.json"])
        self.assertEqual(args2.result, "/app/output/result.json")



class AuthoringTests(_Base):
    def _plan(self):
        return {
            "language": "en", "title": "Synthetic Sample", "author": "Tester",
            "abstract": {"en": "We report 1,250 samples and a 4.5 percent gain."},
            "packages": ["hyperref", "booktabs"],
            "sections": [
                {"title": "Introduction",
                 "paragraphs": ["Prior work used 1,250 samples " + BS + "cite{a2024}."],
                 "subsections": [{"title": "Scope", "paragraphs": ["Only one dataset is used."]}]},
                {"title": "Method",
                 "paragraphs": ["See Table" + BS + "ref{tab:r} and Eq.~(1)."],
                 "equations": [{"latex": "E = mc^2", "label": "eq:e"}],
                 "tables": [{"caption": "Results", "label": "tab:r", "header": ["Name", "Value"],
                             "rows": [["alpha", "12"], ["beta", "7"]]}]},
                {"title": "Results", "paragraphs": ["Numbers equal 42.0 exactly."]}],
            "bibliography": {"backend": "bibtex", "style": "plain", "file": "refs", "entries": [
                {"type": "article", "key": "a2024", "author": "Alpha, A.", "title": "Synthetic",
                 "journal": "J. Ex.", "year": "2024"}]}}

    def test_compose_then_audit_clean_and_deterministic(self):
        out1, out2 = self.tmp / "c1", self.tmp / "c2"
        s1 = compose_project(self._plan(), out1)
        s2 = compose_project(self._plan(), out2)
        self.assertEqual(s1["schema"], "writing-latex/compose/1")
        self.assertEqual(s1["counts"]["sections"], 3)
        self.assertEqual(s1["counts"]["subsections"], 1)
        self.assertEqual(s1["counts"]["tables"], 1)
        self.assertEqual(s1["counts"]["equations"], 1)
        self.assertEqual(s1["counts"]["citation_keys"], ["a2024"])
        self.assertEqual(s1["bib_backend"], "bibtex")
        self.assertEqual(s1["files"], ["main.tex", "refs.bib"])
        for rel in s1["files"]:
            self.assertEqual((out1 / rel).read_bytes(), (out2 / rel).read_bytes())
        text = (out1 / "main.tex").read_text("utf-8")
        self.assertIn(BS + "begin{document}", text)
        self.assertIn(BS + "end{document}", text)
        self.assertIn("4.5 percent", text)
        self.assertIn(BS + "cite{a2024}", text)
        self.assertTrue((out1 / "main.tex").read_bytes().endswith(b"\n"))
        rep = audit_project(str(out1))
        self.assertEqual(rep["main"], "main.tex")
        self.assertEqual(rep["summary"]["counts"]["error"], 0)
        self.assertEqual(rep["summary"]["gate"], "clean")
        self.assertEqual(rep["summary"]["files_scanned"], 1)
        missing = build_writing_report(str(out1), {"main": None})
        self.assertIsNone(missing["ok"])
        self.assertIsNone(missing["source_mapping"])

    def test_writing_report_constraints_numbers_and_provenance(self):
        out = self.tmp / "w"
        compose_project(self._plan(), out)
        audit = audit_project(str(out))
        case = {"limits": {"words": 5, "abstract_words": 3}}
        task = "Write at most 5 words in total and at most 3 words in the abstract."
        constraints = extract_constraints(case, task, None)
        scopes = sorted((c["source"], c["scope"], c["limit"]) for c in constraints)
        self.assertIn(("case.json:limits/abstract_words", "abstract", 3), scopes)
        self.assertIn(("case.json:limits/words", "total", 5), scopes)
        self.assertEqual(len([c for c in constraints if c["limit"] == 5]), 1)
        materials = "The pilot used 1,250 samples and a 4.5 percent gain. Capacity was 42.0 units."
        report = build_writing_report(str(out), audit, constraints=constraints, materials_text=materials)
        self.assertEqual(report["schema"], "writing-latex/writing/1")
        wc = report["word_count"]
        self.assertGreater(wc["total_words"], 5)
        self.assertGreater(wc["abstract"], 3)
        self.assertEqual(report["language"], "en")
        self.assertEqual(report["counts"]["tables"], 1)
        self.assertEqual(report["counts"]["equations"], 1)
        self.assertEqual(report["counts"]["citations"], 1)
        self.assertEqual(report["citations"]["undefined"], [])
        failed = [c["name"] for c in report["checks"] if not c["passed"]]
        self.assertTrue(any(n.startswith("constraint_") for n in failed))
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["constraint_checks"]), 2)
        self.assertTrue(all(not c["passed"] for c in report["constraint_checks"]))
        unv = [u["number"] for u in report["numbers"]["unverified"]]
        self.assertNotIn("1,250", unv)
        self.assertNotIn("4.5", unv)
        self.assertIn("12", unv)
        self.assertTrue(report["source_mapping"]["verified_ratio"] > 0)
        self.assertTrue(any(c["name"] == "has_abstract" and c["passed"] for c in report["checks"]))
        weak = build_writing_report(str(out), audit, constraints=[], materials_text=materials)
        self.assertTrue(weak["ok"])
        comp = compact_writing(weak)
        self.assertEqual(comp["word_count"], weak["word_count"])
        self.assertEqual(comp["numbers"]["total"], weak["numbers"]["total"])
        self.assertNotIn("numbers_total", comp)


    def test_cli_brief_compose_writing(self):
        inp = self.tmp / "cliinput"
        inp.mkdir()
        (inp / "materials.txt").write_text(
            "The pilot used 1,250 samples and a 4.5 percent gain. Capacity was 42.0 units.",
            encoding="utf-8")
        (inp / "task.md").write_text("Write a short article of at most 120 words.", encoding="utf-8")
        (inp / "case.json").write_text(json.dumps(
            {"case_id": "cli-1", "output_contract": ["main_tex", "fact_source_map"],
             "limits": {"words": 120}}), encoding="utf-8")
        digest_path = self.tmp / "digest.json"
        rc, text = _run_cli("brief", "--case", inp / "case.json", "--task", inp / "task.md",
                            "--input-dir", inp, "--json", digest_path)
        self.assertEqual(rc, 0, text)
        self.assertIn("writing-latex brief", text)
        digest = load_json(digest_path)
        self.assertEqual(digest["schema"], "writing-latex/brief/1")
        self.assertEqual(digest["case_id"], "cli-1")
        self.assertEqual(digest["contract"]["fields"], ["main_tex", "fact_source_map"])
        self.assertIn("materials.txt", digest["materials"])
        self.assertEqual(digest["constraints"][0]["limit"], 120)
        self.assertTrue(digest["next_steps"])
        self.assertIn("brief", render_brief(digest))
        plan_path = self.tmp / "plan.json"
        plan_path.write_text(json.dumps(self._plan()), encoding="utf-8")
        proj = self.tmp / "composed"
        sum_path = self.tmp / "compose_summary.json"
        rc, text = _run_cli("compose", "--plan", plan_path, "--out", proj, "--json", sum_path)
        self.assertEqual(rc, 0, text)
        self.assertIn("compose: wrote 2 file(s)", text)
        self.assertEqual(load_json(sum_path)["files"], ["main.tex", "refs.bib"])
        self.assertTrue((proj / "main.tex").is_file())
        small_case = self.tmp / "small_case.json"
        small_case.write_text(json.dumps({"case_id": "cli-small", "limits": {"words": 5}}),
                              encoding="utf-8")
        wr_path = self.tmp / "writing.json"
        rc, text = _run_cli("writing", "--project", proj, "--materials", inp / "materials.txt",
                            "--case", small_case, "--task", inp / "task.md", "--json", wr_path)
        self.assertEqual(rc, 1, text)
        self.assertIn("writing: ok=False", text)
        wr = load_json(wr_path)
        self.assertEqual(wr["schema"], "writing-latex/writing/1")
        unv = [u["number"] for u in wr["numbers"]["unverified"]]
        self.assertIn("12", unv)
        self.assertNotIn("1,250", unv)
        self.assertNotIn("4.5", unv)
        self.assertFalse(wr["constraint_checks"][0]["passed"])
        plan_path.write_text(json.dumps({"main": "../escape.tex", "sections": []}), encoding="utf-8")
        rc, text = _run_cli("compose", "--plan", plan_path, "--out", self.tmp / "bad")
        self.assertEqual(rc, 2, text)
        self.assertIn("error:", text)

    def test_run_authored_deliverables_adoption_contract_and_determinism(self):
        inp = self.tmp / "authinput"
        inp.mkdir()
        (inp / "task.md").write_text(
            "Write a short article of at most 120 words from materials.txt.", encoding="utf-8")
        (inp / "materials.txt").write_text(
            "The pilot used 1,250 samples and a 4.5 percent gain. Capacity was 42.0 units.",
            encoding="utf-8")
        case = {"case_id": "auth-1",
                "output_contract": ["main", "main_tex", "fact_source_map", "word_count",
                                    "constraint_checks", "summary"],
                "limits": {"words": 120, "abstract_words": 60}}
        (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")
        out1, work1 = self.tmp / "out1", self.tmp / "work1"
        compose_project(self._plan(), out1 / "repaired")
        base_args = ["run", "--case", inp / "case.json", "--task", inp / "task.md",
                     "--input-dir", inp, "--no-compile"]
        rc, text = _run_cli(*base_args, "--output", out1, "--work", work1)
        self.assertEqual(rc, 0, text)
        res = load_json(out1 / "result.json")
        self.assertEqual((res["status"], res["summary"]["gate"]), ("complete", "clean"))
        self.assertEqual(res["contract_fill"], {"total": 6, "filled": 6, "missing": []})
        self.assertEqual(res["inputs"]["delivery_mode"], "authored_deliverables")
        self.assertEqual(res["inputs"]["project_files"], ["main.tex", "refs.bib"])
        self.assertEqual(res["main"], "main.tex")
        self.assertTrue(res["main_tex"].startswith(BS + "documentclass"))
        self.assertIsInstance(res["word_count"], int)
        self.assertGreater(res["fact_source_map"]["numbers_total"], 0)
        self.assertEqual(len(res["constraint_checks"]), 2)
        self.assertTrue(all(c["passed"] for c in res["constraint_checks"]))
        self.assertTrue(res["verification"]["ok"])
        self.assertEqual(res["verification"]["checks"],
                         {"verification_ran": True, "delivered_project_audited": True,
                          "no_remaining_fixable": True, "no_blocking_errors": True,
                          "manifest_generated": True})
        self.assertFalse(res["compile"]["attempted"])
        self.assertEqual(res["compile"]["reason"], "real compilation was skipped (--no-compile)")
        self.assertEqual(res["changes"], [])
        self.assertEqual(res["inputs"]["materials"], ["materials.txt"])
        for name in ("audit.json", "changes.json", "compile.json", "manifest.json", "plan.json",
                     "references.json", "report.json", "report.md", "result.json",
                     "writing_report.json", "repaired/main.tex", "repaired/refs.bib"):
            self.assertTrue((out1 / name).is_file(), name)
        self.assertEqual(load_json(out1 / "changes.json")["delivery_mode"], "authored_deliverables")
        self.assertIn("writing_report.json", res["target_artifacts"])
        self.assertTrue(res["writing"]["ok"])
        self.assertEqual(load_json(out1 / "manifest.json")["file_count"], 2)
        out2, work2 = self.tmp / "out2", self.tmp / "work2"
        compose_project(self._plan(), out2 / "repaired")
        rc2, text2 = _run_cli(*base_args, "--output", out2, "--work", work2)
        self.assertEqual(rc2, 0, text2)
        self.assertEqual((out1 / "result.json").read_bytes(), (out2 / "result.json").read_bytes())

    def test_attempt_compile_deterministic_keys_without_tools(self):
        from unittest import mock
        plan = {"engine": "pdflatex", "main": "main.tex", "jobname": "main",
                "bib_backend": "none", "steps": []}
        out, work = self.tmp / "cout", self.tmp / "cwork"
        with mock.patch("latexcheck.shutil.which", return_value=None):
            r1, lr1 = attempt_compile(str(self.sample), plan, str(out), str(work))
            r2, lr2 = attempt_compile(str(self.sample), plan, str(out), str(work))
        self.assertFalse(r1["attempted"])
        self.assertFalse(r1["succeeded"])
        self.assertEqual(r1["reason"], "tools not found in PATH: pdflatex")
        self.assertNotIn("duration_seconds", r1)
        self.assertEqual(sorted(r1.keys()), sorted([
            "attempted", "engine", "engine_used", "engine_note", "engine_version", "bib_backend",
            "bib_note", "reason", "steps_run", "passes", "returncodes", "succeeded", "pdf_produced",
            "log_file", "pdf_file", "log_summary"]))
        self.assertEqual(r1, r2)
        self.assertIsNone(lr1)


class IncrementalTests(_Base):
    def test_auto_fill_expanded_mappings(self):
        from tex_build import auto_fill
        ctx = {
            "case_id": "c1", "status": "complete", "summary": {"case_id": "c1"},
            "verification": {"ran": True, "ok": True}, "changes": [], "target_artifacts": ["result.json"],
            "repaired": {"path": "repaired/"}, "sources": ["main.tex"],
            "plan": {"toolchain": {"packages": ["amsmath"], "documentclass": "article"}, "engine": "xelatex"},
            "log": {"counts": {"errors": 0}},
            "environment": {"engine": "xelatex", "documentclass": "article",
                            "engine_version": "pdfTeX, Version 3.14"},
            "manual_review": [], "uncertainty": [], "result_envelope": {"case_id": "c1"},
            "references": None,
            "issues": [{"code": "X", "severity": "warning", "file": "a.tex", "line": 1, "message": "m"}],
            "compile": {"attempted": True, "pdf_file": "out/main.pdf"},
            "hand_edits": None, "tex": "DELIVERED", "main_tex_path": "repaired/main.tex",
            "main_file": "main.tex",
            "writing": {"ok": True, "language": "en", "title": "T",
                        "word_count": {"total_words": 100, "abstract": 20, "chars": 500},
                        "abstract_text": "ABS", "counts": {"tables": 1, "figures": 2, "equations": 0},
                        "sections": [{"title": "Intro", "words": 50}],
                        "constraint_checks": [{"passed": True}], "required_sections": ["Intro"],
                        "checks": [{"name": "has_title", "passed": True}],
                        "citations": {"cite_keys": ["k1"], "undefined": []},
                        "numbers": {"total": 3, "verified": 2, "unverified": ["99"]},
                        "source_mapping": {"number_map": [{"number": 1}], "citation_map": [],
                                           "section_map": [], "materials_files": ["m.txt"],
                                           "tables": [{"file": "main.tex", "line": 3}]}},
        }
        self.assertEqual(auto_fill("source_tex", ctx), ("DELIVERED", True))
        self.assertEqual(auto_fill("manuscript_content", ctx), ("DELIVERED", True))
        self.assertEqual(auto_fill("sources", ctx), (["main.tex"], True))
        self.assertEqual(auto_fill("source_trace", ctx)[1], True)
        self.assertEqual(auto_fill("source_trace", ctx)[0]["number_map"], [{"number": 1}])
        self.assertEqual(auto_fill("title", ctx), ("T", True))
        self.assertEqual(auto_fill("abstract", ctx), ("ABS", True))
        self.assertEqual(auto_fill("language", ctx), ("en", True))
        self.assertEqual(auto_fill("word_count", ctx), (100, True))
        self.assertEqual(auto_fill("word_count_limit", ctx), (100, True))
        self.assertEqual(auto_fill("abstract_word_count", ctx), (20, True))
        self.assertEqual(auto_fill("word_count_details", ctx)[0]["total"], 100)
        self.assertEqual(auto_fill("section_word_counts", ctx), ([{"title": "Intro", "words": 50}], True))
        self.assertEqual(auto_fill("words_per_section", ctx), ([{"title": "Intro", "words": 50}], True))
        self.assertEqual(auto_fill("document_class", ctx), ("article", True))
        self.assertEqual(auto_fill("packages", ctx), (["amsmath"], True))
        self.assertEqual(auto_fill("engine_version", ctx), ("pdfTeX, Version 3.14", True))
        self.assertEqual(auto_fill("pdf_file", ctx), ("out/main.pdf", True))
        self.assertEqual(auto_fill("tables", ctx)[0], {"count": 1, "locations": [{"file": "main.tex", "line": 3}]})
        self.assertEqual(auto_fill("warnings", ctx)[0][0]["code"], "X")
        self.assertEqual(auto_fill("requirements", ctx)[0]["required_sections"], ["Intro"])
        self.assertEqual(auto_fill("checklist", ctx)[0]["writing_checks"][0]["name"], "has_title")
        self.assertEqual(auto_fill("self_check", ctx), ({"ran": True, "ok": True}, True))
        self.assertEqual(auto_fill("reproduction_steps", ctx)[0]["engine"], "xelatex")
        self.assertEqual(auto_fill("unknown_field", ctx), (None, False))
        self.assertEqual(auto_fill("mystery", ctx), (None, False))
        bare = dict(ctx, writing=None)
        self.assertEqual(auto_fill("title", bare), (None, False))
        self.assertEqual(auto_fill("word_count_limit", bare), (None, False))
        self.assertEqual(auto_fill("document_class", bare), ("article", True))
        self.assertEqual(auto_fill("bibtex", ctx), (None, False))
        self.assertEqual(auto_fill("pdflatex", ctx), (None, False))
        self.assertEqual(auto_fill("engine_version", bare), ("pdfTeX, Version 3.14", True))

    def test_constraint_extraction_nested_list_range_and_chinese(self):
        nested = extract_constraints({"limits": {"words": {"max": 120, "min": 80}}}, "", None)
        self.assertEqual(sorted((c["source"], c["op"], c["kind"], c["limit"]) for c in nested), [
            ("case.json:limits/words/max", "max", "words", 120),
            ("case.json:limits/words/min", "min", "words", 80)])
        rng = extract_constraints({}, "Write 80-120 words in total.", None)
        self.assertEqual(sorted((c["op"], c["kind"], c["limit"], c["scope"]) for c in rng), [
            ("max", "words", 120, "total"), ("min", "words", 80, "total")])
        lst = extract_constraints({"constraints": [
            {"metric": "abstract words", "max": 150},
            {"field": "title", "unit": "chars", "limit": 90}]}, "", None)
        trips = [(c["source"], c["scope"], c["op"], c["kind"], c["limit"]) for c in lst]
        self.assertIn(("case.json:constraints[0]/max", "abstract", "max", "words", 150), trips)
        self.assertIn(("case.json:constraints[1]/limit", "total", "max", "chars", 90), trips)
        en = extract_constraints({}, "The abstract must be at most 200 words and the main text at most 500 words.", None)
        self.assertEqual(sorted((c["scope"], c["limit"]) for c in en), [("abstract", 200), ("total", 500)])
        zh = extract_constraints({}, "摘要不超过200字，正文不少于100字。", None)
        self.assertEqual(sorted((c["scope"], c["op"], c["kind"], c["limit"]) for c in zh), [
            ("abstract", "max", "chars", 200), ("total", "min", "chars", 100)])
        zh2 = extract_constraints({}, "正文不少于100字，总字数不超过500字。", None)
        self.assertEqual(sorted((c["scope"], c["op"], c["limit"]) for c in zh2), [
            ("total", "max", 500), ("total", "min", 100)])

    def test_writing_report_bibliography_excluded_and_itemized_mapping(self):
        root = self.tmp / "p"
        root.mkdir()
        body = "\n".join([
            BS + "title{Synthetic Title}",
            BS + "begin{document}",
            BS + "maketitle",
            BS + "begin{abstract}",
            "This abstract reports 42 samples.",
            BS + "end{abstract}",
            BS + "section{Introduction}",
            "Body text uses 1,250 samples" + BS + "cite{alpha2024}.",
            BS + "begin{thebibliography}{9}",
            BS + "bibitem{alpha2024} Alpha, A. " + " ".join(["padding"] * 60) + ".",
            BS + "end{thebibliography}",
            BS + "end{document}",
        ])
        (root / "main.tex").write_text(_doc(body), encoding="utf-8")
        audit = audit_project(str(root))
        materials = "The pilot used 1,250 samples. Capacity was 42 units."
        rep = build_writing_report(
            str(root), audit, materials_text=materials, materials_files=["materials.txt"],
            materials_sources=[{"label": "materials.txt", "start": 0, "end": len(materials)}])
        self.assertEqual(rep["title"], "Synthetic Title")
        self.assertEqual(rep["abstract_text"], "This abstract reports 42 samples.")
        self.assertLess(rep["word_count"]["total_words"], 60)
        sm = rep["source_mapping"]
        self.assertEqual(sm["materials_files"], ["materials.txt"])
        nm = {e["number"]: e for e in sm["number_map"]}
        self.assertTrue(nm["1250"]["verified"])
        self.assertIn("materials.txt", nm["1250"]["sources"])
        self.assertTrue(nm["1250"]["occurrences"])
        cm = {e["key"]: e for e in sm["citation_map"]}
        self.assertTrue(cm["alpha2024"]["defined"])
        self.assertEqual(cm["alpha2024"]["defined_in"], {"source": "bibitem"})
        self.assertTrue(cm["alpha2024"]["occurrences"])
        self.assertEqual(sm["section_map"][0]["title"], "Introduction")
        comp = compact_writing(rep)
        self.assertEqual(comp["title"], "Synthetic Title")
        self.assertEqual(comp["abstract_text"], "This abstract reports 42 samples.")
        self.assertIn("number_map", comp["source_mapping"])

    def test_parse_engine_version_and_report_writing_section(self):
        from latexcheck import parse_engine_version
        banner = "This is pdfTeX, Version 3.141592653-2.6-1.40.25 (TeX Live 2023) (preloaded format=pdflatex)"
        self.assertEqual(parse_engine_version(banner),
                         "pdfTeX, Version 3.141592653-2.6-1.40.25 (TeX Live 2023)")
        self.assertEqual(parse_engine_version("This is XeTeX, Version 3.141592653-2.6-0.999996"),
                         "XeTeX, Version 3.141592653-2.6-0.999996")
        self.assertIsNone(parse_engine_version("no banner here"))
        self.assertIsNone(parse_engine_version(None))
        res = emit_result(
            {"case_id": "inc-1"},
            compiled={"attempted": False, "succeeded": False, "reason": "tools missing",
                      "engine_version": "pdfTeX, Version 9"},
            extra={"writing": {
                "ok": False, "language": "en", "title": "T",
                "word_count": {"total_words": 150, "abstract": 20, "chars": 700},
                "constraint_checks": [{"scope": "total", "op": "max", "kind": "words", "observed": 150,
                                       "limit": 120, "passed": False, "source": "task text"}],
                "checks": [{"name": "has_title", "passed": False, "detail": "missing title"}],
                "citations": {"cite_keys": [], "undefined": []},
                "numbers": {"total": 1, "verified": 0, "unverified": ["99"]},
                "source_mapping": {"number_map": [], "citation_map": [], "section_map": [],
                                   "materials_files": []}}})
        self.assertEqual(res["environment"]["engine_version"], "pdfTeX, Version 9")
        self.assertTrue(any("Writing checks failed" in u and "has_title" in u for u in res["uncertainty"]))
        text = render_report(res)
        self.assertIn("## Writing checks", text)
        self.assertIn("constraint total max words: observed 150, limit 120 -> FAIL", text)
        self.assertIn("failed check: has_title (missing title)", text)
        self.assertIn("- ok: False", text)
        bare = render_report({"status": "partial", "uncertainty": []})
        self.assertIn("## Writing checks", bare)
        self.assertIn("no writing report was built", bare)


if __name__ == "__main__":
    unittest.main(verbosity=2)
