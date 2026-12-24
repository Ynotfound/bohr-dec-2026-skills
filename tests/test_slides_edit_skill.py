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
        self.assertEqual(len(result["verification"]["checks"]), 17)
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

class RobustnessTest(TmpCase):
    def test_load_case_aliases_constraints_and_single_case_file(self):
        d = self.tmp / "one"
        d.mkdir()
        (d / "src.md").write_text("# Topic\n\nAlpha 87.3% retained after 1200 cycles.\n", encoding="utf8")
        cpath = d / "single.json"
        jdump(cpath, {"caseId": "alias-1", "source_file": "src.md",
                      "limits": {"max_points": 3, "slides": "4"},
                      "output_contract": ["case_id", "status", "run_log"]})
        c = PL.load_case(cpath)
        self.assertEqual(c["case_id"], "alias-1")
        self.assertTrue(c["source"] and c["source"].endswith("src.md"))
        self.assertEqual(c["constraints"]["slide_count"], 4)
        self.assertEqual(c["constraints"]["max_bullets"], 3)
        self.assertEqual(c["output_contract"], {"required_fields": ["case_id", "status", "run_log"]})
        bad = PL.sanitize_constraints({"constraints": {"max_bullets": "many", "slide_count": "abc"}})
        self.assertEqual(bad[0]["max_bullets"], PL.DEFAULT_CONSTRAINTS["max_bullets"])
        self.assertIsNone(bad[0]["slide_count"])
        self.assertIn("constraint_invalid", [n.get("code") for n in bad[1]])
        missing = PL.load_case(str(self.tmp / "no_such_dir_xyz"))
        self.assertIn("input_dir_missing", [i.get("code") for i in missing["issues"]])

    def test_template_only_and_blank_generation_runs(self):
        case_dir = make_case(self.tmp / "tpl", overrides={
            "starting_deck": "missing_starting.pptx", "plan": "missing_plan.json"})
        out = self.tmp / "tpl_out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        self.assertEqual(json.loads(stdout)["status"], "ok")
        res = jload(out / "result.json")
        self.assertTrue(res["verification"]["ok"])
        kinds = [u.get("kind") for u in res["uncertainty"]]
        self.assertIn("generated_from_template_only", kinds)
        for rel in ("deck.pptx", "page_standard.json", "figure_audit.json", "run_log.json",
                    "template_input.pptx", "edit_plan.json"):
            self.assertTrue((out / rel).is_file(), rel)
        rl = jload(out / "run_log.json")
        self.assertEqual(rl["schema"], "slides-edit.run_log/1")
        self.assertEqual(len(rl["steps"]), 7)
        self.assertIn("deck.pptx", rl["artifacts"])

        bdir = self.tmp / "blank"
        bdir.mkdir()
        (bdir / "src.md").write_text(
            "# Blank Topic\n\nElectrode A retained 87.3% after 1200 cycles.\n\n"
            "Electrode B delivered 41 mAh g-1 at 5 A g-1.\n", encoding="utf8")
        fields = ["case_id", "status", "slide_outline", "page_standard", "figure_audit", "run_log"]
        jdump(bdir / "case.json", {"case_id": "blank-1", "source": "src.md",
                                   "output_contract": {"required_fields": fields}})
        bout = self.tmp / "blank_out"
        rc2, stdout2, err2 = run_cli("run", "--case", bdir, "--out", bout, "--auto")
        self.assertEqual(rc2, 0, stdout2 + err2)
        res2 = jload(bout / "result.json")
        self.assertEqual(res2["status"], "ok")
        self.assertTrue(res2["verification"]["ok"])
        self.assertIn("generated_without_starting_deck", [u.get("kind") for u in res2["uncertainty"]])
        for f in fields:
            self.assertIsNotNone(res2[f], f)
        ps = jload(bout / "page_standard.json")
        deck = S.Deck.from_file(str(bout / "deck.pptx"))
        self.assertEqual(len(ps["slides"]), len(S.summary(deck)["slides"]))

    def test_pdf_builtin_fallback_html_and_multisource(self):
        d = self.tmp / "srcs"
        d.mkdir()
        pdf = (b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"
               b"3 0 obj\n<< /Length 60 >>\nstream\nBT /F1 12 Tf 72 720 Td (Retention reached 87.3 percent.) Tj ET\n"
               b"endstream\nendobj\n%%EOF\n")
        pp = d / "paper.pdf"
        pp.write_bytes(pdf)
        o1, o2 = PL._pdf_external, PL._pdf_lib_extract
        PL._pdf_external = lambda path: (None, None)
        PL._pdf_lib_extract = lambda path: None
        try:
            txt, note = PL._read_pdf(str(pp))
            self.assertIn("87.3 percent", txt)
            self.assertIn("builtin", note)
            rd = PL.read_source(str(pp))
            self.assertEqual(rd["format"], "pdf")
            self.assertEqual(rd["files"][0]["name"], "paper.pdf")
            empty = d / "empty.pdf"
            empty.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n")
            with self.assertRaises(PL.SourceError) as ctx:
                PL._read_pdf(str(empty))
            self.assertEqual(ctx.exception.code, "pdf_text_tool_missing")
        finally:
            PL._pdf_external, PL._pdf_lib_extract = o1, o2
        hp = d / "page.html"
        hp.write_text("<html><body><h1>Title</h1><p>Alpha &amp; beta 87.3%.</p>"
                      "<script>bad()</script></body></html>", encoding="utf8")
        hd = PL.read_source(str(hp))
        self.assertEqual(hd["format"], "html")
        self.assertIn("Alpha & beta 87.3%", hd["flat"])
        self.assertNotIn("bad()", hd["text"])
        tp = d / "notes.txt"
        tp.write_text("Gamma 41 mAh g-1 at 5 A g-1.", encoding="utf8")
        md = PL.read_source([str(tp), str(hp)])
        self.assertEqual(len(md["files"]), 2)
        self.assertEqual(md["files"][0]["name"], "notes.txt")
        self.assertIn("Gamma 41 mAh g-1", md["flat"])
        self.assertIn("Alpha & beta", md["flat"])
        self.assertIn("+", md["format"])

    def test_compress_text_and_safe_cut_preserve_numbers(self):
        s = "The electrode retained 87.3% capacity after 1200 cycles at high rate"
        idx = PL._safe_cut_index(s, 47)
        self.assertLessEqual(idx, 47)
        self.assertTrue("87.3%" in s[:idx] or idx <= s.index("87.3%"))
        out = PL.compress_text(s, 50)
        self.assertEqual(out, "The electrode retained 87.3% capacity after 1200\u2026")
        self.assertLessEqual(len(out), 50)
        self.assertEqual(PL.compress_text("short text", 50), "short text")

    def test_external_alias_plan_is_normalized_completed_and_runs_manual(self):
        def edits(plan):
            ext = []
            for sl in plan.get("slides", []):
                e = {}
                if sl.get("slide") is not None:
                    e["slide"] = sl["slide"]
                if sl.get("action") != "keep":
                    e["action"] = sl.get("action")
                if "title" in sl:
                    e["heading"] = sl["title"]
                if sl.get("bullets"):
                    e["points"] = [b if isinstance(b, str) else b.get("text", "") for b in sl["bullets"]]
                if sl.get("speaker_notes") and sl.get("slide") != 3:
                    e["speaker_notes"] = sl["speaker_notes"]
                if sl.get("claim"):
                    e["key_message"] = sl["claim"]
                if sl.get("evidence") and sl.get("slide") != 4:
                    e["citations"] = [x.get("quote") if isinstance(x, dict) else x for x in sl["evidence"]]
                ext.append(e)
            plan.clear()
            plan["pages"] = ext
        case_dir = make_case(self.tmp, plan_edits=edits)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["plan_source"], "manual")
        self.assertTrue(res["verification"]["ok"])
        self.assertEqual(res["verification"]["errors"], 0)
        self.assertTrue(res.get("plan_normalized_notes"))
        comp = {c["slide"]: c["fields"] for c in res.get("plan_completed") or []}
        self.assertEqual(sorted(comp.get(4, [])), ["bullets", "claim", "evidence", "notes", "title"])
        self.assertNotIn("plan_validation_failed", [u.get("kind") for u in res["uncertainty"]])
        flat = PL.norm_ws((out / "source_normalized.txt").read_text(encoding="utf8"))
        for item in jload(out / "evidence_map.json")["items"]:
            self.assertIn(PL.norm_quote(item["quote"]), flat)

    def test_figure_audit_page_standard_run_log_outputs(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        fa = jload(out / "figure_audit.json")
        self.assertEqual(fa["schema"], "slides-edit.figure_audit/1")
        for key in ("source_mentions", "media_parts", "slides", "cited_without_embed"):
            self.assertIn(key, fa)
        if fa["cited_without_embed"]:
            self.assertIn("figure_not_embedded", [u.get("kind") for u in res["uncertainty"]])
        ps = jload(out / "page_standard.json")
        self.assertEqual(ps["schema"], "slides-edit.page_standard/1")
        self.assertEqual(ps["case_id"], "slides-edit-synthetic-001")
        ev = jload(out / "evidence_map.json")
        self.assertEqual(len(ps["slides"]), 5)
        for i, ent in enumerate(ps["slides"], 1):
            self.assertEqual(ent["text_sha256"], C.page_standard_sha(ent["title"], ent["bullets"], ent["notes"]))
            self.assertIn("role", ent)
            self.assertIn("transition", ent)
            ev_count = sum(1 for it in ev["items"] if it.get("slide") == i)
            self.assertEqual(ent["evidence_count"], ev_count)
        rl = jload(out / "run_log.json")
        self.assertEqual(rl["schema"], "slides-edit.run_log/1")
        self.assertEqual(rl["final_sha256"], S.sha((out / "deck.pptx").read_bytes()))
        for need in ("deck.pptx", "outline.json", "evidence_map.json", "page_standard.json",
                     "figure_audit.json", "diff.json", "render_record.json", "versions.json",
                     "edit_plan.json"):
            self.assertIn(need, rl["artifacts"])
            self.assertEqual(rl["artifacts"][need], S.sha((out / need).read_bytes()))
        steps = {st["step"]: st for st in rl["steps"]}
        self.assertEqual(steps["verification"]["status"], "ok")
        self.assertEqual(steps["template"]["reason"], "template_applied")
        self.assertEqual(steps["plan"]["source"], "manual")

    def test_page_standard_and_run_log_tamper_detection(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        ps_p = out / "page_standard.json"
        ps_orig = ps_p.read_bytes()
        ps = jload(ps_p)
        ps["slides"][0]["title"] = "Drifted title"
        jdump(ps_p, ps)
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        codes = issue_codes(ver)
        self.assertIn("page_standard_mismatch", codes)
        self.assertIn("page_standard_hash_mismatch", codes)
        self.assertFalse(ver["ok"])
        ps_p.write_bytes(ps_orig)
        rl_p = out / "run_log.json"
        rl_orig = rl_p.read_bytes()
        rl = jload(rl_p)
        rl["final_sha256"] = "0" * 64
        jdump(rl_p, rl)
        ver2 = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertIn("run_log_hash_mismatch", issue_codes(ver2))
        self.assertFalse(ver2["ok"])
        rl_p.write_bytes(rl_orig)
        ep_p = out / "edit_plan.json"
        ep = jload(ep_p)
        ep["note"] = "tampered note"
        jdump(ep_p, ep)
        ver3 = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertIn("run_log_artifact_hash_mismatch", issue_codes(ver3))
        self.assertGreaterEqual(check_by_id(ver3, "V17")["warnings"], 1)

    def test_privacy_source_verbatim_downgraded_and_auto_notes_unique(self):
        d = self.tmp / "tiny"
        d.mkdir()
        email = "bob" + "@" + "example.org"
        (d / "src.md").write_text(
            "# Tiny\n\nSection A.\nThe cell retained 87.3% capacity after 1200 cycles.\n\n"
            "Section B.\nContact " + email + " for data.\n\n"
            "Section C.\nRate capability reached 41 mAh g-1 at 5 A g-1.\n", encoding="utf8")
        jdump(d / "case.json", {"case_id": "tiny-1", "source": "src.md",
                                "constraints": {"slide_count": 3}})
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", d, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "ok")
        ver = res["verification"]
        self.assertTrue(ver["ok"], ver["issues"][:6])
        self.assertEqual(ver["errors"], 0)
        self.assertEqual(check_by_id(ver, "V07")["errors"], 0)
        self.assertGreaterEqual(check_by_id(ver, "V14")["warnings"], 1)
        warn_codes = [i.get("code") for i in ver["issues"] if i.get("severity") == "warn"]
        self.assertIn("privacy_source_verbatim", warn_codes)
        self.assertNotIn("privacy_email", [i.get("code") for i in ver["issues"]])
        ps = jload(out / "page_standard.json")
        notes = [ent["notes"] for ent in ps["slides"]]
        self.assertGreaterEqual(len(notes), 2)
        self.assertEqual(len(set(notes)), len(notes))

    def test_rollback_regenerates_page_standard_and_run_log(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        rc1, stdout1, err1 = run_cli("rollback", "--out", out, "--to", "v001", "--slide", "2")
        self.assertEqual(rc1, 0, stdout1 + err1)
        ps = jload(out / "page_standard.json")
        rl = jload(out / "run_log.json")
        self.assertEqual(ps["schema"], "slides-edit.page_standard/1")
        self.assertEqual(rl["schema"], "slides-edit.run_log/1")
        self.assertIn("rollback", [st.get("step") for st in rl["steps"]])
        self.assertEqual(rl["final_sha256"], S.sha((out / "deck.pptx").read_bytes()))
        ver = C.verify_dir(str(out), case_dir=str(case_dir))
        self.assertTrue(check_by_id(ver, "V16")["ok"], check_by_id(ver, "V16")["errors"])
        self.assertTrue(check_by_id(ver, "V17")["ok"], check_by_id(ver, "V17")["errors"])

    def test_contract_derived_fields_and_refresh_mapping(self):
        fields = ["case_id", "status", "outline", "slide_titles", "slide_count", "speaker_notes",
                  "slides", "sources", "metadata", "preview", "plan", "page_standard", "figure_audit",
                  "run_log", "evidence_count", "verification_ok", "artifacts"]
        case_dir = make_case(self.tmp, overrides={"output_contract": {"required_fields": fields}})
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["verification"]["ok"])
        self.assertEqual(res["contract_field_unmapped"], [])
        for f in fields:
            self.assertIsNotNone(res.get(f), f)
        self.assertEqual(res["contract_field_map"]["outline"], "slide_outline")
        self.assertEqual(res["contract_field_map"]["plan"], "edit_plan")
        self.assertEqual(res["outline"], res["slide_outline"])
        self.assertGreater(res["slide_count"], 0)
        self.assertEqual(len(res["slide_titles"]), res["slide_count"])
        self.assertEqual(len(res["slides"]), res["slide_count"])
        self.assertEqual(len(res["speaker_notes"]), res["slide_count"])
        self.assertIsInstance(res["metadata"], dict)
        self.assertIsInstance(res["sources"], list)
        self.assertEqual(res["preview"], res["render_record"]["previews"][0])
        self.assertGreaterEqual(res["evidence_count"], 5)
        self.assertTrue(res["verification_ok"])


def make_structural_case(root):
    """Synthetic template/starting deck with Section Header slides that own no body placeholder."""
    tpl = {
        "theme": {"name": "T", "major": "Calibri Light", "minor": "Calibri", "accent": "1F4E79", "text": "1F1F1F"},
        "slides": [],
        "layouts": [
            {"name": "Title Slide", "type": "title", "placeholders": [
                {"type": "ctrTitle", "x": 0.85, "y": 1.55, "cx": 11.65, "cy": 1.5, "sz": 3600},
                {"type": "subTitle", "x": 0.85, "y": 3.35, "cx": 11.65, "cy": 1.3, "sz": 2200},
                {"type": "ftr", "x": 0.85, "y": 6.95, "cx": 9.5, "cy": 0.35, "sz": 1000, "text": "SYNTH FOOTER"},
                {"type": "sldNum", "x": 11.15, "y": 6.95, "cx": 1.35, "cy": 0.35, "sz": 1000}]},
            {"name": "Title and Content", "type": "obj", "placeholders": [
                {"type": "title", "x": 0.85, "y": 0.45, "cx": 11.65, "cy": 1.35, "sz": 3200},
                {"type": "body", "x": 0.85, "y": 1.95, "cx": 11.65, "cy": 4.4, "sz": 2000},
                {"type": "ftr", "x": 0.85, "y": 6.95, "cx": 9.5, "cy": 0.35, "sz": 1000, "text": "SYNTH FOOTER"},
                {"type": "sldNum", "x": 11.15, "y": 6.95, "cx": 1.35, "cy": 0.35, "sz": 1000}]},
            {"name": "Section Header", "type": "secHead", "placeholders": [
                {"type": "title", "x": 0.85, "y": 2.2, "cx": 11.65, "cy": 1.5, "sz": 3200},
                {"type": "ftr", "x": 0.85, "y": 6.95, "cx": 9.5, "cy": 0.35, "sz": 1000, "text": "SYNTH FOOTER"},
                {"type": "sldNum", "x": 11.15, "y": 6.95, "cx": 1.35, "cy": 0.35, "sz": 1000}]}]}
    start = {
        "theme": {"name": "O", "major": "Times New Roman", "minor": "Arial", "accent": "7F3F00", "text": "222222"},
        "layouts": tpl["layouts"],
        "slides": [
            {"layout": "Title Slide", "title": "Lab meeting draft", "body": ["Weekly seminar draft"],
             "title_style": {"font": "Arial", "sz": 3600}, "body_style": {"font": "Arial", "sz": 2400}},
            {"layout": "Section Header", "title": "Background", "title_style": {"font": "Arial", "sz": 3200}},
            {"layout": "Title and Content", "title": "Rate performance",
             "body": ["Sample A delivered 312 mAh g-1 at 0.2 A g-1 in the rate test.",
                      "Sample B retained 87.3% after 1200 cycles at 1.0 A g-1."],
             "title_style": {"font": "Arial", "sz": 3200}, "body_style": {"font": "Arial", "sz": 2400}},
            {"layout": "Section Header", "title": "Methods overview", "title_style": {"font": "Arial", "sz": 3200}}]}
    case_dir = Path(root) / "case"
    case_dir.mkdir(parents=True, exist_ok=True)
    S.build_deck_from_spec(tpl).write(str(case_dir / "template.pptx"))
    S.build_deck_from_spec(start).write(str(case_dir / "starting_deck.pptx"))
    shutil.copyfile(str(ASSETS / "sample_source.md"), str(case_dir / "sample_source.md"))
    jdump(case_dir / "case.json", {
        "case_id": "struct-1", "source": "sample_source.md", "starting_deck": "starting_deck.pptx",
        "template_pptx": "template.pptx",
        "constraints": {"slide_count": 4, "max_bullets": 4, "max_bullet_chars": 100,
                        "max_title_chars": 60, "notes_min_chars": 60}})
    return case_dir


class InspectAndStructuralTest(TmpCase):
    def test_inspect_reports_charts_and_fails_soft_on_bad_deck(self):
        case_dir = make_case(self.tmp)
        rc, out, err = run_cli("inspect", case_dir / "starting.pptx")
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        self.assertTrue(all("charts" in s for s in info["slides"]))
        bad = self.tmp / "broken.pptx"
        bad.write_bytes(b"this is not a pptx archive")
        rc2, out2, _err2 = run_cli("inspect", bad)
        self.assertEqual(rc2, 2)
        j2 = json.loads(out2)
        self.assertFalse(j2["ok"])
        self.assertIn("could not open", j2["error"])
        rc3, out3, _err3 = run_cli("inspect", self.tmp / "missing_deck.pptx")
        self.assertEqual(rc3, 2)
        self.assertFalse(json.loads(out3)["ok"])

    def test_structural_slides_keep_layout_and_completeness_block(self):
        case_dir = make_structural_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["verification"]["errors"], 0)
        v04 = check_by_id(res["verification"], "V04")
        self.assertEqual(v04["errors"], 0)
        self.assertGreaterEqual(v04["warnings"], 1)
        sev_codes = [(i.get("severity"), i.get("code")) for i in res["verification"]["issues"]]
        self.assertIn(("warn", "body_slot_absent"), sev_codes)
        outline = jload(out / "outline.json")
        sec = [o for o in outline["slides"] if o["layout"] == "Section Header"]
        self.assertTrue(sec)
        for o in sec:
            self.assertEqual(o["bullets"], [])
            self.assertGreaterEqual(len(o["notes"]), 60)
            self.assertGreaterEqual(o["evidence_count"], 1)
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        for sl in S.summary(deck)["slides"]:
            phs = {sh["ph"] for sh in sl["placeholders"]}
            if sl["layout_name"] == "Section Header":
                self.assertIn("title", phs)
                self.assertNotIn("body", phs)
        ev = jload(out / "evidence_map.json")
        self.assertTrue(any(it["supports"] == "speaker note" for it in ev["items"]))
        comp = res["completeness"]
        for key in ("paper_mainline", "page_structure", "figure_citations", "narrative_logic",
                    "template_constraints", "export_rendering"):
            self.assertTrue(comp[key]["covered"], key)
            self.assertTrue(comp[key]["artifacts"], key)
        self.assertIn("render_record.json", comp["export_rendering"]["artifacts"])
        self.assertIn("template_input.pptx", comp["template_constraints"]["artifacts"])
        self.assertGreaterEqual(comp["paper_mainline"]["artifacts"].count("evidence_map.json"), 1)
        self.assertIn(">", comp["narrative_logic"]["detail"])
        self.assertEqual(res["task_md"], {"file": None, "inferred": {}})

    def test_manual_plan_density_trim_is_disclosed(self):
        long_b = ("Electrode processing details improve cycling stability and rate capability "
                  "at low cost ")
        def edits(plan):
            for sl in plan["slides"]:
                if sl.get("slide") == 2 and sl.get("action") != "keep":
                    sl["bullets"] = [("Variant %s: " % chr(65 + i)) + long_b + "for scale."
                                     for i in range(6)]
        case_dir = make_case(self.tmp, plan_edits=edits, overrides={"constraints": {
            "slide_count": 5, "max_bullets": 6, "max_bullet_chars": 200,
            "max_title_chars": 120, "notes_min_chars": 60}})
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["plan_source"], "manual")
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["verification"]["ok"])
        trims = [u for u in res["uncertainty"] if u.get("kind") == "auto_density_trim"]
        self.assertTrue(any(u.get("slide") == 2 and u.get("plan_source") == "manual" for u in trims))
        deck = S.Deck.from_file(str(out / "deck.pptx"))
        recs = S.summary(deck)["slides"]
        self.assertLess(len(recs[1]["body"]), 6)
        self.assertEqual(jload(out / "page_standard.json")["slides"][1]["bullets"], recs[1]["body"])
        steps = {st["step"]: st for st in jload(out / "run_log.json")["steps"]}
        self.assertGreaterEqual(steps["build"]["density_fixes"], 1)
        ep = jload(out / "edit_plan.json")
        self.assertTrue(any("Density-trimmed" in (s.get("reason") or "") for s in ep["slides"]))


class PlanningAndEvidenceTest(TmpCase):
    def test_fig_keys_and_keep_allowed_figure_coverage(self):
        self.assertEqual(PL.fig_keys("See Fig. 2, Figure 3b, Table 1 and 图4"),
                         {"Fig. 2", "Fig. 3b", "Table 1", "图 4"})
        src = ("HPC-2 retained 87.3% after 1200 cycles. See Fig. 2 for the cycling data. "
               "Rate reached 312 mAh g-1 at 0.2 A g-1.")
        pool = PL._pool_from_source(src)
        flat = PL.norm_ws(src)
        con = dict(PL.DEFAULT_CONSTRAINTS)
        con.update({"slide_count": 1, "notes_min_chars": 10})
        bs = {"title": "Cycling stability", "body": ["HPC-2 retained 87.3% after 1200 cycles."],
              "notes": "See Fig. 2 for the 1200-cycle data and the rate result.",
              "placeholders": [{"ph": "title"}, {"ph": "body"}]}
        ok, quotes = PL._keep_allowed(bs, pool, con, flat)
        self.assertTrue(ok)
        self.assertEqual(len(quotes), 2)
        self.assertTrue(any("Fig. 2" in q["text"] for q in quotes))
        src2 = "Five batches (5 total) were tested. The cell retained 87.3% after 1200 cycles in Fig. 2."
        bs2 = {"title": "Cycling", "body": ["The cell retained 87.3% after 1200 cycles in Fig. 2."],
               "notes": "Compare Table 5 values before closing this slide.",
               "placeholders": [{"ph": "title"}, {"ph": "body"}]}
        ok2, _q2 = PL._keep_allowed(bs2, PL._pool_from_source(src2), con, PL.norm_ws(src2))
        self.assertFalse(ok2)

    def test_notes_dedup_variants_never_add_digits(self):
        seen = set()
        zh = [PL._dedup_notes("同一段讲解文字。", "zh", i, "同一标题", seen) for i in (1, 2, 3, 4)]
        self.assertEqual(len(set(zh)), 4)
        for t in zh[1:]:
            self.assertFalse(any(ch.isdigit() for ch in t), t)
        self.assertIn("本页主题", zh[1])
        seen2 = set()
        en = [PL._dedup_notes("same note text", "en", i, "Same title", seen2) for i in (1, 2, 3, 4)]
        self.assertEqual(len(set(en)), 4)
        for t in en[1:]:
            self.assertFalse(any(ch.isdigit() for ch in t), t)
        self.assertIn("focus: Same title", en[1])

    def test_task_md_constraints_fallback_and_precedence(self):
        d = self.tmp / "taskcase"
        d.mkdir()
        (d / "src.md").write_text(
            "# Topic\n\nThe cell retained 87.3% capacity after 1200 cycles.\n\n"
            "Rate capability reached 41 mAh g-1 at 5 A g-1.\n\n"
            "Electrode B showed 61.4% initial efficiency.\n", encoding="utf8")
        (d / "task.md").write_text("# Brief\n\n请制作共 3 页幻灯片，面向听众：实验室组会。时长：5 分钟。\n",
                                   encoding="utf8")
        jdump(d / "case.json", {"case_id": "task-1", "source": "src.md"})
        lc = PL.load_case(str(d))
        self.assertEqual(lc["constraints"]["slide_count"], 3)
        self.assertEqual(lc["constraints"]["minutes"], 5)
        self.assertEqual(lc["constraints"]["audience"], "实验室组会")
        self.assertEqual(lc["task_md"]["inferred"], {"slide_count": 3, "minutes": 5, "audience": "实验室组会"})
        self.assertIn("task_md_constraint_inferred", [i.get("code") for i in lc["issues"]])
        out = self.tmp / "taskout"
        rc, stdout, err = run_cli("run", "--case", d, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["slide_outline"]["slides"]), 3)
        self.assertEqual(res["task_md"]["inferred"]["slide_count"], 3)
        self.assertIn("case_task_md_constraint_inferred", [u.get("kind") for u in res["uncertainty"]])
        steps = {st["step"]: st for st in jload(out / "run_log.json")["steps"]}
        self.assertEqual(steps["discover_input"]["task_md_inferred"]["slide_count"], 3)
        jdump(d / "case.json", {"case_id": "task-1", "source": "src.md",
                                "constraints": {"slide_count": 2}})
        lc2 = PL.load_case(str(d))
        self.assertEqual(lc2["constraints"]["slide_count"], 2)
        self.assertNotIn("slide_count", lc2["task_md"]["inferred"])
        self.assertEqual(PL.parse_task_constraints(
            "Create a 6-slide deck. Audience: undergraduate seminar. Duration: 7 minutes."),
            {"slide_count": 6, "minutes": 7, "audience": "undergraduate seminar"})

    def test_naive_compare_efficiency_counters(self):
        case_dir = make_case(self.tmp)
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 0, stdout + err)
        nc = jload(out / "naive_compare.json")
        eff = nc["efficiency"]
        self.assertEqual(eff["edited_cli_runs"], 1)
        self.assertEqual(eff["automated_checks_in_verify"], 17)
        self.assertTrue(eff["deterministic_serialization"])
        self.assertGreater(eff["naive_passes"], eff["edited_cli_runs"])
        self.assertEqual(eff["naive_constraint_violations"], len(nc["naive"]["constraint_violations"]))
        self.assertEqual(eff["edited_constraint_violations"], len(nc["edited"]["constraint_violations"]))
        self.assertEqual(eff["edited_constraint_violations"], 0)
        self.assertEqual(eff["naive_evidence_quotes"], 0)
        self.assertEqual(eff["edited_evidence_quotes"], nc["edited"]["evidence_quotes"])
        self.assertEqual(eff["naive_overflow_slides"], nc["naive"]["overflow_slides"])
        self.assertEqual(eff["edited_overflow_slides"], nc["edited"]["overflow_slides"])


class Round4RenderAndLayoutTest(TmpCase):
    def _tiny_deck(self):
        spec = {"name": "render-deck", "layouts": [{"name": "L", "type": "obj", "placeholders": [
            {"type": "title", "x": 0.8, "y": 0.4, "cx": 11.8, "cy": 1.2, "sz": 3200},
            {"type": "body", "x": 0.8, "y": 1.9, "cx": 11.8, "cy": 4.5, "sz": 2000}]}],
            "slides": [{"layout": "L", "title": "Preview", "body": ["Short bullet."]}]}
        return S.build_deck_from_spec(spec)

    def test_office_pipeline_env_override_pngs_and_v13(self):
        import os
        import types
        deck = self._tiny_deck()
        out = self.tmp / "out"
        out.mkdir()
        deck_path = self.tmp / "deck.pptx"
        deck.write(str(deck_path))
        orig_env = dict(os.environ)
        orig_which = C.shutil.which
        orig_glob = C.glob.glob
        try:
            fake_bin = self.tmp / "fake-soffice"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf8")
            os.environ["SLIDES_EDIT_SOFFICE"] = str(fake_bin)
            self.assertEqual(C._find_office_binary(), str(fake_bin))
            os.environ["SLIDES_EDIT_SOFFICE"] = "no-such-soffice-binary-xyz"
            C.shutil.which = lambda name: None
            C.glob.glob = lambda pat: []
            for key in ("SOFFICE_BIN", "LIBREOFFICE_BIN", "OFFICE_RENDERER_BIN", "ProgramFiles", "ProgramFiles(x86)"):
                os.environ.pop(key, None)
            self.assertIsNone(C._find_office_binary())
        finally:
            os.environ.clear()
            os.environ.update(orig_env)
            C.shutil.which = orig_which
            C.glob.glob = orig_glob

        rdir = self.tmp / "rconv"
        rdir.mkdir()
        calls = []
        orig_run = C.subprocess.run

        def fake_run(cmd, **kw):
            calls.append(list(cmd))
            if len(calls) == 1:
                return types.SimpleNamespace(returncode=1, stdout=b"", stderr=b"first attempt failed")
            outdir = cmd[cmd.index("--outdir") + 1]
            with open(os.path.join(outdir, "fake.pdf"), "wb") as fh:
                fh.write(b"%PDF-1.4\n" + b"0" * 600)
            return types.SimpleNamespace(returncode=0, stdout=b"ok", stderr=b"")

        try:
            C.subprocess.run = fake_run
            ok, src, err = C._run_office_convert("fake-soffice", str(deck_path), str(rdir))
        finally:
            C.subprocess.run = orig_run
        self.assertTrue(ok)
        self.assertEqual(err, "")
        self.assertTrue(src.endswith("fake.pdf"))
        self.assertEqual(len(calls), 2)
        self.assertTrue(any(a.startswith("-env:UserInstallation=") for a in calls[0]))
        self.assertFalse(any(a.startswith("-env:UserInstallation=") for a in calls[1]))

        pdf_bytes = b"%PDF-1.4\n" + b"1" * 600
        png_ok = b"\x89PNG\r\n\x1a\n" + b"2" * 200
        orr = self.tmp / "srv.pdf"
        orr.write_bytes(pdf_bytes)
        orig_find, orig_conv, orig_png = C._find_office_binary, C._run_office_convert, C._render_pngs
        try:
            C._find_office_binary = lambda: "fake-soffice"
            C._run_office_convert = lambda office, dp, rd: (True, str(orr), "")
            C._render_pngs = lambda pdf_path, out_dir, max_pages=12: (
                ["preview-01.png"], "Rendered 1 PNG preview(s) with pdftoppm at 80 dpi.")
            rec = C.render_deck(deck, str(deck_path), str(out))
        finally:
            C._find_office_binary, C._run_office_convert, C._render_pngs = orig_find, orig_conv, orig_png
        self.assertEqual(rec["mode"], "office_png")
        self.assertTrue(rec["is_office_render"])
        self.assertEqual(rec["renderer"], "libreoffice+poppler")
        self.assertEqual(rec["previews"], ["preview.pdf", "preview-01.png"])
        self.assertEqual(rec["png_previews"], ["preview-01.png"])
        self.assertEqual(rec["banner"], "")
        self.assertTrue((out / "preview.pdf").is_file())
        (out / "preview-01.png").write_bytes(png_ok)
        deck.write(str(out / "deck.pptx"))
        jdump(out / "render_record.json", rec)
        jdump(out / "result.json", {"limitations": [], "uncertainty": []})
        ver = C.verify_dir(str(out), available_fonts=[])
        self.assertTrue(check_by_id(ver, "V13")["ok"], check_by_id(ver, "V13")["issues"])
        (out / "preview-01.png").write_bytes(b"not-a-png" + b"x" * 200)
        ver2 = C.verify_dir(str(out), available_fonts=[])
        self.assertIn("render_preview_missing", issue_codes(check_by_id(ver2, "V13")))
        bad_rec = dict(rec, mode="office_png", png_previews=[])
        jdump(out / "render_record.json", bad_rec)
        ver3 = C.verify_dir(str(out), available_fonts=[])
        self.assertIn("render_mode_inconsistent", issue_codes(check_by_id(ver3, "V13")))

        out2 = self.tmp / "fallback_out"
        out2.mkdir()
        try:
            C._find_office_binary = lambda: "fake-soffice"
            C._run_office_convert = lambda office, dp, rd: (False, None, "conversion failed")
            rec2 = C.render_deck(deck, str(deck_path), str(out2))
        finally:
            C._find_office_binary, C._run_office_convert = orig_find, orig_conv
        self.assertEqual(rec2["mode"], "html_fallback")
        self.assertFalse(rec2["is_office_render"])
        self.assertTrue(rec2["office_available"])
        self.assertEqual(rec2["office_binary"], "fake-soffice")
        self.assertIn("produced no usable PDF", rec2["notes"][0])
        self.assertTrue(rec2["density_estimated"])
        self.assertEqual(rec2["png_previews"], [])
        self.assertIn("\u975e Office \u6e32\u67d3", (out2 / "preview.html").read_text(encoding="utf8"))

    def test_layout_matching_cascade_and_insert_layout_map(self):
        import slides_edit as SE

        def ph(t):
            pos = {"title": (0.85, 0.45, 11.65, 1.35, 3200),
                   "ctrTitle": (0.85, 1.55, 11.65, 1.5, 3600),
                   "subTitle": (0.85, 3.35, 11.65, 1.3, 2200),
                   "body": (0.85, 1.95, 11.65, 4.4, 2000),
                   "obj": (0.85, 1.95, 11.65, 4.4, 2000),
                   "dt": (0.85, 6.95, 3.0, 0.35, 1000),
                   "ftr": (4.0, 6.95, 5.5, 0.35, 1000),
                   "sldNum": (11.15, 6.95, 1.35, 0.35, 1000)}[t]
            d = {"type": t, "x": pos[0], "y": pos[1], "cx": pos[2], "cy": pos[3], "sz": pos[4]}
            if t == "ftr":
                d["text"] = "SYNTH FOOTER"
            return d

        def lay(name, typ, types):
            return {"name": name, "type": typ, "placeholders": [ph(t) for t in types]}

        tpl = {"theme": {"name": "T", "major": "Calibri Light", "minor": "Calibri", "accent": "1F4E79", "text": "1F1F1F"},
               "slides": [], "layouts": [
                   lay("Core", "obj", ["title", "body", "ftr", "sldNum"]),
                   lay("Bullets", "obj", ["title", "body", "ftr", "sldNum"]),
                   lay("Section Divider", "secHead", ["title", "dt", "ftr", "sldNum"]),
                   lay("Tpl Obj", "obj", ["title", "obj", "ftr", "sldNum"]),
                   lay("Tpl Cover", "title", ["ctrTitle", "subTitle", "ftr", "sldNum"]),
                   lay("Tpl Content", "obj", ["title", "body", "ftr", "sldNum"])]}
        start = {"theme": {"name": "O", "major": "Times New Roman", "minor": "Arial", "accent": "7F3F00", "text": "222222"},
                 "layouts": [
                     lay("Bullets", "obj", ["title", "body", "ftr", "sldNum"]),
                     lay("section divider", "secHead", ["title", "ftr", "sldNum"]),
                     lay("Old Obj", "obj", ["title", "obj", "ftr", "sldNum"]),
                     lay("Old Core", "obj", ["title", "body", "dt"]),
                     lay("Legacy Cover", "title", ["ctrTitle", "body", "ftr", "sldNum"])],
                 "slides": [
                     {"layout": "Bullets", "title": "S1", "body": ["Body one."]},
                     {"layout": "section divider", "title": "S2"},
                     {"layout": "Old Obj", "title": "S3", "body": ["Body three."]},
                     {"layout": "Old Core", "title": "S4", "body": ["Body four."]},
                     {"layout": "Legacy Cover", "title": "S5", "body": ["Body five."]}]}
        tpl_path = self.tmp / "template.pptx"
        start_path = self.tmp / "starting.pptx"
        S.build_deck_from_spec(tpl).write(str(tpl_path))
        S.build_deck_from_spec(start).write(str(start_path))
        adapted, report = S.adapt_to_template(S.Deck.from_file(str(start_path)), S.Deck.from_file(str(tpl_path)))
        self.assertTrue(report["adapted"])
        by_sl = {x["slide"]: x for x in report["slide_layouts"]}
        self.assertEqual([by_sl[i]["matched_by"] for i in (1, 2, 3, 4, 5)],
                         ["name", "name_ci", "signature", "core_signature", "scored"])
        self.assertEqual(report["layout_map"]["Old Core"], "Core")
        self.assertEqual(report["layout_map"]["Legacy Cover"], "Tpl Cover")
        self.assertEqual(S.resolve_target("ppt/slides/slide1.xml", {"target": "..\\media\\image1.png", "mode": ""}),
                         "ppt/media/image1.png")
        self.assertEqual(S.resolve_target("ppt/slides/slide1.xml", {"target": "/ppt/media/x.png", "mode": ""}),
                         "ppt/media/x.png")

        src = self.tmp / "source.md"
        src.write_text("Electrode A retained 87.3% after 1200 cycles.", encoding="utf8")
        case = {"constraints": {"slide_count": 1, "max_bullets": 4, "max_bullet_chars": 100,
                                "max_title_chars": 60, "notes_min_chars": 10},
                "starting_deck": str(start_path), "template_pptx": str(tpl_path), "source": str(src)}
        plan = {"schema": PL.SCHEMA, "slides": [
            {"action": "insert", "layout": "Legacy Cover", "title": "Inserted", "bullets": ["Body point."],
             "claim": "Body point.", "notes": "Speaker note for inserted slide.", "evidence": [], "reason": "insert test"}]}
        built = SE._build_deck(case, plan, str(self.tmp / "build"))
        self.assertNotIn("template_layout_fallback", [u.get("kind") for u in built["uncertainty"]])
        summ = S.summary(built["final_deck"])["slides"]
        self.assertEqual(len(summ), 1)
        self.assertEqual(summ[0]["layout_name"], "Tpl Cover")
        self.assertEqual(built["adapt_report"]["layout_map"]["Legacy Cover"], "Tpl Cover")


class Round4PlanAndContractTest(TmpCase):
    def test_pdf_external_order_ocr_cjk_and_notes_context(self):
        import types
        orig_which, orig_run = PL.shutil.which, PL.subprocess.run
        calls = []

        def fake_external_run(cmd, **kw):
            calls.append(list(cmd))
            if "-layout" in cmd:
                return types.SimpleNamespace(returncode=0, stdout=b"Layout text 87.3%", stderr=b"")
            return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

        try:
            PL.shutil.which = lambda name: "pdftotext" if name == "pdftotext" else None
            PL.subprocess.run = fake_external_run
            txt, err = PL._pdf_external("paper.pdf")
        finally:
            PL.shutil.which, PL.subprocess.run = orig_which, orig_run
        self.assertEqual(txt, "Layout text 87.3%")
        self.assertIsNone(err)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("-layout", calls[0])
        self.assertIn("-layout", calls[1])

        def fake_ocr_run(cmd, **kw):
            if cmd[0] == "pdftoppm":
                prefix = cmd[-1]
                with open(prefix + "-1.png", "wb") as fh:
                    fh.write(b"\x89PNG\r\n\x1a\n" + b"0" * 32)
                return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
            if cmd[0] == "tesseract":
                if "-l" in cmd:
                    return types.SimpleNamespace(returncode=0, stdout=b"Scanned text 87.3%", stderr=b"")
                return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
            return types.SimpleNamespace(returncode=1, stdout=b"", stderr=b"")

        try:
            PL.shutil.which = lambda name: name if name in ("tesseract", "pdftoppm") else None
            PL.subprocess.run = fake_ocr_run
            ocr_txt, ocr_note = PL._pdf_ocr("scan.pdf")
        finally:
            PL.shutil.which, PL.subprocess.run = orig_which, orig_run
        self.assertIn("Scanned text 87.3%", ocr_txt)
        self.assertIn("tesseract OCR", ocr_note)
        self.assertIn("chi_sim+eng", ocr_note)
        self.assertIn("1 page(s)", ocr_note)
        self.assertIn("verify", ocr_note)

        scan = self.tmp / "scan.pdf"
        scan.write_bytes(b"%PDF-1.4\n%%EOF\n")
        o_ext, o_lib, o_builtin, o_ocr = PL._pdf_external, PL._pdf_lib_extract, PL._pdf_builtin_extract, PL._pdf_ocr
        try:
            PL._pdf_external = lambda p: (None, None)
            PL._pdf_lib_extract = lambda p: None
            PL._pdf_builtin_extract = lambda data: ""
            PL._pdf_ocr = lambda p: ("OCR says 91.2% retention.",
                                     "text recognised with tesseract OCR (eng, 1 page(s); verify wording manually)")
            rt, rnote = PL._read_pdf(str(scan))
        finally:
            PL._pdf_external, PL._pdf_lib_extract, PL._pdf_builtin_extract, PL._pdf_ocr = o_ext, o_lib, o_builtin, o_ocr
        self.assertIn("91.2%", rt)
        self.assertIn("tesseract OCR", rnote)

        self.assertFalse(PL._is_low_value("\u7535\u6781\u6750\u6599\u5faa\u73af1200\u6b21\u540e\u5bb9\u91cf\u4fdd\u630187.3%\u3002"))
        self.assertTrue(PL._is_low_value("\u7ed3\u679c\u89c1\u4e0b\u8868\u3002"))
        self.assertTrue(PL._is_low_value("TODO fill this slide"))
        self.assertTrue(PL._is_low_value("Value is 87.3%."))

        zh = PL.make_notes("zh", "\u6838\u5fc3\u7ed3\u8bba", ["\u8981\u70b9\u4e00"], 80, context="\u6765\u6e90\u7ec6\u8282 87.3%")
        self.assertIn("\u6765\u6e90\u7ec6\u8282 87.3%", zh)
        en = PL.make_notes("en", "Core claim", ["point"], 80, context="Source detail 87.3%")
        self.assertIn("Add this source context: Source detail 87.3%", en)

        pool = [{"idx": 1, "text": "battery cycling retention was 87.3%"},
                {"idx": 2, "text": "cycling data analysis"}]
        best, _btxt = PL._slide_context(PL.tokens("battery retention after cycling"), pool, set())
        self.assertEqual(best["idx"], 1)
        best2, _btxt2 = PL._slide_context(PL.tokens("battery retention after cycling"), pool, {1})
        self.assertEqual(best2["idx"], 2)

        source = ("Electrode A retained 87.3% capacity after 1200 cycles at 1 C.\n"
                  "Electrode B retained 91.2% capacity after 800 cycles at 2 C.\n"
                  "Electrode B delivered 145 mAh g-1 at 0.5 C.")
        baseline = [{"title": "Electrode A retained 87.3% capacity in 1200 cycles test", "body": ["x" * 130],
                     "notes": "", "layout_name": "Title and Content",
                     "placeholders": [{"ph": "title"}, {"ph": "body"}]}]
        constraints = {"slide_count": 1, "max_bullets": 1, "max_bullet_chars": 80,
                       "max_title_chars": 70, "notes_min_chars": 80, "language": "en"}
        plan = PL.build_auto_plan(source, baseline, constraints)
        slide = plan["slides"][0]
        self.assertIn("Add this source context: Electrode B retained 91.2%", slide["notes"])
        vres = PL.validate_plan(plan, constraints, 1, PL.norm_ws(source), baseline_slides=baseline)
        self.assertTrue(vres["ok"], vres["issues"])

    def test_auto_plan_context_figure_evidence_and_v08(self):
        # Auto-plan notes quote a source-context sentence; if that sentence cites a
        # figure/table, the same sentence must be attached to the slide evidence.
        source = ("Electrode A retained 87.3% capacity after 1200 cycles at 1 C.\n"
                  "The electrode cycling retention curves in Fig. 7 compare electrode performance after 1200 cycles.\n"
                  "Electrode impedance fell after cycling.\n")
        baseline = [{"title": "Electrode A retained 87.3% capacity in 1200 cycles test", "body": ["x" * 130],
                     "notes": "", "layout_name": "Title and Content",
                     "placeholders": [{"ph": "title"}, {"ph": "body"}]}]
        constraints = {"slide_count": 1, "max_bullets": 1, "max_bullet_chars": 80,
                       "max_title_chars": 70, "notes_min_chars": 80, "language": "en"}
        plan = PL.build_auto_plan(source, baseline, constraints)
        slide = plan["slides"][0]
        self.assertIn("Add this source context: The electrode cycling retention curves in Fig. 7", slide["notes"])
        ctx_ev = [e for e in slide["evidence"] if e.get("supports") == "speaker note context"]
        self.assertEqual(len(ctx_ev), 1)
        self.assertIn("Fig. 7", ctx_ev[0]["quote"])
        self.assertTrue(ctx_ev[0].get("figure"))
        text = " ".join([slide["title"]] + slide["bullets"] + [slide["notes"]])
        covered = set()
        for e in slide["evidence"]:
            covered |= PL.fig_keys(e.get("quote", ""))
            for key in ("figure", "table"):
                if e.get(key):
                    covered |= PL.fig_keys(str(e[key]))
        self.assertTrue(PL.fig_keys(text) <= covered, (PL.fig_keys(text), covered))
        vres = PL.validate_plan(plan, constraints, 1, PL.norm_ws(source), baseline_slides=baseline)
        self.assertTrue(vres["ok"], vres["issues"])

        source_full = ("Electrode A retained 87.3% capacity after 1200 cycles at 1 C.\n"
                       "The electrode cycling retention curves in Fig. 7 compare electrode performance after 1200 cycles.\n"
                       "Electrode impedance fell after cycling.\n"
                       "Electrode B retained 91.2% capacity after 800 cycles at 2 C.\n"
                       "The electrode synthesis followed a two-step heating protocol.\n")
        case_dir = make_case(self.tmp, overrides={
            "constraints": {"audience": "fictional group meeting", "minutes": 4, "slide_count": 1,
                            "max_bullets": 2, "max_bullet_chars": 95, "max_title_chars": 64,
                            "notes_min_chars": 60, "language": "en"}})
        (case_dir / "sample_source.md").write_text(source_full, encoding="utf8")
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out, "--auto")
        self.assertEqual(rc, 0, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["verification"]["ok"], res["verification"]["issues"])
        self.assertNotIn("figure_reference_without_evidence", issue_codes(res["verification"]))

    def test_contract_camelcase_fuzzy_and_derived_fields(self):
        fields = ["caseId", "slideTitles", "slideCount", "speakerNotes", "evidenceCount",
                  "finalDeckPath", "renderedPreviewFiles", "verificationOk", "verificationErrors",
                  "versionCount", "currentVersion", "renderMode", "templateUsed",
                  "nativeEditable", "naiveCompare", "totally_unmapped_xyz_field"]
        case_dir = make_case(self.tmp, overrides={"output_contract": {"required_fields": fields}})
        out = self.tmp / "out"
        rc, stdout, err = run_cli("run", "--case", case_dir, "--out", out)
        self.assertEqual(rc, 1, stdout + err)
        res = jload(out / "result.json")
        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["contract_field_unmapped"], ["totally_unmapped_xyz_field"])
        self.assertIsNone(res["totally_unmapped_xyz_field"])
        unmapped = [u for u in res["uncertainty"] if u.get("kind") == "contract_field_unmapped"]
        self.assertEqual([u.get("field") for u in unmapped], ["totally_unmapped_xyz_field"])
        cmap = res["contract_field_map"]
        self.assertEqual(cmap["caseId"], "case_id")
        self.assertEqual(cmap["slideTitles"], "derived:slide_titles")
        self.assertEqual(cmap["slideCount"], "derived:slide_count")
        self.assertEqual(cmap["speakerNotes"], "derived:speaker_notes")
        self.assertEqual(cmap["evidenceCount"], "derived:evidence_count")
        self.assertEqual(cmap["finalDeckPath"], "derived:deck_path")
        self.assertEqual(cmap["renderedPreviewFiles"], "derived:previews")
        self.assertEqual(cmap["verificationOk"], "derived:verification_ok")
        self.assertEqual(cmap["verificationErrors"], "derived:verification_errors")
        self.assertEqual(cmap["versionCount"], "derived:version_count")
        self.assertEqual(cmap["currentVersion"], "derived:current_version")
        self.assertEqual(cmap["renderMode"], "derived:render_mode")
        self.assertEqual(cmap["templateUsed"], "template_applied")
        self.assertEqual(cmap["nativeEditable"], "derived:native_editable")
        self.assertEqual(cmap["naiveCompare"], "naive_compare")
        self.assertIsNone(cmap["totally_unmapped_xyz_field"])
        self.assertEqual(res["caseId"], res["case_id"])
        self.assertEqual(res["slideTitles"], [s["title"] for s in res["slide_outline"]["slides"]])
        self.assertEqual(res["slideCount"], len(res["slide_outline"]["slides"]))
        self.assertEqual(len(res["speakerNotes"]), res["slideCount"])
        self.assertGreaterEqual(res["evidenceCount"], 5)
        self.assertEqual(res["finalDeckPath"], res["deliverables"]["deck"])
        self.assertEqual(res["renderedPreviewFiles"], res["render_record"]["previews"])
        self.assertEqual(res["verificationOk"], res["verification"]["ok"])
        self.assertEqual(res["verificationErrors"], res["verification"]["errors"])
        self.assertEqual(res["versionCount"], res["revision"]["count"])
        self.assertEqual(res["currentVersion"], res["revision"]["current"])
        self.assertEqual(res["renderMode"], res["render_record"]["mode"])
        self.assertIs(res["templateUsed"], True)
        self.assertIs(res["nativeEditable"], True)
        self.assertEqual(res["naiveCompare"], res["naive_compare"])
        self.assertIn("efficiency", res["naiveCompare"])

    def test_output_contract_normalization_variants(self):
        self.assertEqual(PL.normalize_output_contract(["a", " b "])["required_fields"], ["a", "b"])
        self.assertEqual(PL.normalize_output_contract("x, y;z")["required_fields"], ["x", "y", "z"])
        norm = PL.normalize_output_contract({"required_fields": ["one"], "description": "kept"})
        self.assertEqual(norm["required_fields"], ["one"])
        self.assertEqual(norm["description"], "kept")
        self.assertEqual(PL.normalize_output_contract({"fields": {"a": True, "b": {"required": False}}})["required_fields"], ["a"])
        self.assertEqual(PL.normalize_output_contract({"must_include": "p\nq"})["required_fields"], ["p", "q"])
        self.assertEqual(PL.normalize_output_contract({"requiredKeys": ["k1", "k2"]})["required_fields"], ["k1", "k2"])
        self.assertEqual(PL.normalize_output_contract({"mustInclude": ["m"]})["required_fields"], ["m"])
        self.assertEqual(PL.normalize_output_contract({"outputFields": ["o1"]})["required_fields"], ["o1"])
        self.assertEqual(PL.normalize_output_contract({"schema": "x", "note": "meta", "flag": False,
                                                       "slide_outline": {"required": True},
                                                       "extra": {"required": False}})["required_fields"], ["slide_outline"])
        self.assertEqual(PL.normalize_output_contract(None), {})

        d = self.tmp / "load_oc"
        d.mkdir()
        (d / "s.md").write_text("Electrode A retained 87.3% after 1200 cycles.", encoding="utf8")
        jdump(d / "case.json", {"case_id": "oc-1", "source": "s.md", "output_contract": ["a", " b "]})
        loaded = PL.load_case(str(d))
        self.assertEqual(loaded["case_id"], "oc-1")
        self.assertEqual(loaded["output_contract"]["required_fields"], ["a", "b"])
        jdump(d / "case.json", {"case_id": "oc-2", "source": "s.md",
                                "output_contract": {"requiredFields": ["x", "y"], "note": "n"}})
        loaded2 = PL.load_case(str(d))
        self.assertEqual(loaded2["output_contract"]["required_fields"], ["x", "y"])


class Round4EdgeInputTest(TmpCase):
    def test_image_formats_package_unquote_and_font_warn(self):
        import struct
        bmp = bytearray(54)
        bmp[0:2] = b"BM"
        struct.pack_into("<i", bmp, 18, 320)
        struct.pack_into("<i", bmp, 22, -200)
        info = C._image_info(bytes(bmp))
        self.assertEqual((info["format"], info["width"], info["height"]), ("bmp", 320, 200))
        tiff = bytearray(b"II*\x00" + struct.pack("<I", 8))
        tiff += struct.pack("<H", 2)
        tiff += struct.pack("<HHIH", 256, 3, 1, 640) + b"\x00\x00"
        tiff += struct.pack("<HHII", 257, 4, 1, 480)
        tiff += b"\x00\x00\x00\x00"
        info = C._image_info(bytes(tiff))
        self.assertEqual((info["format"], info["width"], info["height"]), ("tiff", 640, 480))
        emf = bytearray(44)
        emf[0:4] = b"\x01\x00\x00\x00"
        emf[40:44] = b" EMF"
        self.assertEqual(C._image_info(bytes(emf))["format"], "emf")
        self.assertEqual(C._image_info(bytes(emf))["width"], 0)
        self.assertEqual(C._image_info(b"\xd7\xcd\xc6\x9a" + b"\x00" * 30)["format"], "wmf")
        self.assertEqual(C._image_info(b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg"></svg>')["format"], "svg")
        self.assertEqual(C._image_info(b"plain-bytes")["format"], "unknown")

        d = self.tmp / "img"
        decks = S.build_sample_decks(str(d), SPEC)
        deck = S.Deck.from_file(decks["starting"])
        issues_ok, data_ok = C.check_images(deck)
        self.assertEqual([i for i in issues_ok if i["severity"] == "error"], [])
        self.assertGreaterEqual(data_ok["pictures"], 1)
        deck.put("ppt/media/image1.xyz", b"mystery-bytes-not-an-image")
        for name in list(deck.parts):
            if name.startswith("ppt/slides/_rels/") and b"image1.png" in deck.parts[name]:
                deck.put(name, deck.parts[name].replace(b"image1.png", b"image1.xyz"))
        issues_unk, _ = C.check_images(deck)
        sev_codes = [(i["severity"], i["code"]) for i in issues_unk]
        self.assertIn(("warn", "image_format_unverified"), sev_codes)
        self.assertFalse([i for i in issues_unk if i["severity"] == "error"])
        deck.put("ppt/media/image1.xyz", bytes(bmp))
        issues_bmp, data_bmp = C.check_images(deck)
        self.assertFalse([i for i in issues_bmp if i["severity"] == "error"])
        self.assertEqual(data_bmp["items"][0]["format"], "bmp")

        deck2 = S.Deck.from_file(decks["starting"])
        deck2.put("ppt/media/image 2.png", S.tiny_png())
        slide_part = S.pres_entries(deck2)[0]["part"]
        rels = S.read_rels(deck2, slide_part)
        rels["rIdEnc"] = {"type": S.R + "/image", "target": "../media/image%202.png", "mode": ""}
        S.write_rels(deck2, slide_part, rels)
        pkg_issues, _ = C.check_package(deck2)
        self.assertFalse([i for i in pkg_issues if i["code"] == "dangling_relationship"], pkg_issues)

        fspec = {"name": "fontcheck", "theme": {"major": "Fictional Display Script", "minor": "Calibri",
                                                  "accent": "1F4E79", "text": "1F1F1F"},
                 "layouts": [{"name": "L", "type": "obj", "placeholders": [
                     {"type": "title", "x": 0.8, "y": 0.4, "cx": 11.8, "cy": 1.2, "sz": 3200},
                     {"type": "body", "x": 0.8, "y": 1.9, "cx": 11.8, "cy": 4.5, "sz": 2000}]}],
                 "slides": [{"layout": "L", "title": "T", "body": ["B"],
                             "title_style": {"font": "Fictional Display Script", "sz": 3200}}]}
        fdeck = S.build_deck_from_spec(fspec)
        f_issues, _ = C.check_fonts(fdeck)
        high = [i for i in f_issues if i["code"] == "font_substitution_risk_high"]
        self.assertTrue(high)
        self.assertTrue(all(i["severity"] == "warn" for i in high))
        self.assertFalse([i for i in f_issues if i["severity"] == "error"])

    def test_numeric_baseline_notes_and_subtitle_slot_rules(self):
        spec = {"name": "notes-check", "layouts": [{"name": "L", "type": "obj", "placeholders": [
            {"type": "title", "x": 0.8, "y": 0.4, "cx": 11.8, "cy": 1.2, "sz": 3200},
            {"type": "body", "x": 0.8, "y": 1.9, "cx": 11.8, "cy": 4.5, "sz": 2000}]}],
            "slides": [{"layout": "L", "title": "Kept", "body": ["Stable result."],
                        "notes": "Original trial used 77.7% loading."}]}
        deck = S.build_deck_from_spec(spec)
        diff = {"pages": [{"slide": 1, "action": "keep", "final_present": True, "text_changed": False,
                           "baseline_title": "Kept", "baseline_bullets": ["Stable result."],
                           "baseline_notes": "Original trial used 77.7% loading."}]}
        issues, data = C.check_numeric(deck, "Stable result in source.", baseline_deck=None, diff=diff)
        self.assertEqual(issues, [])
        self.assertGreaterEqual(data["traced_baseline"], 1)
        page_no_notes = dict(diff["pages"][0])
        page_no_notes.pop("baseline_notes")
        issues2, _ = C.check_numeric(deck, "Stable result in source.", baseline_deck=None,
                                     diff={"pages": [page_no_notes]})
        self.assertIn("unsupported_number", [i["code"] for i in issues2])

        constraints = {"slide_count": 1, "max_bullets": 4, "max_bullet_chars": 100,
                       "max_title_chars": 60, "notes_min_chars": 10, "language": "en"}
        source_flat = "Lab meeting draft covers rate performance in the synthetic study."
        baseline_slides = [{"title": "Lab meeting draft", "body": [], "notes": "",
                            "placeholders": [{"ph": "ctrTitle"}, {"ph": "subTitle"}]}]
        plan = {"schema": PL.SCHEMA, "slides": [{
            "action": "edit", "source_slide": 1, "title": "Lab meeting draft", "bullets": [],
            "notes": "Speaker notes long enough for validation.",
            "evidence": [{"quote": "Lab meeting draft covers rate performance", "supports": "title"}]}]}
        vres = PL.validate_plan(plan, constraints, 1, source_flat, baseline_slides=baseline_slides)
        self.assertTrue(vres["ok"], vres["issues"])
        self.assertIn(("warn", "content_body_slot_absent"),
                      [(i["severity"], i["code"]) for i in vres["issues"]])
        b_body = [{"title": "Body slide", "body": [], "notes": "",
                   "placeholders": [{"ph": "title"}, {"ph": "body"}]}]
        plan_bad = {"schema": PL.SCHEMA, "slides": [{
            "action": "edit", "source_slide": 1, "title": "Body slide", "bullets": [],
            "notes": "Speaker notes long enough for validation.",
            "evidence": [{"quote": "Lab meeting draft covers rate performance", "supports": "title"}]}]}
        vbad = PL.validate_plan(plan_bad, constraints, 1, source_flat, baseline_slides=b_body)
        self.assertFalse(vbad["ok"])
        self.assertIn("missing_bullets", [i["code"] for i in vbad["issues"]])

        sub_spec = {"name": "subtitle-only", "layouts": [{"name": "Title Slide", "type": "title", "placeholders": [
            {"type": "ctrTitle", "x": 0.85, "y": 1.55, "cx": 11.65, "cy": 1.5, "sz": 3600},
            {"type": "subTitle", "x": 0.85, "y": 3.35, "cx": 11.65, "cy": 1.3, "sz": 2200}]}],
            "slides": [{"layout": "Title Slide", "title": "Solo title", "body": [""]}]}
        sub_deck = S.build_deck_from_spec(sub_spec)
        rec = C.slide_records(sub_deck)[0]
        self.assertEqual(rec["bullets"], [])
        self.assertTrue(rec["has_body_slot"])
        self.assertFalse(rec["has_content_body_slot"])
        out = self.tmp / "v04out"
        out.mkdir()
        sub_deck.write(str(out / "deck.pptx"))
        jdump(out / "result.json", {"constraints": dict(constraints, slide_count=1),
                                    "limitations": [], "uncertainty": []})
        ver = C.verify_dir(str(out), available_fonts=[])
        v04 = check_by_id(ver, "V04")
        self.assertEqual(v04["errors"], 0)
        self.assertNotIn("missing_bullets", [i["code"] for i in v04["issues"]])
