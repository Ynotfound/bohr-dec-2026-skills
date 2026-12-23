"""Tests for the slides-edit skill (stdlib only, deterministic).

All decks, source text and plans used here are synthetic (fictional demo) and built
from skills/slides-edit/assets; no official case or real paper is included.
Run: python -B -m unittest discover -s tests -p "test_slides_edit_skill.py" -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "slides-edit"
SCRIPTS = SKILL / "scripts"
ASSETS = SKILL / "assets"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import se_check as C  # noqa: E402
import se_plan as PL  # noqa: E402
import se_pptx as S  # noqa: E402

SLIDES = str(SCRIPTS / "slides_edit.py")
SPEC = str(ASSETS / "sample_deck_spec.json")


def run_cli(*args):
    cp = subprocess.run([sys.executable, "-B", "-X", "utf8", SLIDES] + [str(a) for a in args],
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf8")
    return cp.returncode, cp.stdout, cp.stderr


def jload(path):
    with open(str(path), "r", encoding="utf8") as fh:
        return json.load(fh)


def jdump(path, obj):
    with open(str(path), "w", encoding="utf8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)


def issue_codes(ver):
    return [i.get("code") for i in ver.get("issues", [])]


def check_by_id(ver, cid):
    return next(c for c in ver["checks"] if c["id"] == cid)


def make_case(root, template=True, overrides=None, plan_edits=None):
    case_dir = Path(root) / "case"
    case_dir.mkdir(parents=True, exist_ok=True)
    S.build_sample_decks(str(case_dir), SPEC)
    shutil.copyfile(str(ASSETS / "sample_source.md"), str(case_dir / "sample_source.md"))
    plan = jload(ASSETS / "sample_plan.json")
    if plan_edits:
        plan_edits(plan)
    jdump(case_dir / "sample_plan.json", plan)
    case = jload(ASSETS / "sample_case.json")
    if overrides:
        case.update(overrides)
    if not template:
        case.pop("template_pptx", None)
        tpl = case_dir / "template.pptx"
        if tpl.exists():
            tpl.unlink()
    jdump(case_dir / "case.json", case)
    return case_dir


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="setest-"))

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)


class SampleAndTemplateTest(TmpCase):
    def test_sample_decks_are_deterministic_and_synthetic(self):
        d1, d2 = self.tmp / "a", self.tmp / "b"
        r1 = S.build_sample_decks(str(d1), SPEC)
        r2 = S.build_sample_decks(str(d2), SPEC)
        for key in ("template", "starting"):
            b1 = Path(r1[key]).read_bytes()
            b2 = Path(r2[key]).read_bytes()
            self.assertEqual(b1, b2)
            self.assertEqual(S.sha(b1), r1[key + "_sha256"])
        st = S.summary(S.Deck.from_file(r1["starting"]))
        self.assertEqual(len(st["slides"]), 6)
        self.assertIn("Arial", st["explicit_fonts"])
        self.assertTrue(all(not s["notes"] for s in st["slides"]))
        self.assertEqual({s["layout_name"] for s in st["slides"]}, {"Title Slide", "Title and Content"})
        self.assertEqual(len(st["slides"][0]["pictures"]), 1)
        self.assertGreater(max(len(b) for b in st["slides"][1]["body"]), 200)
        tpl = S.Deck.from_file(r1["template"])
        self.assertEqual(len(S.summary(tpl)["slides"]), 0)
        self.assertEqual(S.template_meta(tpl)["size"], {"cx": 12192000, "cy": 6858000})

    def test_inspect_cli_reports_starting_deck(self):
        case_dir = make_case(self.tmp)
        rc, out, err = run_cli("inspect", case_dir / "starting.pptx")
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        self.assertEqual(len(info["slides"]), 6)
        self.assertIn("Arial", info["explicit_fonts"])
        self.assertEqual(info["slides"][0]["pictures"], 1)
        self.assertTrue(all(s["notes_chars"] == 0 for s in info["slides"]))
        self.assertTrue(any(not s["has_sldnum"] for s in info["slides"]))

    def test_set_slot_text_is_pure_and_edits_title(self):
        res = S.build_sample_decks(str(self.tmp / "decks"), SPEC)
        deck = S.Deck.from_file(res["starting"])
        p1 = S.pres_entries(deck)[0]["part"]
        before = deck.parts[p1]
        new_b, meta = S.set_slot_text(before, S.TITLE_TYPES, ["Rewritten synthetic title"])
        self.assertTrue(meta["slot_found"])
        self.assertTrue(meta["changed"])
        self.assertEqual(deck.parts[p1], before)
        deck.put(p1, new_b)
        title, _body = S.slide_content(S.parse_slide(deck, p1)[0])
        self.assertEqual(title, "Rewritten synthetic title")

    def test_adapt_to_template_keeps_template_class_hashes(self):
        res = S.build_sample_decks(str(self.tmp / "decks"), SPEC)
        base = S.Deck.from_file(res["starting"])
        tpl = S.Deck.from_file(res["template"])
        self.assertNotEqual(S.class_hashes(base), S.class_hashes(tpl))
        adapted, report = S.adapt_to_template(base, tpl)
        self.assertTrue(report["adapted"])
        self.assertEqual(S.class_hashes(adapted), S.class_hashes(tpl))
        self.assertEqual(report["restyled_slides"], [1, 2, 3, 4, 5, 6])
        self.assertIn("Calibri", report["theme_fonts"])
        self.assertEqual(len(report["slide_layouts"]), 6)
        self.assertEqual(S.summary(adapted)["explicit_fonts"], [])
        self.assertEqual(S.slide_size(adapted), S.slide_size(tpl))


class PlanAndTextTest(TmpCase):
    def test_trace_numbers_compression_and_sentence_split(self):
        src = "The HPC-2 electrode retained 87.3% after 1200 cycles at 1.0 A g-1."
        ok = PL.trace_numbers("HPC-2 retained 87.3% after 1200 cycles at 1.0 A g-1", src)
        self.assertEqual(ok["issues"], [])
        self.assertEqual({t["value"] for t in ok["traced"]}, {"87.3", "1200", "1.0"})
        self.assertTrue(all(t["trace"] == "source" for t in ok["traced"]))
        rounded = PL.trace_numbers("retained 87% after 1200 cycles", src)
        self.assertEqual(rounded["issues"][0]["kind"], "rounding_from_source")
        self.assertEqual(rounded["issues"][0]["source_value"], "87.3")
        unsupported = PL.trace_numbers("efficiency reached 55.5%", src)
        self.assertEqual(unsupported["issues"][0]["kind"], "unsupported_number")
        base = PL.trace_numbers("the draft reported 42.0 units", src, "draft value 42.0 units")
        self.assertEqual(base["issues"], [])
        self.assertEqual(base["traced"][0]["trace"], "baseline")
        sents = PL.split_sentences("We report HPC-2. It delivered 312 mAh g-1 at 0.2 A g-1. Next step.")
        self.assertEqual(len(sents), 3)
        self.assertEqual(len(PL.split_sentences("Loading was approx. 5 mg. Next step.")), 2)
        long = ("Hierarchical porous carbon electrodes were tested in coin cells with a single "
                "electrolyte, while pouch cells remain untested and long-term stability is unknown.")
        cut = PL.compress_text(long, 60)
        self.assertLessEqual(len(cut), 60)
        self.assertTrue(cut.endswith("\u2026"))
        self.assertEqual(PL.compress_text("short text", 60), "short text")

    def test_validate_plan_detects_constraint_and_quote_errors(self):
        case_dir = make_case(self.tmp)
        lc = PL.load_case(str(case_dir))
        src = PL.read_source(lc["source"])
        base_slides = S.summary(S.Deck.from_file(lc["starting_deck"]))["slides"]
        plan = jload(ASSETS / "sample_plan.json")
        good = PL.validate_plan(plan, lc["constraints"], len(base_slides), src["flat"], base_slides)
        self.assertTrue(good["ok"])
        self.assertEqual(good["error_count"], 0)
        self.assertEqual(good["final_slide_count"], 5)
        self.assertGreaterEqual(good["evidence_count"], 5)
        bad = json.loads(json.dumps(plan))
        bad["slides"][0]["bullets"].append("x" * 200)
        bad["slides"][1]["evidence"][0]["quote"] = "This sentence is not in the synthetic source."
        bad["slides"].append({"slide": 1, "action": "keep"})
        res = PL.validate_plan(bad, lc["constraints"], len(base_slides), src["flat"], base_slides)
        self.assertFalse(res["ok"])
        codes = [i["code"] for i in res["issues"]]
        for code in ("bullet_too_long", "quote_not_in_source", "duplicate_source_slide"):
            self.assertIn(code, codes)

    def test_auto_plan_is_valid_for_sample_constraints(self):
        case_dir = make_case(self.tmp)
        lc = PL.load_case(str(case_dir))
        src = PL.read_source(lc["source"])
        base_slides = S.summary(S.Deck.from_file(lc["starting_deck"]))["slides"]
        auto = PL.build_auto_plan(src["text"], base_slides, lc["constraints"], source_meta=src)
        self.assertEqual(auto["schema"], PL.SCHEMA)
        self.assertEqual(auto.get("mode"), "auto")
        res = PL.validate_plan(auto, lc["constraints"], len(base_slides), src["flat"], base_slides)
        self.assertTrue(res["ok"], res["issues"][:5])
        self.assertEqual(res["final_slide_count"], 5)
        self.assertGreaterEqual(res["evidence_count"], 5)


class EndToEndTest(TmpCase):
    def test_manual_run_ok_and_outputs_verified(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        payload = json.loads(stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["verification_ok"])
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["warnings"], 0)
        result = jload(out / "result.json")
        self.assertEqual(result["case_id"], "slides-edit-synthetic-001")
        self.assertEqual(result["plan_source"], "manual")
        self.assertTrue(result["template_applied"])
        contract = jload(case_dir / "case.json")["output_contract"]["required_fields"]
        for field in contract:
            self.assertIn(field, result)
            self.assertIsNotNone(result[field], field)
        self.assertTrue(result["verification"]["ok"])
        self.assertEqual(len(result["verification"]["checks"]), 15)
        for rel in result["deliverables"].values():
            self.assertTrue((out / rel).is_file(), rel)
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        recs = S.summary(deck)["slides"]
        self.assertEqual(len(recs), 5)
        self.assertTrue(all(len(s["notes"]) >= 60 for s in recs))
        self.assertTrue(all(s["title"] for s in recs))
        self.assertTrue(all(len(s["body"]) <= 4 for s in recs))
        versions = jload(out / "versions.json")
        ids = [(v["id"], v["kind"]) for v in versions["versions"]]
        self.assertEqual(ids, [("v001", "baseline"), ("v002", "template_adapted"), ("v003", "final")])
        deck_sha = S.sha((out / "deck.pptx").read_bytes())
        self.assertEqual(versions["current"], "v003")
        self.assertEqual(versions["versions"][-1]["sha256"], deck_sha)
        diff = jload(out / "diff.json")
        self.assertEqual(diff["final_sha256"], deck_sha)
        self.assertEqual(diff["baseline_sha256"], versions["versions"][0]["sha256"])
        keep_pages = [p for p in diff["pages"] if p["action"] == "keep"]
        self.assertEqual(len(keep_pages), 1)
        self.assertTrue(keep_pages[0]["final_present"])
        self.assertFalse(keep_pages[0]["title_changed"] or keep_pages[0]["bullets_changed"])
        outline = jload(out / "outline.json")
        self.assertEqual(len(outline["slides"]), 5)
        self.assertEqual([o["title"] for o in outline["slides"]], [r["title"] for r in recs])
        ev = jload(out / "evidence_map.json")
        flat = PL.norm_ws((out / "source_normalized.txt").read_text(encoding="utf8"))
        self.assertGreaterEqual(len(ev["items"]), 5)
        for item in ev["items"]:
            self.assertIn(PL.norm_quote(item["quote"]), flat)
        rr = jload(out / "render_record.json")
        if rr["is_office_render"]:
            self.assertIn(rr["mode"], ("office_pdf", "office_png"))
            self.assertTrue(rr["previews"])
            for rel in rr["previews"]:
                self.assertGreater((out / rel).stat().st_size, 100)
        else:
            self.assertEqual(rr["mode"], "html_fallback")
            self.assertIn("preview.html", rr["previews"])
            html = (out / "preview.html").read_text(encoding="utf8")
            self.assertIn("\u975e Office \u6e32\u67d3", html)
            lim = " ".join(result["limitations"]).lower()
            self.assertTrue("office" in lim or "fallback" in lim or "render" in lim)
        rc2, stdout2, err2 = run_cli("verify", "--out", out, "--case", case_dir)
        self.assertEqual(rc2, 0, stdout2 + err2)
        self.assertTrue(json.loads(stdout2)["ok"])
        nc = jload(out / "naive_compare.json")
        naive, edited = nc["naive"], nc["edited"]
        self.assertFalse(naive["constraints_ok"])
        self.assertTrue(edited["constraints_ok"])
        self.assertIn("slide_count", naive["constraint_violations"])
        self.assertIn("layout_overflow", naive["constraint_violations"])
        self.assertEqual(naive["evidence_quotes"], 0)
        self.assertGreaterEqual(edited["evidence_quotes"], 5)
        self.assertEqual(naive["notes_pages_with_text"], 0)
        self.assertEqual(edited["notes_pages_with_text"], 5)
        self.assertEqual(naive["footer_slides"], 0)
        self.assertEqual(edited["footer_slides"], 5)
        self.assertGreater(naive["max_bullet_chars"], edited["max_bullet_chars"])
        self.assertLessEqual(edited["max_bullet_chars"], 95)
        self.assertEqual(edited["overflow_slides"], 0)
        self.assertGreater(naive["rounded_or_unsupported_numbers"], 0)
        self.assertEqual(edited["rounded_or_unsupported_numbers"], 0)
        self.assertIn("Arial", naive["explicit_fonts"])
        self.assertEqual(edited["explicit_font_slides"], 0)
        self.assertFalse(naive["template_applied"])
        self.assertTrue(edited["template_applied"])

    def test_auto_run_ok_with_density_trim_disclosed(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        payload = json.loads(stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["verification_ok"])
        self.assertEqual(payload["plan_source"], "auto")
        result = jload(out / "result.json")
        self.assertEqual(result["plan_source"], "auto")
        kinds = [u.get("kind") for u in result["uncertainty"]]
        self.assertIn("heuristic_plan", kinds)
        ver = result["verification"]
        self.assertTrue(ver["ok"])
        self.assertEqual(check_by_id(ver, "V06")["errors"], 0)
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        self.assertEqual(len(S.summary(deck)["slides"]), 5)
        plan = jload(out / "edit_plan.json")
        self.assertEqual(plan.get("mode"), "auto")
        flat = PL.norm_ws((out / "source_normalized.txt").read_text(encoding="utf8"))
        ev = jload(out / "evidence_map.json")
        self.assertGreaterEqual(len(ev["items"]), 5)
        for item in ev["items"]:
            self.assertIn(PL.norm_quote(item["quote"]), flat)
        lim = " ".join(result["limitations"]).lower()
        self.assertTrue("auto" in lim or "heuristic" in lim)

    def test_non_template_run_ok(self):
        case_dir = make_case(self.tmp, template=False)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        payload = json.loads(stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertTrue(payload["verification_ok"])
        result = jload(out / "result.json")
        self.assertFalse(result["template_applied"])
        self.assertFalse((out / "template_input.pptx").exists())
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        self.assertEqual(len(S.summary(deck)["slides"]), 5)
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertTrue(ver["ok"], issue_codes(ver)[:10])
        self.assertEqual(check_by_id(ver, "V04")["errors"], 0)

    def test_invalid_manual_plan_falls_back_to_auto(self):
        def corrupt(plan):
            plan["slides"][0]["bullets"] = ["x" * 200]
            plan["slides"][1]["evidence"][0]["quote"] = "invented quote not in source"
        case_dir = make_case(self.tmp, plan_edits=corrupt)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        payload = json.loads(stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["plan_source"], "auto")
        result = jload(out / "result.json")
        self.assertEqual(result["plan_source"], "auto")
        unc = result["uncertainty"]
        kinds = [u.get("kind") for u in unc]
        self.assertIn("plan_validation_failed", kinds)
        failed = unc[kinds.index("plan_validation_failed")]
        issues = [i.get("code") for i in (failed.get("issues") or [])]
        self.assertIn("bullet_too_long", issues)
        self.assertIn("quote_not_in_source", issues)
        self.assertTrue(result["verification"]["ok"])

    def test_missing_inputs_are_blocked(self):
        case_dir = self.tmp / "empty_case"
        case_dir.mkdir()
        jdump(case_dir / "case.json", {"case_id": "missing-case"})
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 2, stdout + err)
        self.assertEqual(json.loads(stdout)["status"], "blocked")
        result = jload(out / "result.json")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["case_id"], "missing-case")
        self.assertEqual(result["uncertainty"][0]["kind"], "missing_input")
        self.assertFalse((out / "deck.pptx").exists())
        rc2, _out2, _err2 = run_cli("check-plan", "--case", case_dir)
        self.assertEqual(rc2, 2)

    def test_output_contract_aliases_and_unmapped_field(self):
        ok_fields = ["case_id", "status", "outline", "evidence", "render", "limits", "uncertainties"]
        case_dir = make_case(self.tmp, overrides={"output_contract": {"required_fields": ok_fields}})
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        result = jload(out / "result.json")
        self.assertEqual(result["outline"], result["slide_outline"])
        self.assertEqual(result["evidence"], result["evidence_map"])
        self.assertEqual(result["render"], result["render_record"])
        self.assertEqual(result["limits"], result["limitations"])
        self.assertEqual(result["uncertainties"], result["uncertainty"])
        self.assertEqual(result["contract_field_map"]["outline"], "slide_outline")
        self.assertEqual(result["contract_field_map"]["limits"], "limitations")

        case2 = make_case(self.tmp / "u", overrides={
            "output_contract": {"required_fields": ["case_id", "status", "unknown_report_field"]}})
        out2 = self.tmp / "out2"
        rc2, stdout2, err2 = run_cli("run", "--case", case2, "--out", out2)
        self.assertEqual(rc2, 1, stdout2 + err2)
        res2 = jload(out2 / "result.json")
        self.assertIsNone(res2["unknown_report_field"])
        kinds2 = [u.get("kind") for u in res2["uncertainty"]]
        self.assertIn("contract_field_unmapped", kinds2)
        self.assertIn("contract_field_missing", issue_codes(res2["verification"]))
        self.assertEqual(res2["status"], "partial")


class VerificationAndTamperTest(TmpCase):
    def _manual_out(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        return case_dir, out

    def test_tampered_deck_is_detected(self):
        case_dir, out = self._manual_out()
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        p1 = S.pres_entries(deck)[0]["part"]
        new_b, meta = S.set_slot_text(deck.parts[p1], S.TITLE_TYPES, ["Tampered title"])
        self.assertTrue(meta["changed"])
        deck.put(p1, new_b)
        with open(str(out / "deck.pptx"), "wb") as fh:
            fh.write(deck.to_bytes())
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertFalse(ver["ok"])
        codes = issue_codes(ver)
        for code in ("final_not_latest_version", "diff_final_hash_mismatch", "outline_title_mismatch"):
            self.assertIn(code, codes)
        rc, stdout, _err = run_cli("verify", "--out", out)
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(stdout)["ok"])

    def test_tampered_outline_versions_and_missing_deliverables(self):
        case_dir, out = self._manual_out()
        outline = jload(out / "outline.json")
        outline["slides"][0]["title"] = "An unrelated title"
        jdump(out / "outline.json", outline)
        (out / "versions" / "v001" / "deck.pptx").unlink()
        (out / "diff.json").unlink()
        (out / "render_record.json").unlink()
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        codes = issue_codes(ver)
        for code in ("outline_title_mismatch", "baseline_snapshot_missing", "version_file_missing",
                     "diff_missing", "render_record_missing"):
            self.assertIn(code, codes)
        self.assertFalse(ver["ok"])

    def test_template_modification_detected(self):
        case_dir, out = self._manual_out()
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        theme = deck.parts["ppt/theme/theme1.xml"]
        self.assertIn(b"Calibri", theme)
        deck.put("ppt/theme/theme1.xml", theme.replace(b"Calibri", b"Verdata"))
        with open(str(out / "deck.pptx"), "wb") as fh:
            fh.write(deck.to_bytes())
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        codes = issue_codes(ver)
        self.assertIn("template_parts_modified", codes)
        self.assertIn("theme_fonts_differ", codes)

    def test_privacy_scanner_flags_sensitive_text(self):
        case_dir, out = self._manual_out()
        self.assertTrue(C.verify_dir(str(out), case_dir=str(case_dir))["ok"])
        leak = out / "leak.txt"
        leak.write_text("contact " + "bob" + "@" + "example.org" + " "
                        + "TO" + "KEN" + "=" + "abc123" + " "
                        + "/" + "ho" + "me/" + "bob/data\n", encoding="utf8")
        issues, data = C.check_privacy(str(out))
        hits = set(i["code"] for i in issues)
        self.assertIn("privacy_email", hits)
        self.assertIn("privacy_secret_assign", hits)
        self.assertIn("privacy_unix_home_path", hits)
        self.assertGreaterEqual(data["hits"], 3)
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertFalse(ver["ok"])
        self.assertIn("privacy_email", issue_codes(ver))


class UnitChecksTest(TmpCase):
    def _starting(self):
        res = S.build_sample_decks(str(self.tmp / "decks"), SPEC)
        return S.Deck.from_file(res["starting"])

    def test_check_evidence_quotes_and_figure_references(self):
        deck = self._starting()
        src = PL.read_source(str(ASSETS / "sample_source.md"))
        flat = src["flat"]
        quote = PL.split_sentences(flat)[0]
        self.assertIn(quote, flat)
        parts = [e["part"] for e in S.pres_entries(deck)]
        p1, p2 = parts[0], parts[1]
        deck.put(p1, S.set_slot_text(deck.parts[p1], S.TITLE_TYPES, ["Fig. 99 appears only in this title"])[0])
        deck.put(p2, S.set_slot_text(deck.parts[p2], S.TITLE_TYPES, ["Introduction and methods (Table 1)"])[0])
        quotes = [quote] * len(parts)
        quotes[2] = "This quote was altered and is not in the source."
        ev = {"items": [{"slide": i + 1, "quote": q, "supports": "synthetic"} for i, q in enumerate(quotes)]}
        ev["items"].append({"slide": 99, "quote": quote})
        issues, data = C.check_evidence(deck, flat, ev)
        codes = [i["code"] for i in issues]
        self.assertIn("dangling_figure_reference", codes)
        self.assertIn("figure_reference_without_evidence", codes)
        self.assertIn("quote_not_in_source", codes)
        self.assertIn("evidence_unknown_slide", codes)
        self.assertGreaterEqual(data["quotes_verified"], len(parts) - 1)
        ev_missing = {"items": [{"slide": i + 1, "quote": quote} for i in range(1, len(parts))]}
        issues2, _ = C.check_evidence(deck, flat, ev_missing)
        self.assertIn("missing_evidence", [i["code"] for i in issues2])
        ev_clean = {"items": [{"slide": i + 1, "quote": quote} for i in range(len(parts))]}
        issues3, _ = C.check_evidence(deck, flat, ev_clean)
        self.assertNotIn("quote_not_in_source", [i["code"] for i in issues3])

    def test_check_notes_quality_rules(self):
        deck = self._starting()
        parts = [e["part"] for e in S.pres_entries(deck)]
        S.set_notes(deck, parts[1], "too short")
        summ = S.summary(deck)["slides"]
        copied = " ".join([summ[2]["title"]] + summ[2]["body"])
        self.assertGreater(len(copied), 60)
        S.set_notes(deck, parts[2], copied)
        unique_note = ("In this synthetic talk we explain the measurement setup, clarify how the electrode "
                       "was prepared, compare the reported figures with the draft wording, and invite "
                       "the audience to inspect the source paragraph for the exact wording.")
        S.set_notes(deck, parts[3], unique_note)
        S.set_notes(deck, parts[4], unique_note)
        issues, data = C.check_notes(deck, {"notes_min_chars": 60})
        codes = [i["code"] for i in issues]
        for code in ("missing_notes", "notes_too_short", "notes_copied_from_slide",
                     "notes_duplicated_across_slides"):
            self.assertIn(code, codes)
        self.assertEqual(data["slides_with_notes"], 4)

    def test_density_estimator_flags_overflow(self):
        deck = self._starting()
        parts = [e["part"] for e in S.pres_entries(deck)]
        huge = [" ".join(["longword"] * 80)]
        new_b, _meta = S.set_slot_text(deck.parts[parts[1]], S.BODY_TYPES, huge)
        deck.put(parts[1], new_b)
        dens = C.slide_density(deck)
        by_slide = {d["slide"]: d for d in dens}
        self.assertTrue(by_slide[2]["overflow"])
        self.assertGreater(by_slide[2]["max_ratio"], 1.02)
        self.assertTrue([c for c in by_slide[2]["checks"] if c["overflow"]])

    def test_image_and_font_guards(self):
        deck = self._starting()
        issues, data = C.check_images(deck)
        self.assertEqual([i for i in issues if i["severity"] == "error"], [])
        self.assertGreaterEqual(data["pictures"], 1)
        deck.put("ppt/media/image1.png", b"not-a-real-image")
        issues2, _ = C.check_images(deck)
        self.assertIn("image_invalid_or_unknown", [i["code"] for i in issues2])
        self.assertEqual(C._font_risk("Calibri"), "low")
        self.assertEqual(C._font_risk("Fictional Display Script"), "high")
        self.assertEqual(C._font_risk("Fictional Brand Sans"), "medium")
        f_issues, _ = C.check_fonts(self._starting(), available_fonts=["Calibri"])
        self.assertIn("font_not_installed", [i["code"] for i in f_issues])


class RollbackTest(TmpCase):
    def test_rollback_slide_and_whole_deck_append_versions(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        self.assertEqual(len(jload(out / "versions.json")["versions"]), 3)
        rc1, stdout1, err1 = run_cli("rollback", "--out", out, "--to", "v001", "--slide", "2")
        self.assertEqual(rc1, 0, stdout1 + err1)
        p1 = json.loads(stdout1)
        self.assertTrue(p1["ok"])
        self.assertEqual(p1["new_version"], "v004")
        versions = jload(out / "versions.json")
        self.assertEqual(len(versions["versions"]), 4)
        self.assertEqual(versions["versions"][-1]["kind"], "rollback_slide")
        self.assertEqual(versions["current"], "v004")
        deck_sha = S.sha((out / "deck.pptx").read_bytes())
        self.assertEqual(S.sha((out / "versions" / "v004" / "deck.pptx").read_bytes()), deck_sha)
        self.assertEqual(versions["versions"][-1]["sha256"], deck_sha)
        self.assertEqual(jload(out / "diff.json")["final_sha256"], deck_sha)
        res = jload(out / "result.json")
        self.assertEqual(res["revision"]["current"], "v004")
        self.assertEqual(res["status"] == "ok", res["verification"]["ok"])
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertEqual(ver["ok"], res["verification"]["ok"])
        self.assertEqual(ver["errors"], res["verification"]["errors"])
        rc2, stdout2, err2 = run_cli("rollback", "--out", out, "--to", "v001")
        self.assertEqual(rc2, 0, stdout2 + err2)
        self.assertEqual(json.loads(stdout2)["new_version"], "v005")
        versions2 = jload(out / "versions.json")
        self.assertEqual(versions2["versions"][-1]["kind"], "rollback")
        self.assertEqual(versions2["current"], "v005")
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        self.assertEqual(len(S.summary(deck)["slides"]), 6)
        deck_sha2 = S.sha((out / "deck.pptx").read_bytes())
        self.assertEqual(versions2["versions"][-1]["sha256"], deck_sha2)
        res2 = jload(out / "result.json")
        self.assertEqual(res2["status"], "partial")
        self.assertFalse(res2["verification"]["ok"])
        self.assertIn("rollback", [u.get("kind") for u in res2["uncertainty"]])
        rc3, _o3, _e3 = run_cli("rollback", "--out", out, "--to", "v999")
        self.assertEqual(rc3, 2)
        rc4, _o4, _e4 = run_cli("rollback", "--out", out, "--to", "v001", "--slide", "999")
        self.assertEqual(rc4, 2)


class CliContractTest(TmpCase):
    def test_version_and_demo_commands(self):
        rc, out, err = run_cli("version")
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        self.assertEqual(info["tool"], "slides-edit")
        self.assertEqual(info["schema"], "slides-edit/1")
        demo_out = self.tmp / "demo_out"
        demo_case = self.tmp / "demo_case"
        rc2, out2, err2 = run_cli("demo", "--out", demo_out, "--case-dir", demo_case)
        self.assertEqual(rc2, 0, out2 + err2)
        summary = json.loads(out2)
        self.assertEqual(summary["status"], "ok")
        self.assertTrue(summary["verification"]["ok"])
        self.assertEqual(summary["verification"]["failed"], [])
        self.assertTrue(summary["rows"])
        self.assertTrue((demo_out / "result.json").is_file())
        self.assertTrue((demo_case / "sample_source.md").is_file())

    def test_check_plan_cli_valid_invalid_and_auto(self):
        case_dir = make_case(self.tmp)
        rc, out, err = run_cli("check-plan", "--case", case_dir, "--plan", case_dir / "sample_plan.json")
        self.assertEqual(rc, 0, out + err)
        ok = json.loads(out)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["final_slide_count"], 5)
        self.assertGreaterEqual(ok["evidence_count"], 5)
        bad_plan = jload(ASSETS / "sample_plan.json")
        bad_plan["slides"][0]["evidence"][0]["quote"] = "not a real quote"
        bad_path = self.tmp / "bad_plan.json"
        jdump(bad_path, bad_plan)
        rc2, out2, err2 = run_cli("check-plan", "--case", case_dir, "--plan", bad_path)
        self.assertEqual(rc2, 1, out2 + err2)
        bad = json.loads(out2)
        self.assertFalse(bad["ok"])
        self.assertTrue(any(i["code"] == "quote_not_in_source" for i in bad["issues"]))
        rc3, out3, err3 = run_cli("check-plan", "--case", case_dir)
        self.assertEqual(rc3, 0, out3)
        self.assertEqual(json.loads(out3)["plan_source"], "auto")
