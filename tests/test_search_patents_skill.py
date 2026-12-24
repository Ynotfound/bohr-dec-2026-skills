"""Self-tests for the search-patents skill deliverable (offline, stdlib only)."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SKILL_DIR = REPO / "skills" / "search-patents"
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import sp_compare
import sp_family
import sp_legal
import sp_numbers
import sp_pdf
import sp_pipeline
import sp_search
import sp_verify

SAMPLE_PATH = SKILL_DIR / "assets" / "sample_case.json"
CLI = str(SCRIPTS_DIR / "patents.py")


def load_sample():
    return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))


_SAMPLE = {}


def sample_core():
    if "core" not in _SAMPLE:
        _SAMPLE["core"] = sp_verify.seal(load_sample())
    return copy.deepcopy(_SAMPLE["core"])


def source(sid="s_green", level="green", **kw):
    item = {"source_id": sid, "name": "Test source " + sid, "version": "v1",
            "query_date": "2099-11-30", "license_level": level}
    item.update(kw)
    return item


def patent(rid, num, **kw):
    fields = kw.pop("fields", {})
    rec = {"record_id": rid, "kind": "patent", "source_id": kw.pop("source_id", "s_green"),
           "source_locator": "test/%s#loc" % rid, "fields": fields}
    if num is not None:
        rec["numbers"] = [num]
    rec.update(kw)
    return rec


def literature(rid, title, **kw):
    fields = {"title": title}
    fields.update(kw.pop("fields", {}))
    rec = {"record_id": rid, "kind": "literature",
           "source_id": kw.pop("source_id", "s_green"),
           "source_locator": "test/%s#loc" % rid, "fields": fields}
    rec.update(kw)
    return rec


def bundle_of(records, queries, sources=None, **extra):
    b = {"case_id": "test-case", "synthetic": True, "as_of": "2099-12-01",
         "stale_days": 180, "min_score": 1.5,
         "sources": sources if sources is not None else [source()],
         "records": records, "queries": queries}
    b.update(extra)
    return b


def run_bundle(records, queries, sources=None, **extra):
    bb = bundle_of(records, queries, sources, **extra)
    return bb, sp_verify.seal(bb)


def qmap(core):
    return {q["query_id"]: q for q in core["query_results"]}


def hmap(q):
    return {h["record_id"]: h for h in q["hits"]}


def error_codes(fn):
    try:
        fn()
    except sp_pipeline.BundleError as exc:
        return [iss.get("code") for iss in exc.issues]
    raise AssertionError("expected BundleError")


def _build_pdf(objects, root=1, xref_stream=False, bad_startxref=False, compress=True):
    """Build a minimal valid PDF for offline extractor tests (objects: [(num, bytes|(dict, stream))])."""
    out = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for num, body in objects:
        offsets[num] = len(out)
        out += ("%d 0 obj\n" % num).encode()
        if isinstance(body, tuple):
            d, raw = body
            d = d.rstrip()
            inner = d[:-2]
            if compress:
                raw2 = zlib.compress(raw)
                inner += b" /Filter /FlateDecode"
            else:
                raw2 = raw
            inner += (" /Length %d >>" % len(raw2)).encode()
            out += inner + b"\nstream\n" + raw2 + b"\nendstream"
        else:
            out += body
        out += b"\nendobj\n"
    if xref_stream:
        xnum = max(n for n, _ in objects) + 1
        offsets[xnum] = len(out)
        rows = bytearray()
        for i in range(xnum + 1):
            if i in offsets:
                rows += bytes([1]) + offsets[i].to_bytes(4, "big") + bytes([0])
            else:
                rows += bytes([0]) + (0).to_bytes(4, "big") + bytes([255])
        raw = zlib.compress(bytes(rows))
        d = ("<< /Type /XRef /Size %d /W [1 4 1] /Root %d 0 R /Length %d /Filter /FlateDecode >>"
             % (xnum + 1, root, len(raw))).encode()
        out += ("%d 0 obj\n" % xnum).encode() + d + b"\nstream\n" + raw + b"\nendstream\nendobj\n"
        out += b"startxref\n%d\n%%%%EOF\n" % (999999 if bad_startxref else offsets[xnum])
        return bytes(out)
    size = max(n for n, _ in objects) + 1
    xref_pos = len(out)
    out += ("xref\n0 %d\n" % size).encode()
    out += b"0000000000 65535 f \n"
    for i in range(1, size):
        if i in offsets:
            out += ("%010d 00000 n \n" % offsets[i]).encode()
        else:
            out += b"0000000000 65535 f \n"
    out += ("trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (size, root, 12345 if bad_startxref else xref_pos)).encode()
    return bytes(out)


def _simple_pdf_objects():
    content = (b"BT /F1 12 Tf 72 720 Td (Hello Patent World) Tj "
               b"0 -14 Td [(Cl) -20 (aim) 30 ( 1: A device)] TJ "
               b"0 -14 Td (Line three \\(quoted\\)) Tj ET")
    return [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"),
        (3, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>"),
        (4, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 5 0 R >> >> /Contents 7 0 R >>"),
        (5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"),
        (6, (b"<< >>", content)),
        (7, (b"<< >>", b"BT /F1 10 Tf 1 0 0 1 72 700 Tm (Second page claim text) Tj ET")),
    ]


def _scan_pdf_objects():
    return [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"),
        (3, b"<< /Type /Page /Parent 2 0 R /Resources << /XObject << /Im0 4 0 R >> >> "
            b"/Contents 5 0 R >>"),
        (4, (b"<< /Type /XObject /Subtype /Image /Width 4 /Height 4 "
             b"/ColorSpace /DeviceGray /BitsPerComponent 8 >>", bytes(range(16)))),
        (5, (b"<< >>", b"q 100 0 0 100 50 600 cm /Im0 Do Q")),
    ]


def failure_ids(report):
    return [f.get("id") for f in report.get("failures") or []]


def check_ok(report, cid):
    return {c["id"]: c["ok"] for c in report["checks"]}[cid]


class TestMetadataAndHygiene(unittest.TestCase):
    def test_frontmatter_and_metadata_files(self):
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        fm = skill_md.split("---", 2)[1]
        self.assertRegex(fm, r"(?m)^name:\s*search-patents\s*$")
        desc_lines = [ln for ln in fm.splitlines() if ln.startswith("description:")]
        self.assertEqual(len(desc_lines), 1)
        desc = desc_lines[0].split(":", 1)[1].strip()
        self.assertTrue(desc.startswith('"') and desc.endswith('"'))
        self.assertRegex(desc, "[\u4e00-\u9fff]")
        self.assertRegex(desc, r"[A-Za-z]{4,}")
        for rel in ("references/rules.md", "references/contract.md", "references/runbook.md",
                    "scripts/patents.py", "assets/sample_case.json", "SUBMISSION.md",
                    "GITHUB_URL.txt", "LICENSE.txt", "agents/openai.yaml"):
            self.assertTrue((SKILL_DIR / rel).is_file(), rel)
        github = (SKILL_DIR / "GITHUB_URL.txt").read_text(encoding="utf-8").splitlines()
        self.assertEqual(github, [
            "https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-patents",
            "SKILL.md"])
        lic = (SKILL_DIR / "LICENSE.txt").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 Ynotfound", lic)
        sub = (SKILL_DIR / "SUBMISSION.md").read_text(encoding="utf-8")
        for heading in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(heading, sub)
        self.assertIn("自造样例，不代表官方评分", sub)

    def test_utf8_no_bom_and_size_limits(self):
        files = [p for p in SKILL_DIR.rglob("*") if p.is_file()]
        self.assertLessEqual(len(files), 50)
        total = 0
        banned_ext = {".pyc", ".pyo", ".tmp", ".log", ".exe", ".dll", ".so", ".zip",
                      ".tar", ".gz", ".png", ".jpg", ".jpeg", ".pdf"}
        for p in files:
            rel = p.relative_to(SKILL_DIR).as_posix()
            self.assertFalse(p.is_symlink(), rel)
            self.assertNotIn("__pycache__", p.parts, rel)
            self.assertNotIn(p.suffix.lower(), banned_ext, rel)
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, rel)
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), rel)
            data.decode("utf-8")
            total += len(data)
        self.assertLessEqual(total, 2 * 1024 * 1024)


    def test_round4_docs_and_assets_sync(self):
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        for token in ("search-patents 1.2", "sp_pdf.py", "pdf <file.pdf>", "ocr_required",
                      "R-ACCESS-BLOCKED", "U-AUTH-REQUIRED", "## 五问答复", "1200",
                      "license_boundary"):
            self.assertIn(token, skill_md)
        ct = (SKILL_DIR / "references" / "contract.md").read_text(encoding="utf-8")
        for token in ("material_extraction", "access_error", "ocr_required", "1.2 版增强",
                      "license_boundary", "LICENSE-BOUNDARY"):
            self.assertIn(token, ct)
        rb = (SKILL_DIR / "references" / "runbook.md").read_text(encoding="utf-8")
        for token in ("patents.py\" pdf", "R-ACCESS-BLOCKED", "SP-PDF-", "1.2 版新增",
                      "SP-LICENSE-BOUNDARY-MISSING", "license_boundary"):
            self.assertIn(token, rb)
        rl = (SKILL_DIR / "references" / "rules.md").read_text(encoding="utf-8")
        for token in ("PDF-TEXT", "ACCESS-ERROR", "U-QUERY-NOT-EXECUTED", "text_truncated", "1.2",
                      "R-LICENSE-BOUNDARY-MISSING", "许可边界逐项记录", "number_value"):
            self.assertIn(token, rl)
        ck = (SKILL_DIR / "references" / "checklists.md").read_text(encoding="utf-8")
        for token in ("R-ACCESS-BLOCKED", "PDF-TEXT", "ACCESS-ERROR", "1200", "ocr_required",
                      "LICENSE-BOUNDARY", "R-LICENSE-BOUNDARY-MISSING"):
            self.assertIn(token, ck)
        qt = json.loads((SKILL_DIR / "assets" / "query_templates.json").read_text(encoding="utf-8"))
        self.assertTrue(any(r["code"] == "R-ACCESS-BLOCKED" for r in qt["review_codes"]))
        self.assertTrue(any(r["code"] == "R-LICENSE-BOUNDARY-MISSING" for r in qt["review_codes"]))
        self.assertEqual(set(qt["access_error_categories"]),
                         {"auth_required", "rate_limited", "source_unavailable", "not_executed",
                          "execution_error"})
        self.assertEqual(qt["green_display_limits"]["claims_excerpt"], 1200)
        self.assertEqual(qt["green_display_limits"]["claim_version_excerpt"], 1000)
        for alias in ("patent_number", "query_number", "number_value", "value"):
            self.assertIn(alias, qt["query_field_aliases"]["number"])
        self.assertIn("retention", qt["license_boundary"]["fields"])
        self.assertIn("confidentiality", qt["license_boundary"]["fields"])
        self.assertEqual(set(qt["license_boundary"]["status_values"]),
                         {"complete", "partial_not_declared"})
        self.assertEqual(qt["pdf_extraction"]["extractor"], "scripts/sp_pdf.py")
        self.assertEqual(len(qt["verification_checks"]), 11)
        sub = (SKILL_DIR / "SUBMISSION.md").read_text(encoding="utf-8")
        for token in ("search-patents/1.2", "sp_pdf.py", "578,269", "44 个 unittest",
                      "license_boundary", "R-LICENSE-BOUNDARY-MISSING", "44 个离线自测",
                      "00e91d044ac9b5e991df1cd743a8c33c81a9e6888594dd18e0d13d6fd7c08be6",
                      "b8d8e421226cc77ad8c9981aa9ee28945b0c0b87118d7931e18fc62ce6337c13",
                      "自造样例，不代表官方评分"):
            self.assertIn(token, sub)
        for stale in ("570,959", "568,001", "41 个 unittest", "Ran 41 tests"):
            self.assertNotIn(stale, sub)


class TestNumberNormalization(unittest.TestCase):
    def test_normalize_jurisdictions_kinds_and_bad_input(self):
        good = [
            ("US 2099/000001 A1", None, "US-2099000001-A1", "US:2099000001", "A1", "publication"),
            ("US2099000002A1", None, "US-2099000002-A1", "US:2099000002", "A1", "publication"),
            ("US 11,111,111 B2", None, "US-11111111-B2", "US:11111111", "B2", "grant"),
            ("EP 4 099 001 B1", None, "EP-4099001-B1", "EP:4099001", "B1", "grant"),
            ("WO 2099/123456 A1", None, "WO-2099123456-A1", "WO:2099123456", "A1", "publication"),
            ("CN 114000000 A", None, "CN-114000000-A", "CN:114000000", "A", "publication"),
            ("JP 2099-999999 A", None, "JP-2099999999-A", "JP:2099999999", "A", "publication"),
            ("KR 2099-000001 A", None, "KR-2099000001-A", "KR:2099000001", "A", "publication"),
            ("DE 102099000001 A1", None, "DE-102099000001-A1", "DE:102099000001", "A1", "publication"),
            ("US 18/990,001", "application", "US-18990001", "US:18990001", None, "application"),
            ("US 62/990,001", "priority", "US-62990001", "US:62990001", None, "priority"),
            ("PCT/US2099/012345", None, "US-2099012345", "US:2099012345", None, "pct_application"),
        ]
        for raw, dtype, canon, base, kind, ntype in good:
            n = sp_numbers.normalize_number(raw, declared_type=dtype)
            self.assertEqual(n["canonical"], canon, raw)
            self.assertEqual(n["base_key"], base, raw)
            self.assertEqual(n["kind_code"], kind, raw)
            self.assertEqual(n["number_type"], ntype, raw)
            self.assertEqual([d["code"] for d in n["diagnostics"]], [], raw)
            self.assertTrue(sp_numbers.is_valid_canonical(canon), raw)
        bad = [
            ("", {"SP-NUM-EMPTY"}, None, None),
            ("abc", {"SP-NUM-NO-DIGITS"}, None, None),
            ("US 12", {"SP-NUM-TOO-SHORT", "SP-NUM-TYPE-UNKNOWN"}, None, None),
            ("2099/000001 A1", {"SP-NUM-NO-COUNTRY"}, None, "??:2099000001"),
            ("ZZ 2099/000001 A1", {"SP-NUM-UNKNOWN-COUNTRY"}, "ZZ-2099000001-A1", "ZZ:2099000001"),
        ]
        for raw, expected_codes, canon, base in bad:
            n = sp_numbers.normalize_number(raw)
            self.assertEqual({d["code"] for d in n["diagnostics"]}, expected_codes, raw)
            self.assertEqual(n["canonical"], canon, raw)
            self.assertEqual(n["base_key"], base, raw)
        for badc in ("bad", "US-12", "US-2099000001-B2-X", "?-2099000001"):
            self.assertFalse(sp_numbers.is_valid_canonical(badc), badc)
        for okc in ("US-2099000001-A1", "US-2099000001", "US-2099000001-B2"):
            self.assertTrue(sp_numbers.is_valid_canonical(okc), okc)


class TestSampleQueries(unittest.TestCase):
    def test_number_queries_family_expansion_and_kind_mismatch(self):
        core = sample_core()
        qs = qmap(core)
        nq1, nq2, nq3, nqk = qs["nq1"], qs["nq2"], qs["nq3"], qs["nq_kind"]
        self.assertEqual(
            [(h["record_id"], h["score"], h["match_basis"]["match_kind"]) for h in nq1["hits"]],
            [("P1", 1.0, "direct_base_kind"), ("P2", 0.5, "family_member"), ("P3", 0.5, "family_member")])
        self.assertEqual([h["record_id"] for h in nq2["hits"]], ["P2", "P1", "P3"])
        self.assertEqual(nq2["hits"][0]["score"], 1.0)
        for h in nq1["hits"][1:]:
            self.assertIn("U-FAMILY-MEMBER-LINKED", h["flags"])
            self.assertEqual(h["match_basis"]["via_records"], ["P1"])
            self.assertIn("shared_priority", h["match_basis"]["family_link_bases"])
        self.assertEqual(nq1["status"], "matched")
        for flag in ("U-FAMILY-NONEXHAUSTIVE", "U-FAMILY-MEMBER-LINKED",
                     "U-CLAIM-VERSIONS-DIFFER", "U-LEGAL-CONFLICT", "U-LEGAL-UNVERIFIED"):
            self.assertIn(flag, nq1["flags"])
        self.assertEqual(nq1["hits"][0]["match_basis"]["matched_number"]["canonical"],
                         "US-2099000001-A1")
        p3k = hmap(nqk)["P1"]
        self.assertEqual(p3k["score"], 0.9)
        self.assertEqual(p3k["match_basis"]["match_kind"], "direct_base_kind_diff")
        self.assertEqual(p3k["match_basis"]["same_base_kinds"], ["A1"])
        self.assertIn("U-KIND-NOT-MATCHED", nqk["flags"])
        self.assertEqual(nq3["status"], "no_match")
        self.assertEqual(nq3["hits"], [])
        self.assertEqual([(n["record_id"], n["reason"]) for n in nq3["near_misses"]],
                         [("P6", "same_digits_other_jurisdiction")])
        for flag in ("U-NO-MATCH", "U-NEAR-MISS"):
            self.assertIn(flag, nq3["flags"])
        fq = qs["fq1"]
        self.assertEqual([(h["record_id"], h["score"], h["match_basis"]["match_kind"])
                          for h in fq["hits"]],
                         [("P1", 0.8, "family_id_observed"), ("P2", 0.8, "family_id_observed"),
                          ("P3", 0.8, "family_id_observed")])

    def test_family_observed_only_links(self):
        fields = {"title": "Shared solid electrolyte title", "keywords": ["solid electrolyte"],
                  "abstract": "shared abstract solid electrolyte", "applicants": ["Acme Labs"],
                  "ipc_cpc": ["H01M 10/0562"]}
        records = [
            {"record_id": "A", "kind": "patent", "source_id": "s_green", "source_locator": "t#A",
             "family_links": [{"type": "continuation", "to": "C", "locator": "t#A-link"}],
             "numbers": [{"type": "publication", "value": "US 2099/000001 A1"},
                         {"type": "priority", "value": "US 62/990,001"}],
             "fields": dict(fields)},
            {"record_id": "B", "kind": "patent", "source_id": "s_green", "source_locator": "t#B",
             "family_links": [{"type": "continuation", "to": "US 2099/777777 A1", "locator": "t#B-missing"}],
             "numbers": [{"type": "publication", "value": "US 2099/000002 A1"},
                         {"type": "priority", "value": "US 62/990,001"}],
             "fields": {"title": "Second member", "abstract": "x"}},
            {"record_id": "C", "kind": "patent", "source_id": "s_green", "source_locator": "t#C",
             "numbers": [{"type": "publication", "value": "EP 2099/000003 A1"}],
             "fields": {"title": "Third member", "abstract": "x"}},
            {"record_id": "D", "kind": "patent", "source_id": "s_green", "source_locator": "t#D",
             "numbers": [{"type": "publication", "value": "US 2099/000004 A1"}],
             "fields": dict(fields)},
            {"record_id": "F", "kind": "patent", "source_id": "s_green", "source_locator": "t#F",
             "numbers": [{"type": "publication", "value": "US 2099/000001 A1"}],
             "fields": {"title": "Same number sibling", "abstract": "x"}},
        ]
        queries = [{"query_id": "qA", "type": "number", "number": "US 2099/000001 A1"}]
        _, core = run_bundle(records, queries)
        fam = core["families"]
        self.assertEqual(fam["scope"], "observed_links_only")
        self.assertFalse(fam["exhaustive"])
        for it in fam["items"]:
            self.assertEqual(it["scope"], "observed_links_only")
            self.assertFalse(it["exhaustive"])
            self.assertEqual(it["claim_scope_equal"], "unknown")
        by_first = {it["members"][0]: it for it in fam["items"]}
        big = by_first["A"]
        self.assertEqual(big["members"], ["A", "B", "C", "F"])
        self.assertEqual(big["link_bases"], ["explicit_continuation", "shared_number", "shared_priority"])
        self.assertEqual(big["shared_priority_keys"], ["US:62990001"])
        self.assertEqual(by_first["D"]["members"], ["D"])
        self.assertEqual(by_first["D"]["link_bases"], [])
        self.assertEqual(len(fam["unresolved_links"]), 1)
        self.assertEqual(fam["unresolved_links"][0]["record_id"], "B")
        self.assertEqual(fam["unresolved_links"][0]["reason"], "target_not_in_corpus")
        self.assertIn("U-FAMILY-LINK-UNRESOLVED", [u["code"] for u in core["uncertainties"]])
        q = qmap(core)["qA"]
        self.assertEqual([(h["record_id"], h["score"], h["match_basis"]["match_kind"])
                          for h in q["hits"]],
                         [("A", 1.0, "direct_base_kind"), ("F", 1.0, "direct_base_kind"),
                          ("B", 0.5, "family_member"), ("C", 0.5, "family_member")])
        self.assertNotIn("D", hmap(q))
        self.assertIn("U-FAMILY-MEMBER-LINKED", q["flags"])
        hf = hmap(q)["F"]["family"]
        self.assertEqual(hf["observed_family_id"], big["observed_family_id"])
        self.assertEqual(hf["members"], ["A", "B", "C", "F"])
        self.assertFalse(hf["exhaustive"])
        self.assertEqual(hf["claim_scope_equal"], "unknown")

    def test_invalid_number_query_and_empty_topic(self):
        records = [patent("A", {"type": "publication", "value": "US 2099/000001 A1"},
                          fields={"title": "Solid electrolyte plate", "keywords": ["solid electrolyte"],
                                  "abstract": "solid electrolyte plate", "applicants": ["Acme"],
                                  "ipc_cpc": ["H01M 10/0562"]})]
        queries = [
            {"query_id": "qbad", "type": "number", "number": "US 12"},
            {"query_id": "qempty", "type": "topic", "keywords": ["the", "of"]},
            {"query_id": "qnocc", "type": "number", "number": "2099/000001 A1"},
        ]
        _, core = run_bundle(records, queries)
        qs = qmap(core)
        self.assertEqual(qs["qbad"]["status"], "invalid")
        self.assertEqual(qs["qbad"]["hits"], [])
        self.assertIn("U-NUMBER-INVALID", qs["qbad"]["flags"])
        self.assertNotIn("U-NO-MATCH", qs["qbad"]["flags"])
        self.assertTrue(qs["qbad"]["notes"])
        self.assertEqual(qs["qempty"]["status"], "invalid")
        self.assertIn("U-TOPIC-EMPTY", qs["qempty"]["flags"])
        self.assertTrue(qs["qempty"]["notes"])
        self.assertNotIn("U-NO-MATCH", qs["qempty"]["flags"])
        self.assertEqual(qs["qnocc"]["status"], "matched")
        self.assertEqual([h["record_id"] for h in qs["qnocc"]["hits"]], ["A"])
        self.assertEqual(qs["qnocc"]["hits"][0]["score"], 0.95)
        self.assertIn("U-JURISDICTION-INFERRED", qs["qnocc"]["flags"])
        self.assertEqual(core["status"], "partial")
        self.assertEqual(core["summary"]["queries_invalid"], 2)
        self.assertTrue(core["verification"]["verified"])
        self.assertEqual(core["verification"]["checks_passed"], 10)
        self.assertEqual(core["verification"]["checks_total"], 10)

    def test_sample_legal_unverified_conflict_and_stale(self):
        core = sample_core()
        legal = core["legal_status"]
        p1 = legal["P1"]
        self.assertEqual(p1["assessment"], "observed_only_unverified")
        self.assertFalse(p1["official_register_checked"])
        self.assertEqual(p1["current_official_status"], "unknown")
        self.assertFalse(p1["conflict"])
        self.assertTrue(p1["needs_human_review"])
        self.assertIn("U-LEGAL-UNVERIFIED", p1["uncertainty_codes"])
        self.assertNotIn("U-LEGAL-CONFLICT", p1["uncertainty_codes"])
        self.assertIn("非官方", p1["headline"])
        self.assertNotIn("官方登记观察状态：", p1["headline"])
        p6 = legal["P6"]
        self.assertEqual(p6["assessment"], "unknown_no_observation")
        self.assertEqual(p6["observations"], [])
        self.assertEqual(p6["current_official_status"], "unknown")
        self.assertEqual(set(p6["uncertainty_codes"]), {"U-LEGAL-UNVERIFIED", "U-LEGAL-NO-OBSERVATION"})
        self.assertIn("未核验官方登记", p6["headline"])
        p3 = legal["P3"]
        self.assertEqual(p3["assessment"], "conflict_unresolved")
        self.assertTrue(p3["conflict"])
        self.assertTrue(p3["needs_human_review"])
        self.assertEqual(p3["current_official_status"], "unknown")
        self.assertEqual(p3["conflicting_statuses"], ["granted", "pending"])
        self.assertEqual(p3["observed_statuses"], ["granted", "pending"])
        self.assertIn("U-LEGAL-CONFLICT", p3["uncertainty_codes"])
        self.assertIn("冲突", p3["headline"])
        p4 = legal["P4"]
        self.assertTrue(p4["stale"])
        self.assertEqual(p4["assessment"], "observed_only_unverified")
        self.assertIn("U-LEGAL-STALE", p4["uncertainty_codes"])
        self.assertEqual(p4["current_official_status"], "unknown")
        self.assertEqual(core["summary"]["legal_conflicts"], 1)
        self.assertFalse(core["summary"]["official_legal_status_verified"])
def legal_obs(source_id, raw_text, source_type, as_of, official):
    return {"source_id": source_id, "source_type": source_type, "raw_text": raw_text,
            "as_of": as_of, "is_official_register": official,
            "source_locator": "legal/%s#%s" % (source_id, as_of)}


class TestLegalStatus(unittest.TestCase):
    def _legal_bundle(self):
        records = [
            patent("O1", {"type": "publication", "value": "US 2099/000011 A1"}, source_id="s_off",
                   fields={"title": "Official fresh active", "abstract": "x"},
                   legal_status_observations=[legal_obs("s_off", "Status: Active", "official_register", "2099-01-10", True)]),
            patent("O2", {"type": "publication", "value": "US 2099/000012 A1"}, source_id="s_off",
                   fields={"title": "Official stale active", "abstract": "x"},
                   legal_status_observations=[legal_obs("s_off", "Status: Active", "official_register", "2098-01-01", True)]),
            patent("O3", {"type": "publication", "value": "US 2099/000013 A1"}, source_id="s_off",
                   fields={"title": "Aggregator claimed official", "abstract": "x"},
                   legal_status_observations=[legal_obs("s_off", "Status: Active", "aggregator", "2099-01-10", True)]),
            patent("O4", {"type": "publication", "value": "US 2099/000014 A1"}, source_id="s_off",
                   fields={"title": "Official and aggregator conflict", "abstract": "x"},
                   legal_status_observations=[
                       legal_obs("s_off", "Status: Active", "official_register", "2099-01-10", True),
                       legal_obs("s_off", "Status: Abandoned", "third_party_database", "2099-01-20", False)]),
            patent("R1", {"type": "publication", "value": "US 2099/000015 A1"}, source_id="s_green",
                   fields={"title": "Restricted obs only", "abstract": "x"},
                   legal_status_observations=[legal_obs("s_red", "Status: Active", "corpus_status_record", "2099-01-10", False)]),
        ]
        sources = [source("s_off", "green"), source("s_green", "green"), source("s_red", "red")]
        queries = [{"query_id": "q-" + r["record_id"], "type": "number",
                    "number": r["numbers"][0]["value"]} for r in records]
        return run_bundle(records, queries, sources, case_id="legal-mini", as_of="2099-02-01",
                          stale_days=60)

    def test_legal_official_register_fresh_and_stale(self):
        _, core = self._legal_bundle()
        self.assertTrue(core["verification"]["verified"])
        legal = core["legal_status"]
        o1 = legal["O1"]
        self.assertEqual(o1["assessment"], "official_register_observed")
        self.assertTrue(o1["official_register_checked"])
        self.assertEqual(o1["current_official_status"], "active")
        self.assertFalse(o1["conflict"])
        self.assertNotIn("U-LEGAL-UNVERIFIED", o1["uncertainty_codes"])
        self.assertTrue(o1["headline"].startswith("官方登记观察状态："))
        o2 = legal["O2"]
        self.assertEqual(o2["assessment"], "observed_only_unverified")
        self.assertFalse(o2["official_register_checked"])
        self.assertEqual(o2["current_official_status"], "unknown")
        self.assertTrue(o2["stale"])
        self.assertEqual(set(o2["uncertainty_codes"]), {"U-LEGAL-UNVERIFIED", "U-LEGAL-STALE"})
        self.assertNotIn("官方登记观察状态：", o2["headline"])
        self.assertIn("非官方", o2["headline"])
        o3 = legal["O3"]
        self.assertEqual(o3["assessment"], "observed_only_unverified")
        self.assertFalse(o3["official_register_checked"])
        self.assertEqual(o3["current_official_status"], "unknown")
        self.assertEqual(o3["observations"][0]["source_type"], "aggregator")
        self.assertEqual(o3["uncertainty_codes"], ["U-LEGAL-UNVERIFIED"])
        o4 = legal["O4"]
        self.assertEqual(o4["assessment"], "official_observed_but_conflict")
        self.assertTrue(o4["official_register_checked"])
        self.assertEqual(o4["current_official_status"], "active")
        self.assertTrue(o4["conflict"])
        self.assertEqual(o4["conflicting_statuses"], ["abandoned", "active"])
        self.assertTrue(o4["needs_human_review"])
        self.assertIn("U-LEGAL-CONFLICT", o4["uncertainty_codes"])
        self.assertTrue(core["summary"]["official_legal_status_verified"])
        self.assertEqual(core["summary"]["legal_conflicts"], 1)
        qs = qmap(core)
        self.assertNotIn("U-LEGAL-UNVERIFIED", qs["q-O1"]["flags"])
        self.assertIn("U-LEGAL-STALE", qs["q-O2"]["flags"])
        self.assertIn("U-LEGAL-CONFLICT", qs["q-O4"]["flags"])

    def test_legal_restricted_observation_only(self):
        _, core = self._legal_bundle()
        r1 = core["legal_status"]["R1"]
        self.assertEqual(r1["assessment"], "unknown_restricted_observation_only")
        self.assertFalse(r1["official_register_checked"])
        self.assertEqual(r1["current_official_status"], "unknown")
        self.assertEqual(r1["observations"], [])
        self.assertEqual(r1["restricted_observations"], 1)
        self.assertEqual(set(r1["uncertainty_codes"]),
                         {"U-LEGAL-UNVERIFIED", "U-LEGAL-RESTRICTED-OBSERVATION"})
        self.assertIn("受限", r1["headline"])
        self.assertNotIn("官方登记观察状态：", r1["headline"])
        q = qmap(core)["q-R1"]
        self.assertIn("U-LEGAL-RESTRICTED-OBSERVATION", q["flags"])
        self.assertIn("U-LEGAL-UNVERIFIED", q["flags"])
        self.assertEqual([h["record_id"] for h in q["hits"]], ["R1"])


class TestLicenseAndTopic(unittest.TestCase):
    def test_license_gating_yellow_red_and_unregistered(self):
        sources = [source("s_green", "green"), source("s_yel", "yellow"), source("s_red", "red")]
        records = [
            patent("G1", {"type": "publication", "value": "US 2099/000001 A1"}, source_id="s_green",
                   fields={"title": "Gatingphrase green record", "keywords": ["gatingphrase"],
                           "abstract": "Abstractword " * 50, "claims_text": "Claimword " * 130,
                           "applicants": ["Acme"]}),
            patent("Y1", {"type": "publication", "value": "US 2099/000002 A1"}, source_id="s_yel",
                   fields={"title": "Gatingphrase " + "Longtitleword " * 20, "keywords": ["gatingphrase"],
                           "abstract": "Abstractword " * 40, "claims_text": "Claimword " * 40}),
            literature("R1", "Gatingphrase redsecretpayload restricted", source_id="s_red",
                        fields={"keywords": ["gatingphrase"],
                                "abstract": "redsecretpayload abstract should never appear"}),
            patent("U1", {"type": "publication", "value": "US 2099/000003 A1"}, source_id="s_unknown",
                   fields={"title": "Gatingphrase unregistered record", "keywords": ["gatingphrase"],
                           "abstract": "unregistered abstract", "claims_text": "claim text"}),
        ]
        queries = [{"query_id": "qt", "type": "topic", "keywords": ["gatingphrase"]}]
        _, core = run_bundle(records, queries, sources, case_id="license-mini")
        q = qmap(core)["qt"]
        self.assertEqual(q["status"], "matched")
        hits = hmap(q)
        self.assertEqual(set(hits), {"G1", "Y1", "U1"})
        self.assertEqual([h["record_id"] for h in q["hits"]], ["G1", "U1", "Y1"])
        g1 = hits["G1"]
        self.assertEqual(g1["license"]["level"], "green")
        self.assertLessEqual(len(g1["abstract"]), 600)
        self.assertEqual(len(g1["abstract"]), 600)
        self.assertLessEqual(len(g1["claims_excerpt"]), 1200)
        self.assertEqual(len(g1["claims_excerpt"]), 1200)
        self.assertEqual(g1["truncated"], {"abstract": True, "claims_excerpt": True})
        self.assertNotIn("U-LICENSE-YELLOW", g1["flags"])
        y1 = hits["Y1"]
        self.assertEqual(y1["license"]["level"], "yellow")
        self.assertLessEqual(len(y1["title"]), 200)
        self.assertLessEqual(len(y1["abstract"]), 160)
        self.assertLessEqual(len(y1["claims_excerpt"]), 160)
        self.assertEqual(y1["truncated"], {"title": True, "abstract": True, "claims_excerpt": True})
        self.assertIn("full_text", y1["license"]["fields_withheld"])
        self.assertIn("full_claims", y1["license"]["fields_withheld"])
        self.assertIn("U-LICENSE-YELLOW", y1["flags"])
        u1 = hits["U1"]
        self.assertEqual(u1["license"]["level"], "yellow")
        self.assertIn("U-LICENSE-YELLOW", u1["flags"])
        self.assertIn("U-RESTRICTED-WITHHELD", q["flags"])
        self.assertEqual([(x["record_id"], x["license_level"], x["potential_match"])
                          for x in q["restricted_items"]], [("R1", "red", True)])
        restricted = q["restricted_items"][0]
        for forbidden in ("title", "abstract", "claims_excerpt", "text", "raw_text"):
            self.assertNotIn(forbidden, restricted)
        self.assertNotIn("redsecretpayload", json.dumps(core, ensure_ascii=False))
        self.assertNotIn("R1", hits)
        self.assertNotIn("R1", [c["record_id"] for c in core["candidates"]])
        by_src = {s["source_id"]: s for s in core["sources"]}
        self.assertTrue(by_src["s_unknown"]["implicit"])
        self.assertEqual(by_src["s_unknown"]["license_level"], "yellow")
        self.assertIn("来源未登记", by_src["s_unknown"]["degradation"])
        self.assertIn("SP-LICENSE-UNREGISTERED", [u["code"] for u in core["uncertainties"]])
        self.assertEqual(core["status"], "partial")
        self.assertTrue(core["verification"]["verified"])

    def test_topic_scoring_basis_and_threshold(self):
        records = [
            patent("A", {"type": "publication", "value": "US 2099/000001 A1"},
                   fields={"title": "Solid electrolyte separator", "abstract": "Anode interface",
                           "keywords": ["separator"], "applicants": ["Acme"],
                           "ipc_cpc": ["H01M 10/0562"]}),
            patent("C", {"type": "publication", "value": "US 2099/000003 A1"},
                   fields={"title": "Solid electrolyte variant", "abstract": "Anode interface",
                           "keywords": ["separator"], "applicants": ["Acme"],
                           "ipc_cpc": ["H01M 10/05"]}),
            patent("B", {"type": "publication", "value": "US 2099/000002 A1"},
                   fields={"title": "Other separator", "abstract": "Anode interface",
                           "keywords": ["separator"], "applicants": ["Acme"],
                           "ipc_cpc": ["H01M 50/443"]}),
        ]
        queries = [{"query_id": "qt", "type": "topic", "keywords": ["solid electrolyte"],
                    "ipc_cpc": ["H01M 10/0562"]}]
        _, core = run_bundle(records, queries, case_id="topic-mini")
        q = qmap(core)["qt"]
        self.assertEqual(q["status"], "matched")
        hits = hmap(q)
        self.assertEqual([(h["record_id"], h["score"]) for h in q["hits"]], [("A", 5.5), ("C", 4.3)])
        ba = hits["A"]["match_basis"]["score_components"]
        self.assertEqual(ba["keyword_score"], 3.5)
        self.assertEqual(ba["classification_score"], 2.0)
        self.assertEqual(ba["applicant_score"], 0.0)
        self.assertEqual(ba["citation_score"], 0.0)
        self.assertEqual(ba["keyword_matches"][0]["field"], "title")
        self.assertEqual(ba["keyword_matches"][0]["coverage"], 1.0)
        self.assertTrue(ba["keyword_matches"][0]["phrase"])
        self.assertEqual(ba["keyword_matches"][0]["points"], 3.5)
        self.assertEqual(ba["classification_matches"][0]["level"], "exact")
        bc = hits["C"]["match_basis"]["score_components"]
        self.assertEqual(bc["classification_score"], 0.8)
        self.assertEqual(bc["classification_matches"][0]["level"], "subgroup_prefix")
        self.assertEqual(hits["A"]["relevance_basis"], ba)
        screened = {x["record_id"]: x for x in q["screened_out"]}
        self.assertEqual(set(screened), {"B"})
        self.assertEqual(screened["B"]["reason"], "below_min_score")
        self.assertEqual(screened["B"]["score"], 0.25)
        self.assertEqual(screened["B"]["min_score"], 1.5)
        self.assertEqual(screened["B"]["basis"]["classification_matches"][0]["level"], "same_subclass")
        self.assertIn("U-SCREENED-OUT", q["flags"])
        self.assertNotIn("B", hits)

    def test_topic_applicant_seed_citation_and_date_filter(self):
        records = [
            patent("A", {"type": "publication", "value": "US 2099/000011 A1"},
                   fields={"title": "Sodium anode collector", "abstract": "Current collector",
                           "applicants": ["Northwind Energy Labs"],
                           "citations": ["US 2099/000002 A1"], "priority_date": "2099-03-01"}),
            patent("B", {"type": "publication", "value": "US 2099/000012 A1"},
                   fields={"title": "Solid electrolyte pilot plant", "abstract": "Pilot line",
                           "applicants": ["Northwind Energy Labs Tokyo"], "priority_date": "2099-04-01"}),
            patent("C", {"type": "publication", "value": "US 2099/000013 A1"},
                   fields={"title": "Solid electrolyte archive", "abstract": "Archive",
                           "applicants": ["Northwind Energy Labs"], "priority_date": "2098-12-31"}),
            patent("D", {"type": "publication", "value": "US 2099/000014 A1"},
                   fields={"title": "Solid electrolyte undated", "abstract": "Undated",
                           "applicants": ["Northwind Energy Labs"]}),
            patent("E", {"type": "publication", "value": "US 2099/000015 A1"},
                   fields={"title": "Solid electrolyte memo", "abstract": "Memo",
                           "applicants": ["Northwind Energy Labs"], "priority_date": "2099-05-01"}),
        ]
        queries = [{"query_id": "qt", "type": "topic", "keywords": ["solid electrolyte"],
                    "applicants": ["Northwind Energy Labs"], "seed_numbers": ["US 2099/000002 A1"],
                    "date_from": "2099-01-01", "date_to": "2099-06-30"}]
        _, core = run_bundle(records, queries, case_id="topic-meta")
        q = qmap(core)["qt"]
        self.assertEqual([(h["record_id"], h["score"]) for h in q["hits"]],
                         [("D", 5.0), ("E", 5.0), ("B", 4.25), ("A", 2.5)])
        hits = hmap(q)
        a = hits["A"]["match_basis"]["score_components"]
        self.assertEqual(a["keyword_score"], 0.0)
        self.assertEqual(a["applicant_score"], 1.5)
        self.assertEqual(a["applicant_matches"][0]["level"], "exact")
        self.assertEqual(a["citation_score"], 1.0)
        self.assertEqual(a["citation_matches"][0]["seed_base_key"], "US:2099000002")
        b = hits["B"]["match_basis"]["score_components"]
        self.assertEqual(b["applicant_score"], 0.75)
        self.assertEqual(b["applicant_matches"][0]["level"], "token_subset")
        self.assertEqual(b["keyword_score"], 3.5)
        d = hits["D"]
        self.assertIn("U-DATE-MISSING", d["flags"])
        self.assertIsNone(d["match_basis"]["date_filter"]["date_used"])
        self.assertEqual(hits["E"]["match_basis"]["date_filter"]["date_used"], "2099-05-01")
        screened = {x["record_id"]: x for x in q["screened_out"]}
        self.assertEqual(set(screened), {"C"})
        self.assertEqual(screened["C"]["reason"], "date_out_of_range")
        self.assertEqual(screened["C"]["score"], 5.0)
        self.assertEqual(screened["C"]["date_filter"]["date_used"], "2098-12-31")
        self.assertIn("U-SCREENED-OUT", q["flags"])
        self.assertIn("U-DATE-MISSING", q["flags"])
        self.assertTrue(core["verification"]["verified"])


class TestValidationAndContract(unittest.TestCase):
    def test_bundle_validation_errors_readable(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            missing = error_codes(lambda: sp_pipeline.load_json(str(td / "missing.json")))
            self.assertEqual(missing, ["SP-IO-READ"])
            bad_json = td / "bad.json"
            bad_json.write_text("{\n  \"a\": 1,\n  \"b\": }\n", encoding="utf-8")
            try:
                sp_pipeline.load_json(str(bad_json))
                self.fail("expected BundleError")
            except sp_pipeline.BundleError as exc:
                self.assertEqual(exc.issues[0]["code"], "SP-IO-JSON")
                self.assertIn("第3行", exc.issues[0]["message"])
                self.assertIn("bad.json", exc.issues[0]["message"])
            arr = td / "arr.json"
            arr.write_text("[1, 2]", encoding="utf-8")
            self.assertEqual(error_codes(lambda: sp_pipeline.load_json(str(arr))), ["SP-IO-TYPE"])
            bad_enc = td / "enc.json"
            bad_enc.write_bytes(b"{\"case_id\": \"\xff\"}")
            self.assertEqual(error_codes(lambda: sp_pipeline.load_json(str(bad_enc))),
                             ["SP-IO-ENCODING"])
            for payload, code in (
                    ({"case_id": "x", "records": {}, "queries": []}, "SP-BUNDLE-RECORDS"),
                    ({"case_id": "x", "records": [], "queries": []}, "SP-BUNDLE-EMPTY"),
                    ({"case_id": "x", "records": [{"record_id": "A", "kind": "patent"}],
                      "queries": {}}, "SP-BUNDLE-QUERIES")):
                self.assertEqual(error_codes(lambda p=payload: sp_verify.seal(p)), [code])
        data = {
            "as_of": "bad", "stale_days": 0, "min_score": "x",
            "sources": [{"source_id": "s_bad"}, "oops"],
            "records": [
                {"record_id": "A", "kind": "patent", "source_id": "s_missing",
                 "source_locator": "t#A", "numbers": ["US 2099/000001 A1"],
                 "fields": {"title": "Solo", "abstract": "a"}},
                "not-a-dict",
                {"record_id": "A", "kind": "patent", "fields": {}},
            ],
            "queries": [],
        }
        val = sp_pipeline.validate_bundle(data)
        warn_codes = {w["code"] for w in val["warnings"]}
        for code in ("SP-CASE-ID-MISSING", "SP-ASOF-MISSING", "SP-STALE-DAYS-BAD",
                     "SP-MIN-SCORE-BAD", "SP-SOURCE-INVALID", "SP-LICENSE-MISSING",
                     "SP-SOURCE-DATE-MISSING", "SP-LICENSE-UNREGISTERED"):
            self.assertIn(code, warn_codes)
        issue_codes = {i["code"] for i in val["issues"]}
        for code in ("SP-CASE-ID-MISSING", "SP-RECORD-INVALID", "SP-RECORD-ID-DUPLICATE",
                     "SP-QUERIES-EMPTY"):
            self.assertIn(code, issue_codes)
        self.assertEqual(val["case_id"], "unspecified-case")
        self.assertEqual(val["stale_days"], 180)
        self.assertEqual(val["min_score"], 1.0)
        self.assertEqual([r["record_id"] for r in val["records"]], ["A"])
        self.assertEqual(val["sources"]["s_bad"]["license_level"], "yellow")
        self.assertTrue(val["sources"]["s_missing"]["implicit"])
        self.assertEqual(val["sources"]["s_missing"]["license_level"], "yellow")
        data["queries"] = [{"query_id": "q1", "type": "number", "number": "US 2099/000001 A1"}]
        core = sp_verify.seal(data)
        self.assertEqual(core["case_id"], "unspecified-case")
        self.assertEqual(core["status"], "partial")
        self.assertTrue(core["verification"]["verified"])
        self.assertEqual(core["query_results"][0]["status"], "matched")

    def test_contract_preservation_and_nested_unknown(self):
        contract = {
            "case_id": "placeholder", "search_results": [], "evidence_records": [],
            "uncertainty": [], "notes": [], "unknown_top": "example",
            "nested_unknown": {"label": "L", "value": "V"},
        }
        records = [patent("A", {"type": "publication", "value": "US 2099/000001 A1"},
                          fields={"title": "Solid electrolyte plate", "abstract": "solid electrolyte"}),
                   literature("L1", "Solid electrolyte review", fields={"abstract": "review"})]
        queries = [{"query_id": "q1", "type": "number", "number": "US 2099/000001 A1"}]
        bb, core = run_bundle(records, queries, case_id="contract-mini", output_contract=contract)
        self.assertEqual(core["case_id"], "contract-mini")
        self.assertEqual(core["search_results"], core["query_results"])
        self.assertEqual(core["evidence_records"], core["evidence"])
        self.assertEqual(core["uncertainty"], core["uncertainties"])
        self.assertEqual(core["notes"], core["limitations"])
        self.assertIsNone(core["unknown_top"])
        self.assertEqual(core["nested_unknown"], {"label": None, "value": None})
        self.assertEqual(core["output_contract"], contract)
        mapping = core["contract_mapping"]
        self.assertTrue(mapping["applied"])
        self.assertEqual(mapping["mapped"]["search_results"], "query_results")
        self.assertEqual(mapping["mapped"]["evidence_records"], "evidence")
        self.assertEqual(mapping["mapped"]["uncertainty"], "uncertainties")
        self.assertEqual(mapping["mapped"]["notes"], "limitations")
        for key in ("unknown_top", "nested_unknown.label", "nested_unknown.value"):
            self.assertIn(key, mapping["unmapped"])
        for canonical in ("query_results", "evidence", "uncertainties", "limitations",
                          "case_id", "sources", "status"):
            self.assertIn(canonical, core)
        report = sp_verify.verify_result(core, bb)
        self.assertTrue(report["verified"])
        self.assertTrue(check_ok(report, "C1-CONTRACT-PRESERVED"))
        self.assertEqual(report["checks_total"], 11)
class TestVerifyAndCompare(unittest.TestCase):
    def test_verify_detects_tampering_and_digest_mismatch(self):
        bundle = load_sample()
        sealed = sp_verify.seal(bundle)
        self.assertTrue(sealed["verification"]["verified"])
        base = sp_verify.verify_result(sealed, bundle)
        self.assertTrue(base["verified"])
        self.assertEqual((base["checks_passed"], base["checks_total"]), (11, 11))
        self.assertEqual(len(base["core_sha256"]), 64)
        m1 = copy.deepcopy(sealed)
        m1["status"] = "tampered"
        r1 = sp_verify.verify_result(m1, bundle)
        self.assertFalse(r1["verified"])
        self.assertIn("C10-DETERMINISM-REBUILD", failure_ids(r1))
        self.assertIn("RESULT-DIGEST", failure_ids(r1))
        m2 = copy.deepcopy(sealed)
        q = qmap(m2)["tq2"]
        yhit = [h for h in q["hits"] if h["record_id"] == "L2"][0]
        yhit["title"] = "x" * 300
        r2 = sp_verify.verify_result(m2, bundle)
        self.assertFalse(r2["verified"])
        self.assertIn("C5-LICENSE-GATING", failure_ids(r2))
        self.assertIn("RESULT-DIGEST", failure_ids(r2))
        m3 = copy.deepcopy(sealed)
        m3["verification"]["core_sha256"] = "0" * 64
        r3 = sp_verify.verify_result(m3, bundle)
        self.assertFalse(r3["verified"])
        self.assertIn("RESULT-DIGEST", failure_ids(r3))
        self.assertNotIn("C10-DETERMINISM-REBUILD", failure_ids(r3))
        m4 = copy.deepcopy(sealed)
        qmap(m4)["tq1"]["hits"][0]["record_id"] = "ZZZ-GHOST"
        r4 = sp_verify.verify_result(m4, bundle)
        self.assertFalse(r4["verified"])
        self.assertIn("C2-NO-FABRICATION-EVIDENCE", failure_ids(r4))
        self.assertIn("RESULT-DIGEST", failure_ids(r4))

    def test_verify_detects_license_legal_family_and_contract_violations(self):
        bundle = load_sample()
        sealed = sp_verify.seal(bundle)

        def body():
            b = copy.deepcopy(sealed)
            b.pop("verification", None)
            return b

        m = body()
        m["legal_status"]["P6"]["current_official_status"] = "active"
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C4-LEGAL-STATUS-HONESTY"))
        m = body()
        qmap(m)["tq2"]["hits"][1]["license"]["level"] = "red"
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C5-LICENSE-GATING"))
        m = body()
        qmap(m)["tq3"]["restricted_items"][0]["title"] = "leaked title"
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C5-LICENSE-GATING"))
        m = body()
        m["families"]["items"][0]["exhaustive"] = True
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C3-FAMILY-OBSERVED-ONLY"))
        m = body()
        qmap(m)["fq1"]["hits"][0]["rank"] = 5
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C7-ORDER-AND-COUNTS"))
        m = body()
        q = qmap(m)["tq2"]
        p4 = [h for h in q["hits"] if h["record_id"] == "P4"][0]
        p4["flags"] = [f for f in p4["flags"] if f != "U-OCR-BOUNDARY"]
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C8-OCR-BOUNDARY"))
        m = body()
        m["case_id"] = "wrong-case"
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C9-CASE-ID"))
        m = body()
        p1 = [h for h in qmap(m)["tq1"]["hits"] if h["record_id"] == "P1"][0]
        p1["numbers_normalized"][0]["base_key"] = "BAD"
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C6-NUMBER-FORMAT"))
        m = body()
        del m["custom_note_field"]
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C1-CONTRACT-PRESERVED"))
        m = body()
        m["candidates"].append({"record_id": "GHOST"})
        self.assertFalse(check_ok(sp_verify.verify_core(m, bundle), "C2-NO-FABRICATION-EVIDENCE"))
        rep = sp_verify.verify_core(body(), bundle)
        self.assertEqual(rep["checks_total"], 10)
        self.assertEqual(rep["checks_passed"], 10)
        self.assertTrue(rep["verified"])

    def test_compare_skill_beats_naive_on_sample(self):
        bundle = load_sample()
        core = sp_verify.seal(bundle)
        report = sp_compare.compare_bundle(bundle, core)
        self.assertEqual(report["case_id"], "synthetic-patent-search-001")
        self.assertIn("自测", report["note"])
        self.assertIn("不代表官方评分", report["note"])
        s, n = report["skill"], report["naive"]
        self.assertEqual((s["hits"]["tp"], s["hits"]["fp"], s["hits"]["fn"]), (26, 0, 0))
        self.assertAlmostEqual(s["hits"]["precision"], 1.0)
        self.assertAlmostEqual(s["hits"]["recall"], 1.0)
        self.assertAlmostEqual(s["hits"]["f1"], 1.0)
        self.assertEqual((s["hits"]["exact_queries"], s["hits"]["labelled_queries"]), (9, 9))
        self.assertEqual((n["hits"]["tp"], n["hits"]["fp"], n["hits"]["fn"]), (18, 1, 8))
        self.assertAlmostEqual(n["hits"]["precision"], 18 / 19, places=3)
        self.assertAlmostEqual(n["hits"]["recall"], 18 / 26, places=3)
        self.assertAlmostEqual(n["hits"]["f1"], 0.8, places=3)
        self.assertEqual((n["hits"]["exact_queries"], n["hits"]["labelled_queries"]), (5, 9))
        self.assertEqual((s["family_pairs"]["tp"], s["family_pairs"]["fp"],
                          s["family_pairs"]["fn"]), (3, 0, 0))
        self.assertAlmostEqual(s["family_pairs"]["precision"], 1.0)
        self.assertAlmostEqual(s["family_pairs"]["recall"], 1.0)
        self.assertEqual((n["family_pairs"]["tp"], n["family_pairs"]["fp"],
                          n["family_pairs"]["fn"]), (3, 7, 0))
        self.assertAlmostEqual(n["family_pairs"]["precision"], 0.3)
        self.assertAlmostEqual(n["family_pairs"]["recall"], 1.0)
        self.assertAlmostEqual(n["family_pairs"]["f1"], 0.4615, places=3)
        self.assertAlmostEqual(s["evidence_coverage"], 1.0)
        self.assertAlmostEqual(n["evidence_coverage"], 0.0)
        self.assertEqual(s["license_violations"], 0)
        self.assertEqual(n["license_violations"], 3)
        self.assertEqual(s["legal_overclaims"], 0)
        self.assertEqual(n["legal_overclaims"], 13)
        self.assertEqual(s["flag_recall"]["expected_total"], 25)
        self.assertEqual(s["flag_recall"]["matched"], 25)
        self.assertAlmostEqual(s["flag_recall"]["recall"], 1.0)
        self.assertEqual(n["flag_recall"]["matched"], 0)
        self.assertAlmostEqual(n["flag_recall"]["recall"], 0.0)
        self.assertTrue(s["determinism"])
        self.assertTrue(n["determinism"])
        self.assertGreaterEqual(len(report["conclusion"]), 6)
        self.assertEqual(len(report["per_query"]), 9)
        with tempfile.TemporaryDirectory() as tmp:
            jp = Path(tmp) / "comparison.json"
            mp = Path(tmp) / "comparison.md"
            sp_compare.write_comparison(report, str(jp), str(mp))
            self.assertFalse(jp.read_bytes().startswith(b"\xef\xbb\xbf"))
            loaded = json.loads(jp.read_text(encoding="utf-8"))
            self.assertEqual(loaded["skill"]["hits"]["f1"], 1.0)
            self.assertEqual(loaded["naive"]["license_violations"], 3)
            md = mp.read_text(encoding="utf-8")
            self.assertIn("# 朴素基线与 skill 对照（自测）", md)
            self.assertIn("| 指标 | skill | 朴素基线 |", md)
            self.assertIn("## 结论", md)
            self.assertIn("命中 F1", md)


class TestCliAndDeterminism(unittest.TestCase):
    def _cli(self, args):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return subprocess.run([sys.executable, "-B", CLI] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    def test_cli_end_to_end_demo_inspect_auto_normalize(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            demo_dir = td / "demo"
            r = self._cli(["demo", str(demo_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            self.assertTrue(out["ok"])
            self.assertTrue(out["verified"])
            self.assertTrue(out["reverify_ok"])
            self.assertEqual((out["checks_passed"], out["checks_total"]), (10, 10))
            self.assertEqual(out["case_id"], "synthetic-patent-search-001")
            self.assertEqual(sorted(out["files"]),
                             sorted(["result.json", "ledger.json", "verify.json", "brief.md",
                                     "comparison.json", "comparison.md"]))
            brief_path = demo_dir / "brief.md"
            self.assertTrue(brief_path.is_file())
            brief_text = brief_path.read_text(encoding="utf-8")
            self.assertIn("检索结果摘要", brief_text)
            self.assertIn("synthetic-patent-search-001", brief_text)
            result_path = demo_dir / "result.json"
            raw = result_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            result = json.loads(raw.decode("utf-8"))
            self.assertEqual(result["case_id"], "synthetic-patent-search-001")
            self.assertEqual(result["status"], "ok")
            for key in ("case_id", "results", "evidence", "sources", "status", "uncertainty",
                        "limitations", "custom_note_field"):
                self.assertIn(key, result)
            self.assertEqual(result["results"], result["query_results"])
            self.assertEqual(result["custom_note_field"], {"label": None, "value": None})
            self.assertTrue(result["verification"]["verified"])
            self.assertEqual(result["verification"]["checks_passed"], 10)
            for name in ("ledger.json", "verify.json", "comparison.json"):
                self.assertIsInstance(json.loads((demo_dir / name).read_text(encoding="utf-8")), dict)
            md = (demo_dir / "comparison.md").read_text(encoding="utf-8")
            self.assertIn("## 结论", md)
            r = self._cli(["verify", str(result_path), str(SAMPLE_PATH)])
            self.assertEqual(r.returncode, 0, r.stderr)
            report = json.loads(r.stdout)
            self.assertTrue(report["ok"])
            self.assertTrue(report["verified"])
            self.assertEqual((report["checks_passed"], report["checks_total"]), (11, 11))
            tampered = copy.deepcopy(result)
            tampered["status"] = "partial"
            tampered_path = td / "tampered.json"
            tampered_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
            r = self._cli(["verify", str(tampered_path), str(SAMPLE_PATH)])
            self.assertEqual(r.returncode, 1, r.stderr)
            rep2 = json.loads(r.stdout)
            self.assertFalse(rep2["ok"])
            self.assertIn("RESULT-DIGEST", failure_ids(rep2))
            self.assertIn("C10-DETERMINISM-REBUILD", failure_ids(rep2))
            run_dir = td / "run-out"
            r = self._cli(["run", str(SAMPLE_PATH), str(run_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            run_res = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(run_res["verification"]["core_sha256"],
                             result["verification"]["core_sha256"])
            self.assertEqual(sp_pipeline.canonical_json(run_res),
                             sp_pipeline.canonical_json(result))
            r = self._cli(["inspect", str(SAMPLE_PATH)])
            self.assertEqual(r.returncode, 0, r.stderr)
            insp = json.loads(r.stdout)
            self.assertEqual(insp["case_id"], "synthetic-patent-search-001")
            self.assertEqual((insp["records_like_list_found"], insp["queries_like_list_found"],
                              insp["sources_like_list_found"]), (9, 9, 3))
            self.assertIn("custom_note_field", insp["output_contract_keys"])
            r = self._cli(["normalize", "US 2099/000001 A1", "US 12"])
            self.assertEqual(r.returncode, 0, r.stderr)
            norm = json.loads(r.stdout)
            self.assertTrue(norm["ok"])
            self.assertEqual(norm["items"][0]["canonical"], "US-2099000001-A1")
            self.assertIsNone(norm["items"][1]["canonical"])
            self.assertIn("SP-NUM-TOO-SHORT", norm["items"][1]["diagnostics"])
            auto_bundle = td / "auto.json"
            r = self._cli(["auto", str(SAMPLE_PATH), str(auto_bundle)])
            self.assertEqual(r.returncode, 0, r.stderr)
            auto_out = json.loads(r.stdout)
            self.assertTrue(auto_out["ok"])
            self.assertGreater(auto_out["todo_count"], 0)
            ab = json.loads(auto_bundle.read_text(encoding="utf-8"))
            self.assertTrue(ab["_auto_generated"])
            self.assertGreater(len(ab["_todo"]), 0)
            self.assertEqual(ab["case_id"], "synthetic-patent-search-001")
            self.assertEqual((len(ab["records"]), len(ab["queries"]), len(ab["sources"])), (9, 9, 3))
            self.assertEqual(ab["output_contract"], load_sample()["output_contract"])
            self.assertEqual(ab["as_of"], "2099-12-01")
            r = self._cli(["bogus"])
            self.assertEqual(r.returncode, 2)
            self.assertIn("未知命令", r.stderr)
            r = self._cli(["inspect", str(td / "nope.json")])
            self.assertEqual(r.returncode, 2)
            self.assertIn("SP-IO-READ", r.stderr)
            self.assertIn("错误[BundleError]", r.stderr)
            r = self._cli(["--help"])
            self.assertEqual(r.returncode, 0)
            self.assertIn("demo <outdir>", r.stdout)

    def test_determinism_and_output_hygiene(self):
        b1, b2 = load_sample(), load_sample()
        c1 = sp_verify.seal(b1)
        c2 = sp_verify.seal(b2)
        self.assertEqual(sp_pipeline.canonical_json(c1), sp_pipeline.canonical_json(c2))
        self.assertEqual(c1["verification"]["core_sha256"], c2["verification"]["core_sha256"])
        self.assertEqual(len(c1["verification"]["core_sha256"]), 64)
        self.assertEqual(sp_pipeline.build_core(b1)["summary"], c1["summary"])
        self.assertEqual(c1["as_of"], "2099-12-01")
        self.assertEqual(c1["change_log"][0]["as_of"], "2099-12-01")
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            outs = []
            for name in ("d1", "d2"):
                r = self._cli(["demo", str(td / name)])
                self.assertEqual(r.returncode, 0, r.stderr)
                outs.append((td / name / "result.json").read_bytes())
            self.assertEqual(outs[0], outs[1])
            text = outs[0].decode("utf-8")
            self.assertIn("2099-12-01", text)
            self.assertNotIn("2026", text)
            self.assertEqual(list(SKILL_DIR.rglob("__pycache__")), [])
            for name in ("result.json", "ledger.json", "verify.json", "brief.md",
                         "comparison.json", "comparison.md"):
                data = (td / "d1" / name).read_bytes()
                self.assertFalse(data.startswith(b"\xef\xbb\xbf"), name)
                data.decode("utf-8")
            self.assertEqual((td / "d1" / "brief.md").read_bytes(),
                             (td / "d2" / "brief.md").read_bytes())



class TestEnhancedNumberDate(unittest.TestCase):
    def test_number_label_prefixes_and_us_publication(self):
        cases = [
            ("US Pat. No. 11,111,111 B2", "US-11111111-B2", "US:11111111", "grant", "B2"),
            ("U.S. Pat. No. 11,111,112 B2", "US-11111112-B2", "US:11111112", "grant", "B2"),
            ("US 20990000001", "US-20990000001", "US:20990000001", "publication", None),
            ("Publication No.: US 2099/0000001 A1", "US-20990000001-A1", "US:20990000001", "publication", "A1"),
            ("Patent No.: US 10,123,456 B2", "US-10123456-B2", "US:10123456", "grant", "B2"),
            ("Application No. US 17/456,789", "US-17456789", "US:17456789", "application", None),
            ("专利号：US 2099/0000001 A1", "US-20990000001-A1", "US:20990000001", "publication", "A1"),
        ]
        for raw, canon, base_key, ntype, kind in cases:
            n = sp_numbers.normalize_number(raw)
            self.assertEqual(n["canonical"], canon, raw)
            self.assertEqual(n["base_key"], base_key, raw)
            self.assertEqual(n["number_type"], ntype, raw)
            self.assertEqual(n["kind_code"], kind, raw)
            self.assertEqual(n["diagnostics"], [], raw)
            self.assertFalse(n["needs_review"], raw)
        n = sp_numbers.normalize_number("Appl. No.: 17/456,789")
        self.assertIsNone(n["jurisdiction"])
        self.assertEqual(n["digits"], "17456789")
        codes = [d["code"] for d in n["diagnostics"]]
        self.assertIn("SP-NUM-NO-COUNTRY", codes)
        self.assertNotIn("SP-NUM-JUNK", codes)
        self.assertIsNone(n["canonical"])

    def test_parse_date_formats_and_status_keywords(self):
        good = [
            ("2099-03-05", "2099-03-05", False),
            ("2099/3/5", "2099-03-05", False),
            ("2099.03.05", "2099-03-05", False),
            ("20990305", "2099-03-05", False),
            ("2099年3月5日", "2099-03-05", False),
            ("2099年3月", "2099-03-01", True),
            ("2099年", "2099-01-01", True),
            ("Mar 5, 2099", "2099-03-05", False),
            ("5 March 2099", "2099-03-05", False),
            ("March 2099", "2099-03-01", True),
        ]
        for raw, iso, partial in good:
            self.assertEqual(sp_legal.parse_date(raw), (iso, partial), raw)
        for bad in ("2099-13-40", "not a date", "", None, True):
            self.assertEqual(sp_legal.parse_date(bad), (None, False), repr(bad))
        cases = [
            ("Patent not valid in the United States", "invalidated"),
            ("Registration no longer valid after revocation", "invalidated"),
            ("Mark abandoned", "abandoned"),
            ("Application deemed withdrawn", "withdrawn"),
            ("Claim rejected by examiner", "rejected"),
            ("Patent expired on 2099-01-01", "expired"),
            ("Registration no longer in force", "lapsed"),
            ("Fee not renewed", "lapsed"),
            ("专利已终止", "lapsed"),
            ("宣告无效", "invalidated"),
            ("未缴年费", "lapsed"),
            ("期限届满", "expired"),
            ("审查中", "pending"),
            ("not granted", "pending"),
            ("维持有效", "active"),
            ("授权公告", "granted"),
            ("status unclear", "unknown"),
        ]
        for raw, expected in cases:
            self.assertEqual(sp_legal.canonicalize_status(raw)[0], expected, raw)


class TestEnhancedLegalTracking(unittest.TestCase):
    def test_legal_tracking_red_and_yellow_observations(self):
        records = [
            patent("P1", {"type": "publication", "value": "US 2099/000031 A1"},
                   fields={"title": "Tracked pending then granted"},
                   legal_status_observations=[
                       legal_obs("s_green", "Status: Pending", "aggregator", "2098-06-01", False),
                       legal_obs("s_green", "Status: Granted", "aggregator", "2099-01-10", False)]),
            patent("Y1", {"type": "publication", "value": "US 2099/000032 A1"}, source_id="s_yel",
                   fields={"title": "Yellow long observation"},
                   legal_status_observations=[
                       legal_obs("s_yel", "Status: Active " + "z" * 240, "aggregator", "2099-01-10", False)]),
            patent("R1", {"type": "publication", "value": "US 2099/000033 A1"}, source_id="s_red",
                   fields={"title": "redsecretpayload observation record"},
                   legal_status_observations=[{
                       "raw_text": "Status: Active redobssecret", "source_type": "aggregator",
                       "as_of": "2099-01-10", "is_official_register": False}]),
        ]
        sources = [source("s_green", "green"), source("s_yel", "yellow"), source("s_red", "red")]
        queries = [{"query_id": "q-" + r["record_id"], "type": "number",
                    "number": r["numbers"][0]["value"]} for r in records]
        bb, core = run_bundle(records, queries, sources, case_id="legal-track",
                              as_of="2099-02-01", stale_days=400)
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        self.assertEqual((core["verification"]["checks_passed"],
                          core["verification"]["checks_total"]), (10, 10))
        legal = core["legal_status"]
        p1 = legal["P1"]
        tr = p1["tracking"]
        self.assertEqual([e["canonical_status"] for e in tr["timeline"]], ["pending", "granted"])
        self.assertEqual([e["changed_from_previous"] for e in tr["timeline"]], [False, True])
        self.assertEqual(tr["status_changes"], [{"from": "pending", "to": "granted", "as_of": "2099-01-10"}])
        self.assertEqual((tr["change_count"], tr["latest_observed_status"], tr["change_detected"]),
                         (1, "granted", True))
        self.assertEqual((tr["observations_total"], tr["observations_shown"],
                          tr["observations_restricted"]), (2, 2, 0))
        self.assertTrue(p1["conflict"])
        self.assertTrue(p1["needs_human_review"])
        self.assertEqual(p1["assessment"], "conflict_unresolved")
        y1_obs = legal["Y1"]["observations"][0]
        self.assertEqual(len(y1_obs["raw_text"]), 160)
        self.assertTrue(y1_obs["truncated"])
        self.assertEqual(y1_obs["canonical_status"], "active")
        r1 = legal["R1"]
        self.assertEqual(r1["observations"], [])
        self.assertEqual(r1["restricted_observations"], 1)
        self.assertEqual(r1["assessment"], "unknown_restricted_observation_only")
        self.assertEqual(r1["tracking"]["observations_total"], 1)
        self.assertEqual(r1["tracking"]["timeline"], [])
        self.assertEqual(r1["tracking"]["latest_observed_status"], "unknown")
        self.assertFalse(r1["tracking"]["change_detected"])
        blob = json.dumps(core, ensure_ascii=False)
        self.assertNotIn("redsecretpayload", blob)
        self.assertNotIn("redobssecret", blob)
        q_r1 = qmap(core)["q-R1"]
        self.assertEqual(q_r1["status"], "restricted_only")
        self.assertEqual(q_r1["hits"], [])
        self.assertEqual([x["record_id"] for x in q_r1["restricted_items"]], ["R1"])
        codes = [(i["scope"], i["code"]) for i in core["review_queue"]]
        self.assertIn(("q-R1", "R-RESTRICTED-ONLY"), codes)
        self.assertIn(("P1", "R-LEGAL-CHANGE"), codes)
        self.assertIn(("P1", "R-LEGAL-UNVERIFIED"), codes)
        self.assertIn(("P1", "R-LEGAL-CONFLICT"), codes)
        self.assertIn(("R1", "R-LEGAL-RESTRICTED"), codes)
        self.assertNotIn(("P1", "R-LEGAL-STALE"), codes)
        self.assertNotIn(("Y1", "R-LEGAL-STALE"), codes)
        tampered = copy.deepcopy(core)
        tampered["legal_status"]["R1"]["observations"] = [{
            "canonical_status": "active", "raw_text": "leaked", "source_id": "s_red",
            "as_of": "2099-01-10", "stale": False, "is_official_register": False,
            "source_type": "aggregator"}]
        rep = sp_verify.verify_core(tampered, bb)
        self.assertFalse(check_ok(rep, "C5-LICENSE-GATING"))
        self.assertIn("C5-LICENSE-GATING", failure_ids(rep))
        tampered2 = copy.deepcopy(core)
        tampered2["legal_status"]["P1"]["tracking"]["status_changes"] = []
        tampered2["legal_status"]["P1"]["tracking"]["change_count"] = 0
        tampered2["legal_status"]["P1"]["tracking"]["change_detected"] = False
        rep2 = sp_verify.verify_core(tampered2, bb)
        self.assertFalse(check_ok(rep2, "C4-LEGAL-STATUS-HONESTY"))
        self.assertIn("C4-LEGAL-STATUS-HONESTY", failure_ids(rep2))


def alias_enriched_bundle():
    return {
        "case_id": "alias-case-001",
        "synthetic": True,
        "as_of": "2099-12-01",
        "stale_days": 365,
        "min_score": 1.5,
        "bundle_version": 1,
        "sources": {
            "s1": {"name": "Alias Green", "version": "v2",
                   "accessed": "2099-11-30", "license": "green"},
            "s2": {"title": "Alias Yellow", "accessed": "2099-11-30", "access_level": "yellow"},
        },
        "records": [
            {"record_id": "A1", "source_id": "s1", "source_locator": "alias/a1#p1",
             "publication_number": "U.S. Pat. No. 11,222,333 B2",
             "family_id_observed": "FAM-OBS-X",
             "fields": {"title": "Alphaterm battery cell", "abstract": "Alphaterm abstract",
                        "keywords": "Alphaterm", "ipc_cpc": "H01M 10/0562",
                        "applicants": "Acme Corp"},
             "legal_status_observations": [{"raw_text": "Status: Active", "as_of": "2099-10-01",
                                             "source_type": "official_register",
                                             "is_official_register": True}]},
            {"record_id": "A2", "source_id": "s1", "source_locator": "alias/a2#p1",
             "application_number": "US 16/000,001",
             "priority_number": "US 62/000,001",
             "family_links": [{"type": "priority", "to": "A1", "basis": "explicit observed link",
                                "locator": "alias/a2#p1"}],
             "fields": {"title": "Alphaterm continuation cell",
                        "abstract": "Alphaterm second abstract", "keywords": "Alphaterm"}},
            {"record_id": "L1", "source_id": "s2", "source_locator": "alias/l1#p1",
             "fields": {"title": "Alphaterm study", "abstract": "Alphaterm literature abstract",
                        "keywords": "Alphaterm", "authors": "Doe, J.", "year": 2099}},
        ],
        "queries": [
            {"query_id": "n1", "type": "专利号", "patent_number": "U.S. Pat. No. 11,222,333 B2"},
            {"query_id": "t1", "type": "关键词", "keywords": "Alphaterm",
             "ipc_cpc": "H01M 10/0562", "applicants": "Acme Corp", "seed_numbers": ""},
        ],
        "output_contract": {
            "input_id": None, "answer": None, "candidate_patents": None,
            "legal_status_checks": None, "missing_items": None, "source_locators": None,
            "sources_used": None, "human_review": None, "reproduce_steps": None,
            "family_analysis": None, "custom_unknown_field": None,
        },
    }


class TestEnhancedPipelineCoercion(unittest.TestCase):
    def test_bundle_coercion_aliases_and_contract_mapping(self):
        raw = alias_enriched_bundle()
        val = sp_pipeline.validate_bundle(copy.deepcopy(raw))
        recs = {r["record_id"]: r for r in val["records"]}
        self.assertEqual([recs[k]["kind"] for k in ("A1", "A2", "L1")],
                         ["patent", "patent", "literature"])
        self.assertEqual(recs["A1"]["numbers"][0]["canonical"], "US-11222333-B2")
        self.assertEqual(recs["A1"]["fields"]["keywords"], ["Alphaterm"])
        self.assertEqual(recs["A1"]["fields"]["ipc_cpc"], ["H01M 10/0562"])
        self.assertEqual(recs["A1"]["fields"]["applicants"], ["Acme Corp"])
        self.assertEqual(recs["A1"]["legal_status_observations"][0]["source_id"], "s1")
        self.assertEqual(recs["L1"]["fields"]["keywords"], ["Alphaterm"])
        self.assertEqual(recs["L1"]["fields"]["authors"], ["Doe, J."])
        self.assertEqual(val["sources"]["s1"]["license_level"], "green")
        self.assertEqual(val["sources"]["s2"]["license_level"], "yellow")
        self.assertEqual(val["sources"]["s2"]["name"], "Alias Yellow")
        self.assertEqual(val["sources"]["s2"]["query_date"], "2099-11-30")
        core = sp_verify.seal(copy.deepcopy(raw))
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        self.assertEqual((core["verification"]["checks_passed"],
                          core["verification"]["checks_total"]), (10, 10))
        self.assertEqual([s["source_id"] for s in core["sources"]], ["s1", "s2"])
        self.assertEqual([s["license_level"] for s in core["sources"]], ["green", "yellow"])
        qs = qmap(core)
        self.assertEqual(qs["n1"]["type"], "number")
        self.assertEqual(qs["n1"]["normalized"]["canonical"], "US-11222333-B2")
        self.assertIn("A1", hmap(qs["n1"]))
        self.assertEqual(qs["t1"]["type"], "topic")
        t_hits = hmap(qs["t1"])
        self.assertEqual(set(t_hits), {"A1", "A2", "L1"})
        self.assertEqual(t_hits["A1"]["ipc_cpc"], ["H01M 10/0562"])
        self.assertEqual(t_hits["A1"]["applicants"], ["Acme Corp"])
        self.assertEqual(t_hits["L1"]["license"]["level"], "yellow")
        a1_legal = core["legal_status"]["A1"]
        self.assertTrue(a1_legal["official_register_checked"])
        self.assertEqual(a1_legal["current_official_status"], "active")
        self.assertEqual(a1_legal["assessment"], "official_register_observed")
        self.assertEqual(a1_legal["tracking"]["latest_observed_status"], "active")
        fam_members = [sorted(it["members"]) for it in core["families"]["items"]]
        self.assertIn(["A1", "A2"], fam_members)
        for alias, canon in (("input_id", "case_id"), ("answer", "case_brief"),
                             ("candidate_patents", "candidates"),
                             ("legal_status_checks", "legal_status"),
                             ("missing_items", "limitations"),
                             ("source_locators", "evidence"),
                             ("sources_used", "sources"),
                             ("human_review", "review_queue"),
                             ("reproduce_steps", "reproduce"),
                             ("family_analysis", "families")):
            self.assertEqual(core[alias], core[canon], alias)
            self.assertEqual(core["contract_mapping"]["mapped"][alias], canon, alias)
        self.assertIsNone(core["custom_unknown_field"])
        self.assertIn("custom_unknown_field", core["contract_mapping"]["unmapped"])


class TestEnhancedBriefArtifacts(unittest.TestCase):
    def test_case_brief_review_queue_field_map_and_reproduce(self):
        raw = alias_enriched_bundle()
        core = sp_verify.seal(copy.deepcopy(raw))
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        fq = core["case_brief"]["five_questions"]
        self.assertEqual(set(fq), {"what_is_protected", "family_relations",
                                   "current_legal_status", "same_topic_landscape",
                                   "access_and_display_rights"})
        protected_ids = [i["record_id"] for i in fq["what_is_protected"]["items"]]
        self.assertEqual(set(protected_ids), {"A1", "A2", "L1"})
        self.assertTrue(any(sorted(i["members"]) == ["A1", "A2"]
                            for i in fq["family_relations"]["items"]))
        legal_q = fq["current_legal_status"]
        self.assertEqual(legal_q["official_verified_count"], 1)
        a1_brief = [i for i in legal_q["items"] if i["record_id"] == "A1"][0]
        for key in ("latest_observed_status", "status_changes", "change_detected",
                    "assessment", "headline", "restricted_observations"):
            self.assertIn(key, a1_brief)
        self.assertEqual(a1_brief["latest_observed_status"], "active")
        topic_q = fq["same_topic_landscape"]["items"]
        self.assertEqual([i["query_id"] for i in topic_q], ["t1"])
        self.assertTrue(topic_q[0]["top_hits"])
        self.assertLessEqual(len(topic_q[0]["top_hits"]), 5)
        rights = fq["access_and_display_rights"]
        self.assertEqual({s["source_id"] for s in rights["sources"]}, {"s1", "s2"})
        self.assertIsInstance(rights["restricted_items"], list)
        self.assertIn("待人工复核", core["case_brief"]["one_line"])
        self.assertIn("官方法律状态已核验 1 条", core["case_brief"]["one_line"])
        rq = core["review_queue"]
        self.assertGreater(len(rq), 0)
        self.assertEqual(core["summary"]["review_items_total"], len(rq))
        self.assertEqual(core["case_brief"]["review_queue_size"], len(rq))
        for item in rq:
            self.assertEqual(set(item), {"scope", "code", "message", "locator",
                                         "suggested_action", "priority"})
            self.assertIn(item["priority"], ("high", "normal"))
        priorities = [i["priority"] for i in rq]
        self.assertEqual(priorities, sorted(priorities, key=lambda p: 0 if p == "high" else 1))
        self.assertIn(("A2", "R-LEGAL-UNVERIFIED"), [(i["scope"], i["code"]) for i in rq])
        fm = core["field_mapping"]
        self.assertEqual(fm["version"], "FIELD-MAP-1")
        self.assertGreaterEqual(len(fm["rows"]), 10)
        for row in fm["rows"]:
            self.assertEqual(set(row), {"input_field", "bundle_field", "result_field", "rule"})
        rules = [r["rule"] for r in fm["rows"]]
        for expected in ("CONTRACT", "FIELD-COERCE", "LEGAL", "FAM", "LIC"):
            self.assertIn(expected, rules)
        rep = core["reproduce"]
        self.assertEqual(rep["pipeline"], sp_pipeline.VERSION)
        self.assertEqual(rep["bundle_sha256"],
                         sp_pipeline.sha256_hex(sp_pipeline.canonical_json(raw)))
        self.assertEqual(len(rep["bundle_sha256"]), 64)
        self.assertEqual(len(rep["commands"]), 2)
        self.assertIn("patents.py run", rep["commands"][0])
        core2 = sp_verify.seal(copy.deepcopy(raw))
        self.assertEqual(sp_pipeline.canonical_json(core), sp_pipeline.canonical_json(core2))
        report = sp_verify.verify_result(copy.deepcopy(core), copy.deepcopy(raw))
        self.assertTrue(report["verified"], report["failures"])
        self.assertEqual((report["checks_passed"], report["checks_total"]), (11, 11))
        self.assertIn("FIELD-MAP-1", json.dumps(core, ensure_ascii=False))


class TestEnhancedFlatLegalAndAssets(unittest.TestCase):
    def test_flat_legal_alias_observation(self):
        records = [{
            "record_id": "S1", "source_id": "s_green", "source_locator": "flat/s1#p1",
            "publication_number": "US 2099/000051 A1",
            "fields": {"title": "Flat legal alias record", "abstract": "flat alias abstract"},
            "legal_status": "Status: Active", "status_date": "2099-10-01",
            "status_source_type": "aggregator", "is_official_register": False,
        }]
        queries = [{"query_id": "q1", "type": "number", "number": "US 2099/000051 A1"}]
        _, core = run_bundle(records, queries, case_id="flat-legal", as_of="2099-12-01",
                             stale_days=180)
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        obs = core["legal_status"]["S1"]["observations"]
        self.assertEqual(len(obs), 1)
        self.assertEqual(obs[0]["raw_text"], "Status: Active")
        self.assertEqual(obs[0]["canonical_status"], "active")
        self.assertEqual(obs[0]["source_id"], "s_green")
        self.assertEqual(obs[0]["as_of"], "2099-10-01")
        self.assertEqual(obs[0]["source_type"], "aggregator")
        self.assertFalse(obs[0]["is_official_register"])
        self.assertEqual(core["legal_status"]["S1"]["assessment"], "observed_only_unverified")
        self.assertEqual(core["legal_status"]["S1"]["current_official_status"], "unknown")
        codes = [u["code"] for u in core["uncertainties"]]
        self.assertIn("SP-RECORD-LEGAL-ALIAS", codes)
        self.assertEqual(core["legal_status"]["S1"]["tracking"]["latest_observed_status"], "active")

    def test_checklists_and_query_templates_documented(self):
        ck_path = SKILL_DIR / "references" / "checklists.md"
        qt_path = SKILL_DIR / "assets" / "query_templates.json"
        self.assertTrue(ck_path.is_file())
        self.assertTrue(qt_path.is_file())
        ck = ck_path.read_text(encoding="utf-8")
        self.assertIn("不代表官方评分", ck)
        self.assertGreaterEqual(ck.count("\n## "), 8)
        self.assertIn("review_queue", ck)
        self.assertIn("R-LEGAL-CONFLICT", ck)
        qt = json.loads(qt_path.read_text(encoding="utf-8"))
        self.assertEqual(qt["version"], "QT-1")
        self.assertIn("不代表官方评分", qt["note"])
        self.assertGreaterEqual(len(qt["templates"]), 6)
        self.assertGreaterEqual(len(qt["review_codes"]), 10)
        self.assertEqual(len(qt["verification_checks"]), 11)
        for tpl in qt["templates"]:
            for key in ("id", "type", "query"):
                self.assertIn(key, tpl)
            self.assertIn(tpl["type"], ("number", "topic", "family"))
        check_ids = list(qt["verification_checks"])
        self.assertIn("C1-CONTRACT-PRESERVED", check_ids)
        self.assertTrue(any("RESULT-DIGEST" in c for c in check_ids))
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        for token in ("references/checklists.md", "assets/query_templates.json",
                      "case_brief", "review_queue", "field_mapping", "reproduce"):
            self.assertIn(token, skill_md)


class TestEnhancedCliAuto(unittest.TestCase):
    def _cli(self, args):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return subprocess.run([sys.executable, "-B", CLI] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    def test_auto_alias_inputs_and_inspect_previews(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            case = {
                "input_id": "auto-alias-001",
                "accessed": "2099-12-01",
                "output_contract": {"answer": None, "summary": None},
                "sources": {"s1": {"name": "Auto Source", "accessed": "2099-11-30",
                                   "license": "green"}},
                "records": [
                    {"record_id": "R1", "source_id": "s1", "source_locator": "auto/r1#p1",
                     "publication_number": "US 2099/000041 A1",
                     "title": "Alphaterm auto patent", "keywords": "Alphaterm",
                     "abstract": "Alphaterm auto abstract", "applicants": "Acme"},
                    {"record_id": "R2", "source_id": "s1", "source_locator": "auto/r2#p1",
                     "grant_number": "US 2099/000041 B2", "title": "Alphaterm auto second",
                     "keywords": ["Alphaterm"]},
                ],
                "queries": [
                    "US 2099/000041 A1",
                    {"query_id": "T1", "type": "关键词", "keywords": "Alphaterm"},
                ],
            }
            case_path = td / "case.json"
            case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            r = self._cli(["inspect", str(case_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            insp = json.loads(r.stdout)
            self.assertEqual(insp["contract_alias_preview"].get("input_id"), "case_id")
            self.assertEqual(len(insp["records_preview"]), 2)
            self.assertTrue(insp["records_preview"][0]["has_locator"])
            self.assertEqual(insp["records_preview"][0]["numbers_count"], 1)
            r = self._cli(["inspect", str(SAMPLE_PATH)])
            self.assertEqual(r.returncode, 0, r.stderr)
            sp_insp = json.loads(r.stdout)
            self.assertIsInstance(sp_insp["contract_alias_preview"], dict)
            self.assertEqual(len(sp_insp["records_preview"]), 9)
            for item in sp_insp["records_preview"]:
                for key in ("record_id", "kind", "source_id", "has_locator",
                            "numbers_count", "ocr_flag", "legal_obs_count"):
                    self.assertIn(key, item)
            bundle_path = td / "auto_bundle.json"
            r = self._cli(["auto", str(case_path), str(bundle_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            self.assertTrue(out["ok"])
            self.assertGreater(out["todo_count"], 0)
            ab = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertEqual(ab["case_id"], "auto-alias-001")
            self.assertEqual(ab["as_of"], "2099-12-01")
            self.assertEqual((len(ab["records"]), len(ab["queries"]), len(ab["sources"])),
                             (2, 2, 1))
            self.assertEqual(ab["sources"][0]["source_id"], "s1")
            self.assertEqual(ab["sources"][0]["license_level"], "green")
            self.assertEqual(ab["sources"][0]["query_date"], "2099-11-30")
            self.assertEqual(ab["queries"][0]["type"], "number")
            self.assertEqual(ab["queries"][1]["type"], "topic")
            self.assertEqual(len(ab["output_contract"]), 2)
            r1 = [x for x in ab["records"] if x["record_id"] == "R1"][0]
            self.assertEqual(r1["numbers"][0]["type"], "publication")
            val = sp_pipeline.validate_bundle(ab)
            r1_val = [x for x in val["records"] if x["record_id"] == "R1"][0]
            self.assertIn("US-2099000041-A1",
                          [x.get("canonical") for x in r1_val["numbers"]])
            run_dir = td / "auto-run"
            r = self._cli(["run", str(bundle_path), str(run_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads((run_dir / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["verification"]["verified"])
            self.assertEqual(res["case_id"], "auto-alias-001")
            self.assertEqual(len(res["query_results"]), 2)
            self.assertIn("case_brief", res)
            self.assertIn("review_queue", res)


class TestEnhancedCliFallback(unittest.TestCase):
    def test_run_fallback_on_internal_error(self):
        import contextlib
        import io
        import patents
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            bundle_path = td / "bundle.json"
            bundle_path.write_text(json.dumps(load_sample(), ensure_ascii=False),
                                   encoding="utf-8")
            original = patents.sp_verify.seal

            def boom(_bundle):
                raise RuntimeError("simulated pipeline failure")

            patents.sp_verify.seal = boom
            try:
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = patents.cmd_run(str(bundle_path), str(td / "out"))
            finally:
                patents.sp_verify.seal = original
            self.assertEqual(rc, 1)
            out = json.loads(buf.getvalue())
            self.assertFalse(out["ok"])
            self.assertEqual(out["status"], "partial")
            self.assertEqual((out["checks_passed"], out["checks_total"]), (0, 0))
            res = json.loads((td / "out" / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "partial")
            self.assertFalse(res["verification"]["verified"])
            self.assertEqual(failure_ids(res["verification"]), ["RUN-FAILED"])
            self.assertEqual(res["query_results"], [])
            self.assertEqual(res["summary"]["hits_total"], 0)
            self.assertEqual(res["summary"]["review_items_total"], 0)
            self.assertEqual(res["change_log"][0]["event"], "run_failed")
            self.assertIn("SP-RUNTIME-ERROR", [u["code"] for u in res["uncertainties"]])
            contract = load_sample()["output_contract"]
            for key in contract:
                self.assertIn(key, res)
            self.assertIsNone(res["custom_note_field"])
            self.assertIsNone(res["results"])
            self.assertEqual(res["status"], "partial")
            verify_obj = json.loads((td / "out" / "verify.json").read_text(encoding="utf-8"))
            self.assertFalse(verify_obj["ok"])
            self.assertEqual(verify_obj["checks_total"], 0)
            ledger_obj = json.loads((td / "out" / "ledger.json").read_text(encoding="utf-8"))
            self.assertEqual(ledger_obj["status"], "partial")
            self.assertEqual(ledger_obj["error_type"], "RuntimeError")

class TestEnhancedFlatFieldsAndBrief(unittest.TestCase):
    def _cli(self, args):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return subprocess.run([sys.executable, "-B", CLI] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    def test_flat_record_fields_string_locators_and_red_flat_alias(self):
        records = [
            {"record_id": "F1", "source_id": "s_green", "locators": "flat/f1#p1",
             "publication_number": "US 2099/000101 A1", "numbers": [],
             "title": "Flat top title Alphaterm", "abstract": "Flat top abstract Alphaterm",
             "claims_text": "1. A flat claim", "keywords": "Alphaterm",
             "authors": "Doe, J.", "year": 2099,
             "legal_status": "Status: Active", "status_date": "2099-10-01",
             "status_source_type": "aggregator", "is_official_register": False},
            {"record_id": "R9", "source_id": "s_red", "source_locator": "red/r9#p1",
             "publication_number": "US 2099/000102 A1", "title": "Red secret title",
             "legal_status": "Status: Active", "status_date": "2099-10-01"},
        ]
        sources = [source("s_green", "green"), source("s_red", "red")]
        queries = [
            {"query_id": "n1", "type": "number", "number": "US 2099/000101 A1"},
            {"query_id": "t1", "type": "topic", "keywords": "Alphaterm"},
        ]
        bb, core = run_bundle(records, queries, sources, case_id="flat-case")
        val = sp_pipeline.validate_bundle(copy.deepcopy(bb))
        f1 = [r for r in val["records"] if r["record_id"] == "F1"][0]
        self.assertEqual(f1["fields"]["title"], "Flat top title Alphaterm")
        self.assertEqual(f1["fields"]["abstract"], "Flat top abstract Alphaterm")
        self.assertEqual(f1["fields"]["claims_text"], "1. A flat claim")
        self.assertEqual(f1["fields"]["keywords"], ["Alphaterm"])
        self.assertEqual(f1["fields"]["authors"], ["Doe, J."])
        self.assertEqual(f1["fields"]["year"], 2099)
        self.assertEqual([n["canonical"] for n in f1["numbers"]], ["US-2099000101-A1"])
        self.assertEqual(f1["locators"], ["flat/f1#p1"])
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        self.assertEqual((core["verification"]["checks_passed"],
                          core["verification"]["checks_total"]), (10, 10))
        n_hit = hmap(qmap(core)["n1"])["F1"]
        self.assertEqual(n_hit["title"], "Flat top title Alphaterm")
        self.assertEqual(n_hit["claims_excerpt"], "1. A flat claim")
        rep = sp_verify.verify_result(copy.deepcopy(core), copy.deepcopy(bb))
        self.assertTrue(rep["verified"], rep["failures"])
        self.assertEqual((rep["checks_passed"], rep["checks_total"]), (11, 11))
        r9 = core["legal_status"]["R9"]
        self.assertEqual(r9["observations"], [])
        self.assertEqual(r9["restricted_observations"], 1)
        blob = json.dumps(core, ensure_ascii=False)
        self.assertNotIn("Red secret title", blob)

    def test_auto_preserves_synthetic_and_brief_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            case = {
                "input_id": "brief-case-001", "synthetic": True, "accessed": "2099-12-01",
                "output_contract": {"case_id": None, "results": None, "custom_note_field": None},
                "sources": {"s1": {"name": "Brief Source", "accessed": "2099-11-30",
                                   "license": "green"}},
                "records": [
                    {"record_id": "B1", "source_id": "s1", "source_locator": "brief/b1#p1",
                     "publication_number": "US 2099/000201 A1",
                     "title": "Betaterm flat record", "abstract": "Betaterm abstract",
                     "keywords": "Betaterm",
                     "legal_status": "Status: Pending", "status_date": "2099-10-01",
                     "status_source_type": "aggregator"},
                ],
                "queries": [{"query_id": "N1", "type": "number", "text": "US 2099/000201 A1"},
                            {"query_id": "T1", "type": "关键词", "keywords": "Betaterm"}],
            }
            case_path = td / "case.json"
            case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            bundle_path = td / "bundle.json"
            r = self._cli(["auto", str(case_path), str(bundle_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            ab = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertTrue(ab["synthetic"])
            out_dir = td / "out"
            r = self._cli(["run", str(bundle_path), str(out_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            run_out = json.loads(r.stdout)
            brief_path = out_dir / "brief.md"
            self.assertTrue(brief_path.is_file())
            self.assertEqual(run_out["brief"], str(brief_path))
            raw = brief_path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            text = raw.decode("utf-8")
            self.assertIn("检索结果摘要", text)
            self.assertIn("brief-case-001", text)
            self.assertIn("一句话结论", text)
            self.assertIn("N1", text)
            self.assertIn("R-LEGAL-UNVERIFIED", text)
            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["synthetic_input"])
            self.assertIsNone(res["custom_note_field"])
            self.assertEqual(res["results"], res["query_results"])
            self.assertEqual(text, sp_pipeline.build_brief_text(res))
            r = self._cli(["brief", str(out_dir / "result.json")])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.replace("\r\n", "\n"), text)
            copy_path = td / "brief2.md"
            r = self._cli(["brief", str(out_dir / "result.json"), str(copy_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(copy_path.read_text(encoding="utf-8"), text)
            self.assertIn("brief <result.json>", self._cli(["--help"]).stdout)


class TestPdfExtractor(unittest.TestCase):
    def test_pdf_text_layer_locators_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            p1 = td / "doc.pdf"
            p1.write_bytes(_build_pdf(_simple_pdf_objects()))
            self.assertTrue(sp_pdf.looks_like_pdf(str(p1)))
            res = sp_pdf.extract_pdf(str(p1))
            self.assertTrue(res["ok"])
            self.assertEqual(res["pages_total"], 2)
            self.assertEqual(res["pages_extracted"], 2)
            self.assertTrue(res["text_layer"])
            self.assertFalse(res["ocr_required"])
            self.assertEqual([pg["lines"] for pg in res["pages"]], [
                ["Hello Patent World", "Claim 1: A device", "Line three (quoted)"],
                ["Second page claim text"]])
            self.assertEqual(res["pages"][0]["first_line"], "Hello Patent World")
            self.assertEqual(sp_pdf.locate("doc.pdf", 2, 14), "doc.pdf#p2-L14")
            text = sp_pdf.format_text(res["pages"])
            self.assertTrue(text.startswith("[p1 L1] Hello Patent World\n[p1 L2] Claim 1: A device"))
            self.assertIn("[p2 L1] Second page claim text", text)
            self.assertEqual(sp_pdf.extract_text(str(p1), page_limit=1),
                             "[p1 L1] Hello Patent World\n[p1 L2] Claim 1: A device\n[p1 L3] Line three (quoted)")
            lim = sp_pdf.extract_pdf(str(p1), page_limit=1)
            self.assertEqual((lim["pages_extracted"], lim["pages_total"], lim["page_limit_applied"]), (1, 2, True))
            sel = sp_pdf.extract_pdf(str(p1), page_number=2)
            self.assertEqual((sel["pages_total"], sel["pages_extracted"], sel["page_selected"]), (2, 1, 2))
            self.assertEqual(sp_pdf.format_text(sel["pages"]), "[p2 L1] Second page claim text")
            xstm = td / "xrefstm.pdf"
            xstm.write_bytes(_build_pdf(_simple_pdf_objects(), xref_stream=True))
            rx = sp_pdf.extract_pdf(str(xstm))
            self.assertTrue(rx["ok"] and rx["text_layer"])
            self.assertEqual(rx["pages"][0]["first_line"], "Hello Patent World")
            broken = td / "broken.pdf"
            broken.write_bytes(_build_pdf(_simple_pdf_objects(), bad_startxref=True))
            rb = sp_pdf.extract_pdf(str(broken))
            self.assertTrue(rb["ok"] and rb["text_layer"])
            self.assertEqual(rb["pages"][0]["first_line"], "Hello Patent World")
            plain = td / "plain.pdf"
            plain.write_bytes(_build_pdf(_simple_pdf_objects(), compress=False))
            rp = sp_pdf.extract_pdf(str(plain))
            self.assertEqual(rp["total_chars"], res["total_chars"])

    def test_pdf_fonts_cmap_differences_and_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap "
                    b"1 begincodespacerange <00> <FF> endcodespacerange "
                    b"2 beginbfchar <01> <0048> <02> <0069> endbfchar "
                    b"1 beginbfrange <41> <5A> <0061> endbfrange "
                    b"1 beginbfrange <61> <63> [<0058> <0059> <005A>] endbfrange "
                    b"endcmap CMapName currentdict /CMap defineresource pop end end")
            objs = _simple_pdf_objects()
            objs[4] = (5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Custom /ToUnicode 8 0 R >>")
            objs.append((8, (b"<< >>", cmap)))
            objs[5] = (6, (b"<< >>", b"BT /F1 12 Tf 72 720 Td (ABCabc) Tj ET"))
            cp = td / "cmap.pdf"
            cp.write_bytes(_build_pdf(objs))
            rc = sp_pdf.extract_pdf(str(cp))
            self.assertTrue(rc["ok"])
            self.assertEqual(rc["pages"][0]["lines"], ["abcXYZ"])
            objs = _simple_pdf_objects()
            objs[4] = (5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Sym /Encoding << /Type /Encoding "
                          b"/BaseEncoding /WinAnsiEncoding /Differences [65 /alpha /uni0042 /quoteright 97 /bullet] >> >>")
            objs[5] = (6, (b"<< >>", b"BT /F1 12 Tf 72 720 Td (ABCa) Tj ET"))
            dp = td / "diff.pdf"
            dp.write_bytes(_build_pdf(objs))
            rd = sp_pdf.extract_pdf(str(dp))
            self.assertTrue(rd["ok"])
            self.assertEqual(rd["pages"][0]["lines"], ["AB\u2019\u2022"])
            objs = [o for o in _simple_pdf_objects() if o[0] not in (4, 7)]
            objs.append((4, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                            b"/Resources << /Font << /F1 5 0 R >> /XObject << /Fm0 9 0 R >> >> /Contents 10 0 R >>"))
            objs.append((9, (b"<< /Type /XObject /Subtype /Form /BBox [0 0 200 50] "
                             b"/Resources << /Font << /F1 5 0 R >> >> >>",
                             b"BT /F1 10 Tf 5 5 Td (Form text line) Tj ET")))
            objs.append((10, (b"<< >>", b"BT /F1 12 Tf 72 720 Td (Second page before) Tj ET "
                                        b"q /Fm0 Do Q BT /F1 12 Tf 72 680 Td (After form) Tj ET")))
            fp = td / "form.pdf"
            fp.write_bytes(_build_pdf(objs))
            rf = sp_pdf.extract_pdf(str(fp))
            self.assertTrue(rf["ok"])
            self.assertEqual(rf["pages"][1]["lines"], ["Second page before", "Form text line", "After form"])

    def test_pdf_scanned_encrypted_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            sp_ = td / "scan.pdf"
            sp_.write_bytes(_build_pdf(_scan_pdf_objects()))
            rs = sp_pdf.extract_pdf(str(sp_))
            self.assertTrue(rs["ok"])
            self.assertFalse(rs["text_layer"])
            self.assertTrue(rs["ocr_required"])
            self.assertTrue(rs["likely_scanned"])
            self.assertEqual(rs["image_xobjects"], 1)
            self.assertEqual(rs["pages"][0]["lines"], [])
            self.assertEqual(rs["total_chars"], 0)
            self.assertIn("ocr_required", sp_pipeline.dump_pretty(rs))
            self.assertEqual(sp_pdf.format_text(rs["pages"]), "")
            self.assertEqual(sp_pdf.extract_text(str(sp_)), "")
            enc_objs = _simple_pdf_objects() + [(20, b"<< /Filter /Standard /V 1 /R 2 >>")]
            enc = _build_pdf(enc_objs).replace(b"/Root 1 0 R", b"/Root 1 0 R /Encrypt 20 0 R")
            ep = td / "enc.pdf"
            ep.write_bytes(enc)
            re_ = sp_pdf.extract_pdf(str(ep))
            self.assertTrue(re_["ok"])
            self.assertTrue(re_["encrypted"])
            self.assertFalse(re_["text_layer"])
            self.assertIn("encrypted", re_["note"])
            self.assertTrue(re_["warnings"])
            bad = td / "not.pdf"
            bad.write_bytes(b"hello world")
            rb = sp_pdf.extract_pdf(str(bad))
            self.assertFalse(rb["ok"])
            self.assertEqual(rb["error"]["code"], "SP-PDF-HEADER")
            empty = td / "empty.pdf"
            empty.write_bytes(b"")
            self.assertEqual(sp_pdf.extract_pdf(str(empty))["error"]["code"], "SP-PDF-EMPTY")
            missing = sp_pdf.extract_pdf(str(td / "nope.pdf"))
            self.assertFalse(missing["ok"])
            self.assertEqual(missing["error"]["code"], "SP-PDF-READ")
            self.assertFalse(sp_pdf.looks_like_pdf(str(bad)))


class TestAccessErrorsAndLimits(unittest.TestCase):
    def test_access_error_classification_units(self):
        cls = sp_pipeline.classify_access_error
        self.assertEqual(cls("429 Too Many Requests")["category"], "rate_limited")
        self.assertEqual(cls("Too Many Requests")["code"], "U-RATE-LIMITED")
        self.assertEqual(cls("HTTP 403 Forbidden")["category"], "auth_required")
        self.assertEqual(cls("login required")["code"], "U-AUTH-REQUIRED")
        self.assertEqual(cls("401", context="query")["category"], "auth_required")
        self.assertEqual(cls("503 Service Unavailable")["category"], "source_unavailable")
        self.assertEqual(cls("connection timeout")["code"], "U-SOURCE-UNAVAILABLE")
        self.assertEqual(cls("接口限流，请稍后重试")["category"], "rate_limited")
        self.assertEqual(cls("需要登录后访问")["category"], "auth_required")
        self.assertEqual(cls("skipped")["category"], "not_executed")
        self.assertEqual(cls("未执行")["category"], "not_executed")
        self.assertEqual(cls(429)["category"], "rate_limited")
        self.assertEqual(cls(403)["category"], "auth_required")
        self.assertEqual(cls(500)["category"], "source_unavailable")
        self.assertEqual(cls("boom", context="query", assume_error=True)["code"],
                         "U-QUERY-NOT-EXECUTED")
        self.assertEqual(cls("boom", context="source", assume_error=True)["category"],
                         "source_unavailable")
        self.assertEqual(cls({"http_status": 429})["category"], "rate_limited")
        self.assertEqual(cls({"error": "forbidden"})["category"], "auth_required")
        for okval in ("ok", "success", "active", "matched", "available", None, "", "valid"):
            self.assertIsNone(cls(okval), okval)
        self.assertEqual(cls("restricted")["category"] if cls("restricted") else None, None)
        q = {"query_id": "Q1", "status": "rate_limited", "http_status": 429}
        self.assertEqual(sp_pipeline.detect_query_access_error(q)["category"], "rate_limited")
        self.assertEqual(sp_pipeline.detect_query_access_error({"executed": False})["category"],
                         "not_executed")
        self.assertIsNone(sp_pipeline.detect_query_access_error({"type": "topic", "status": "pending"}))
        self.assertIsNone(sp_pipeline.detect_query_access_error({"type": "topic", "status": "ok"}))
        ae = sp_pipeline._source_access_error({"source_id": "s1", "login_required": True})
        self.assertEqual(ae["category"], "auth_required")
        self.assertEqual(ae["field"], "login_required")
        ae2 = sp_pipeline._source_access_error({"source_id": "s1", "http_status": 503})
        self.assertEqual(ae2["category"], "source_unavailable")
        self.assertIsNone(sp_pipeline._source_access_error({"source_id": "s1", "status": "active"}))

    def test_query_and_source_access_error_pipeline(self):
        sources = [source("s_green", "green"),
                   source("s_block", "green", login_required=True)]
        records = [
            patent("A", {"type": "publication", "value": "US 2099/000001 A1"},
                   fields={"title": "Thermal control device", "abstract": "thermal management",
                           "keywords": ["thermal"]}),
        ]
        queries = [
            {"query_id": "qa", "type": "topic", "keywords": ["thermal"],
             "status": "rate_limited", "http_status": 429},
            {"query_id": "qb", "type": "number", "number": "US 2099/000001 A1", "http_status": 403},
            {"query_id": "qc", "type": "topic", "keywords": ["thermal"], "source_id": "s_block"},
            {"query_id": "qd", "type": "topic", "keywords": ["thermal"], "executed": False},
            {"query_id": "qe", "type": "number", "number": "US 2099/000001 A1"},
            {"query_id": "qf", "type": "topic", "keywords": ["thermal"],
             "error": "HTTP 503 Service Unavailable"},
        ]
        bb, core = run_bundle(records, queries, sources, case_id="access-mini")
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        qs = qmap(core)
        expect = {
            "qa": ("rate_limited", "U-RATE-LIMITED"),
            "qb": ("auth_required", "U-AUTH-REQUIRED"),
            "qc": ("auth_required", "U-AUTH-REQUIRED"),
            "qd": ("not_executed", "U-QUERY-NOT-EXECUTED"),
            "qf": ("source_unavailable", "U-SOURCE-UNAVAILABLE"),
        }
        for qid, (cat, code) in expect.items():
            qr = qs[qid]
            self.assertEqual(qr["status"], "error", qid)
            self.assertEqual(qr["hits"], [], qid)
            self.assertEqual(qr["hit_count"], 0, qid)
            self.assertEqual(qr["access_error"]["category"], cat, qid)
            self.assertEqual(qr["access_error"]["code"], code, qid)
            self.assertIn(code, qr["flags"], qid)
            self.assertNotIn("U-NO-MATCH", qr["flags"], qid)
            self.assertIn("未补造", qr["notes"][0], qid)
        self.assertEqual(qs["qa"]["access_error"]["http_status"], 429)
        self.assertEqual(qs["qb"]["access_error"]["http_status"], 403)
        self.assertEqual(qs["qc"]["access_error"]["source_id"], "s_block")
        self.assertEqual(qs["qe"]["status"], "matched")
        self.assertEqual([h["record_id"] for h in qs["qe"]["hits"]], ["A"])
        self.assertEqual(core["status"], "partial")
        self.assertEqual(core["summary"]["queries_error"], 5)
        self.assertEqual(core["summary"]["sources_blocked"], 1)
        self.assertEqual(core["summary"]["queries_matched"], 1)
        by_src = {s["source_id"]: s for s in core["sources"]}
        self.assertEqual(by_src["s_block"]["access_error"]["category"], "auth_required")
        self.assertEqual(by_src["s_block"]["license_level"], "green")
        self.assertIsNone(by_src["s_green"]["access_error"])
        rq = [(i["scope"], i["code"]) for i in core["review_queue"]]
        for qid in ("qa", "qb", "qc", "qd", "qf"):
            self.assertIn((qid, "R-ACCESS-BLOCKED"), rq)
        self.assertIn(("s_block", "R-ACCESS-BLOCKED"), rq)
        unc = {u["code"] for u in core["uncertainties"]}
        for code in expect.values():
            self.assertIn(code[1], unc)
        self.assertIn("SP-SOURCE-ACCESS-ERROR", unc)
        self.assertTrue(any("访问/接口异常" in x for x in core["limitations"]))
        self.assertTrue(any(qid in x and "未取得结果" in x for x in core["run_status"]["not_completed"]))
        comp = core["case_brief"]["completeness"]
        self.assertEqual(comp["error_queries"], ["qa", "qb", "qc", "qd", "qf"])
        self.assertEqual(comp["blocked_sources"], ["s_block"])
        self.assertIn("访问/接口异常", core["case_brief"]["one_line"])
        ev = {e["query_id"]: e for e in core["evidence"]}
        self.assertEqual(ev["qa"]["access_error"]["category"], "rate_limited")
        self.assertNotIn("access_error", ev["qe"])
        self.assertEqual(core["case_brief"]["five_questions"]["same_topic_landscape"]["items"][0]
                         .get("error_category"), "rate_limited")
        rights = {s["source_id"]: s for s in
                  core["case_brief"]["five_questions"]["access_and_display_rights"]["sources"]}
        self.assertEqual(rights["s_block"]["access_error"]["category"], "auth_required")
        self.assertNotIn("access_error", rights["s_green"])
        brief = sp_pipeline.build_brief_text(core)
        self.assertIn("status=error hits=0 [access_error=rate_limited, http_status=429]", brief)
        self.assertIn("access_error=auth_required", brief)
        self.assertIn("访问受限来源: s_block(auth_required)", brief)
        self.assertIn("## 五问答复", brief)
        rep = sp_verify.verify_result(copy.deepcopy(core), copy.deepcopy(bb))
        self.assertTrue(rep["verified"], rep["failures"])
        self.assertEqual((rep["checks_passed"], rep["checks_total"]), (11, 11))

    def test_green_display_limits_and_claim_version_truncation(self):
        pol = sp_legal.display_policy("green")
        self.assertEqual((pol["title_limit"], pol["abstract_limit"], pol["claims_limit"],
                          pol["claim_version_limit"]), (400, 600, 1200, 1000))
        self.assertIn("1200", pol["note"])
        records = [
            patent("G1", {"type": "publication", "value": "US 2099/000001 A1"}, source_id="s_green",
                   fields={"title": "T" * 450, "abstract": "A" * 650, "claims_text": "C" * 1300,
                           "keywords": ["gating"]},
                   claim_versions=[
                       {"version_id": "v1", "as_of": "2099-01-01", "text": "V" * 1100,
                        "source_locator": "green#p1-L2"},
                       {"version_id": "v2", "as_of": "2099-02-01", "text": "short version",
                        "source_locator": "green#p2-L1"}]),
            patent("G2", {"type": "publication", "value": "US 2099/000002 A1"}, source_id="s_green",
                   fields={"title": "Short title", "abstract": "short abstract",
                           "claims_text": "1. Short claim", "keywords": ["gating"]}),
        ]
        queries = [{"query_id": "qt", "type": "topic", "keywords": ["gating"]}]
        bb, core = run_bundle(records, queries, [source("s_green", "green")], case_id="green-limit")
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        hits = hmap(qmap(core)["qt"])
        g1 = hits["G1"]
        self.assertEqual((len(g1["title"]), len(g1["abstract"]), len(g1["claims_excerpt"])),
                         (400, 600, 1200))
        self.assertEqual(g1["truncated"], {"title": True, "abstract": True, "claims_excerpt": True})
        cv1, cv2 = g1["claim_versions"]
        self.assertEqual(len(cv1["text_excerpt"]), 1000)
        self.assertTrue(cv1.get("text_truncated"))
        self.assertEqual(cv2["text_excerpt"], "short version")
        self.assertNotIn("text_truncated", cv2)
        self.assertEqual(hits["G2"]["truncated"], {})
        self.assertEqual(hits["G2"]["claim_versions"], [])
        rep = sp_verify.verify_result(copy.deepcopy(core), copy.deepcopy(bb))
        self.assertTrue(rep["verified"], rep["failures"])
        self.assertEqual((rep["checks_passed"], rep["checks_total"]), (11, 11))
        tampered = copy.deepcopy(core)
        tcv = hmap(qmap(tampered)["qt"])["G1"]["claim_versions"][0]
        tcv.pop("text_truncated", None)
        rt = sp_verify.verify_result(tampered, copy.deepcopy(bb))
        self.assertFalse(rt["verified"])
        self.assertIn("C5-LICENSE-GATING", failure_ids(rt))
        tampered2 = copy.deepcopy(core)
        hmap(qmap(tampered2)["qt"])["G1"]["truncated"].pop("claims_excerpt", None)
        rt2 = sp_verify.verify_result(tampered2, copy.deepcopy(bb))
        self.assertIn("C5-LICENSE-GATING", failure_ids(rt2))

    def test_brief_five_questions_digest_deterministic(self):
        core = sample_core()
        brief = sp_pipeline.build_brief_text(core)
        self.assertEqual(brief, sp_pipeline.build_brief_text(sample_core()))
        self.assertIn("## 五问答复（case_brief.five_questions 摘要）", brief)
        for token in ("- 要求保护什么:", "- 同族/文献关联:", "- 当前法律状态:",
                      "- 同主题分布:", "- 可展示/引用权利:"):
            self.assertIn(token, brief)
        self.assertIn("exhaustive=false", brief)
        self.assertIn("访问受限来源: 无", brief)
        self.assertNotIn("2026", brief)
        order = [brief.index(t) for t in ("一句话结论", "五问答复", "查询与命中")]
        self.assertEqual(order, sorted(order))


class TestPdfCliAndAuto(unittest.TestCase):
    def _cli(self, args):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        return subprocess.run([sys.executable, "-B", CLI] + list(args),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)

    def test_pdf_command_summary_text_out_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            pdf = td / "doc.pdf"
            pdf.write_bytes(_build_pdf(_simple_pdf_objects()))
            r = self._cli(["pdf", str(pdf)])
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout)
            self.assertTrue(out["ok"])
            self.assertEqual((out["pages_total"], out["pages_extracted"]), (2, 2))
            self.assertTrue(out["text_layer"])
            self.assertIn("[p1 L1] Hello Patent World", out["text"])
            self.assertEqual(out["pages"][0]["first_line"], "Hello Patent World")
            self.assertNotIn("text_out", out)
            txt_out = td / "doc.txt"
            r = self._cli(["pdf", str(pdf), str(txt_out), "--page", "2"])
            self.assertEqual(r.returncode, 0, r.stderr)
            out2 = json.loads(r.stdout)
            self.assertEqual(out2["page_selected"], 2)
            self.assertEqual(out2["pages_extracted"], 1)
            self.assertEqual(out2["text_out"], str(txt_out))
            self.assertGreater(out2["text_bytes"], 0)
            self.assertEqual(txt_out.read_text(encoding="utf-8"), "[p2 L1] Second page claim text\n")
            scan = td / "scan.pdf"
            scan.write_bytes(_build_pdf(_scan_pdf_objects()))
            r = self._cli(["pdf", str(scan)])
            self.assertEqual(r.returncode, 0, r.stderr)
            sc = json.loads(r.stdout)
            self.assertTrue(sc["ok"])
            self.assertFalse(sc["text_layer"])
            self.assertTrue(sc["ocr_required"])
            self.assertTrue(sc["likely_scanned"])
            self.assertEqual(sc["text"], "")
            self.assertIn("no_text_layer", sc["note"])
            r = self._cli(["pdf", str(td / "missing.pdf")])
            self.assertEqual(r.returncode, 1)
            miss = json.loads(r.stdout)
            self.assertFalse(miss["ok"])
            self.assertEqual(miss["error"]["code"], "SP-PDF-READ")
            r = self._cli(["pdf", "--page", "abc", str(pdf)])
            self.assertEqual(r.returncode, 2)
            self.assertIn("页码必须是整数", r.stderr)
            self.assertIn("pdf <file.pdf>", self._cli(["--help"]).stdout)

    def test_auto_extracts_pdf_attachment_and_handles_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "doc.pdf").write_bytes(_build_pdf(_simple_pdf_objects()))
            (td / "scan.pdf").write_bytes(_build_pdf(_scan_pdf_objects()))
            case = {
                "case_id": "auto-pdf-001", "as_of": "2099-12-01",
                "output_contract": {"case_id": None, "results": None},
                "sources": [{"source_id": "s1", "name": "Local PDF Source", "version": "v1",
                             "query_date": "2099-11-30", "license_level": "green"}],
                "records": [
                    {"record_id": "P1", "kind": "patent", "source_id": "s1",
                     "numbers": ["US 2099/000301 A1"], "title": "PDF sourced record",
                     "file": "doc.pdf"},
                    {"record_id": "P2", "kind": "patent", "source_id": "s1",
                     "numbers": ["US 2099/000302 A1"], "title": "Scan sourced record",
                     "file": "scan.pdf"},
                    {"record_id": "P3", "kind": "patent", "source_id": "s1",
                     "numbers": ["US 2099/000303 A1"], "title": "Missing file record",
                     "file": "nope.pdf"},
                ],
                "queries": [
                    {"query_id": "N1", "type": "number", "text": "US 2099/000301 A1"},
                    {"query_id": "T1", "type": "topic", "keywords": ["Hello"]},
                    {"query_id": "T2", "type": "topic", "keywords": ["Unseenword"]},
                ],
            }
            case_path = td / "case.json"
            case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            r = self._cli(["inspect", str(case_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            insp = json.loads(r.stdout)
            details = {d["ref"]: d for d in insp["file_reference_details"]}
            self.assertTrue(details["doc.pdf"]["exists"])
            self.assertEqual(details["doc.pdf"]["kind"], "pdf")
            self.assertTrue(details["doc.pdf"]["pdf_summary"]["text_layer"])
            self.assertEqual(details["doc.pdf"]["pdf_summary"]["pages_total"], 2)
            self.assertFalse(details["nope.pdf"]["exists"])
            bundle_path = td / "bundle.json"
            r = self._cli(["auto", str(case_path), str(bundle_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            ab = json.loads(bundle_path.read_text(encoding="utf-8"))
            recs = {x["record_id"]: x for x in ab["records"]}
            p1 = recs["P1"]
            self.assertIn("[p1 L1] Hello Patent World", p1["fields"]["text"])
            self.assertIn("[p2 L1] Second page claim text", p1["fields"]["text"])
            self.assertEqual(p1["source_locator"], "doc.pdf#p1-L1")
            self.assertIn("doc.pdf#p1-L1", p1["locators"])
            ex1 = p1["material_extraction"][0]
            self.assertTrue(ex1["text_layer"])
            self.assertFalse(ex1["ocr_required"])
            self.assertEqual(ex1["pages_total"], 2)
            self.assertTrue(any("从 PDF doc.pdf 抽取文本" in t for t in ab["_todo"]))
            p2 = recs["P2"]
            self.assertNotIn("text", p2["fields"])
            ex2 = p2["material_extraction"][0]
            self.assertFalse(ex2["text_layer"])
            self.assertTrue(ex2["ocr_required"])
            self.assertEqual(ex2["note"], "no_text_layer")
            self.assertTrue(any("未检测到文本层" in t for t in ab["_todo"]))
            self.assertTrue(any("未在本地找到" in t and "nope.pdf" in t for t in ab["_todo"]))
            out_dir = td / "out"
            r = self._cli(["run", str(bundle_path), str(out_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["verification"]["verified"], res["verification"]["failures"])
            qs = qmap(res)
            self.assertEqual([h["record_id"] for h in qs["T1"]["hits"]], ["P1"])
            self.assertIn("doc.pdf#p1-L1", qs["T1"]["hits"][0]["locators"])
            self.assertEqual([h["record_id"] for h in qs["N1"]["hits"]], ["P1"])
            self.assertEqual(qs["T2"]["status"], "no_match")
            self.assertNotIn("Unseenword", json.dumps(recs["P2"]["fields"], ensure_ascii=False))
            r = self._cli(["verify", str(out_dir / "result.json"), str(bundle_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            rep = json.loads(r.stdout)
            self.assertEqual((rep["checks_passed"], rep["checks_total"]), (11, 11))

    def test_auto_passes_through_query_and_source_access_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            case = {
                "case_id": "auto-access-001", "as_of": "2099-12-01",
                "sources": [
                    {"source_id": "s1", "name": "Open Source", "version": "v1",
                     "query_date": "2099-11-30", "license_level": "green"},
                    {"source_id": "s2", "name": "Blocked Source", "version": "v1",
                     "query_date": "2099-11-30", "license_level": "green",
                     "access_status": "login_required"},
                ],
                "records": [
                    {"record_id": "R1", "kind": "patent", "source_id": "s1",
                     "source_locator": "auto/r1#p1", "numbers": ["US 2099/000401 A1"],
                     "title": "Access record", "keywords": ["Accessterm"]},
                ],
                "queries": [
                    {"query_id": "T1", "type": "topic", "keywords": ["Accessterm"],
                     "http_status": 503, "error_message": "Service Unavailable"},
                    {"query_id": "T2", "type": "topic", "keywords": ["Accessterm"],
                     "executed": False},
                    {"query_id": "T3", "type": "topic", "keywords": ["Accessterm"],
                     "source_id": "s2"},
                    {"query_id": "T4", "type": "topic", "keywords": ["Accessterm"]},
                ],
            }
            case_path = td / "case.json"
            case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            bundle_path = td / "bundle.json"
            r = self._cli(["auto", str(case_path), str(bundle_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            ab = json.loads(bundle_path.read_text(encoding="utf-8"))
            srcs = {x["source_id"]: x for x in ab["sources"]}
            self.assertEqual(srcs["s2"]["access_status"], "login_required")
            qmap_raw = {q["query_id"]: q for q in ab["queries"]}
            self.assertEqual(qmap_raw["T1"]["http_status"], 503)
            self.assertFalse(qmap_raw["T2"]["executed"])
            self.assertEqual(qmap_raw["T3"]["source_id"], "s2")
            out_dir = td / "out"
            r = self._cli(["run", str(bundle_path), str(out_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["verification"]["verified"], res["verification"]["failures"])
            qs = qmap(res)
            self.assertEqual(qs["T1"]["access_error"]["category"], "source_unavailable")
            self.assertEqual(qs["T1"]["access_error"]["http_status"], 503)
            self.assertEqual(qs["T2"]["access_error"]["category"], "not_executed")
            self.assertEqual(qs["T3"]["access_error"]["category"], "auth_required")
            self.assertEqual(qs["T4"]["status"], "matched")
            self.assertEqual(res["summary"]["queries_error"], 3)
            self.assertEqual(res["summary"]["sources_blocked"], 1)


class TestBoundaryAndAliasRobustness(unittest.TestCase):
    def test_license_boundary_declaration_and_missing_items(self):
        srcs = [
            source("s_complete", "green", permitted_fields=["title", "abstract"],
                   retention="180 days", confidentiality="none"),
            source("s_partial", "yellow",
                   license_boundary={"permitted_fields": ["title"], "retention": "30 days"}),
            source("s_undeclared", "green"),
            source("s_red", "red", permitted_fields=[], retention="90 days",
                   confidentiality="enterprise secret"),
        ]
        recs = [
            patent("P1", "US 2099/000501 A1", source_id="s_complete",
                   fields={"title": "Boundary complete", "abstract": "Alpha abstract",
                           "keywords": ["boundaryterm"]}),
            patent("P2", "US 2099/000502 A1", source_id="s_partial",
                   fields={"title": "Boundary partial", "keywords": ["boundaryterm"]}),
            patent("P3", "US 2099/000503 A1", source_id="s_undeclared",
                   fields={"title": "Boundary undeclared", "keywords": ["boundaryterm"]}),
            patent("P4", "US 2099/000504 A1", source_id="s_red",
                   fields={"title": "Boundary red", "keywords": ["boundaryterm"]}),
        ]
        bb, core = run_bundle(recs, [{"query_id": "T1", "type": "topic",
                                      "keywords": ["boundaryterm"]}], srcs)
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        src_out = {s["source_id"]: s for s in core["sources"]}
        b_complete = src_out["s_complete"]["license_boundary"]
        self.assertEqual(b_complete["status"], "complete")
        self.assertEqual(b_complete["declared_missing"], [])
        self.assertEqual(b_complete["field_scope_declared"], ["title", "abstract"])
        self.assertEqual((b_complete["retention"], b_complete["confidentiality"]),
                         ("180 days", "none"))
        ds = b_complete["display_scope_effective"]
        self.assertEqual((ds["title_limit"], ds["abstract_limit"], ds["claims_limit"],
                          ds["can_quote"]), (400, 600, 1200, True))
        b_partial = src_out["s_partial"]["license_boundary"]
        self.assertEqual(b_partial["status"], "partial_not_declared")
        self.assertEqual(b_partial["declared_missing"], ["confidentiality"])
        self.assertEqual(b_partial["field_scope_declared"], ["title"])
        self.assertIsNone(b_partial["confidentiality"])
        ds_partial = b_partial["display_scope_effective"]
        self.assertEqual((ds_partial["title_limit"], ds_partial["can_quote"]), (200, False))
        b_none = src_out["s_undeclared"]["license_boundary"]
        self.assertEqual(b_none["declared_missing"],
                         ["permitted_fields", "retention", "confidentiality"])
        self.assertIsNone(b_none["retention"])
        b_red = src_out["s_red"]["license_boundary"]
        self.assertEqual((b_red["status"], b_red["field_scope_declared"]), ("complete", []))
        ds_red = b_red["display_scope_effective"]
        self.assertEqual((ds_red["metadata"], ds_red["display_allowed"], ds_red["title_limit"]),
                         (False, False, 0))
        self.assertEqual((b_red["retention"], b_red["confidentiality"]),
                         ("90 days", "enterprise secret"))
        unc_pairs = {(u["code"], u["scope"]) for u in core["uncertainties"]}
        self.assertIn(("SP-LICENSE-BOUNDARY-MISSING", "s_partial"), unc_pairs)
        self.assertIn(("SP-LICENSE-BOUNDARY-MISSING", "s_undeclared"), unc_pairs)
        self.assertNotIn(("SP-LICENSE-BOUNDARY-MISSING", "s_complete"), unc_pairs)
        self.assertNotIn(("SP-LICENSE-BOUNDARY-MISSING", "s_red"), unc_pairs)
        rq_pairs = {(r["scope"], r["code"]) for r in core["review_queue"]}
        self.assertIn(("s_partial", "R-LICENSE-BOUNDARY-MISSING"), rq_pairs)
        self.assertIn(("s_undeclared", "R-LICENSE-BOUNDARY-MISSING"), rq_pairs)
        self.assertNotIn(("s_complete", "R-LICENSE-BOUNDARY-MISSING"), rq_pairs)
        self.assertFalse(any(r["code"] == "R-DATA-SP-LICENSE-BOUNDARY-MISSING"
                             for r in core["review_queue"]))
        rights = {s["source_id"]: s for s in core["case_brief"]["five_questions"]
                  ["access_and_display_rights"]["sources"]}
        self.assertEqual(rights["s_partial"]["license_boundary"]["status"],
                         "partial_not_declared")
        self.assertEqual(rights["s_complete"]["license_boundary"], b_complete)
        self.assertTrue(any(r["rule"] == "LICENSE-BOUNDARY"
                            for r in core["field_mapping"]["rows"]))
        brief = sp_pipeline.build_brief_text(core)
        self.assertIn("retention=180 days | confidentiality=none", brief)
        self.assertIn("retention=未声明 | confidentiality=未声明", brief)

    def test_record_coercion_claim_and_family_aliases(self):
        srcs = [source("s1", "green")]
        a1 = patent("A1", "US 2099/000701 A1", source_id="s1", source_locator="alias/a1#loc",
                    fields={"title": ["Listed", "title"], "abstract": ["Part one", "part two"],
                            "claims_text": ["1. A", "device"], "keywords": ["aliascoerce"]},
                    claim_versions=[{"id": "v1", "date": "2099-01-02", "type": "A1",
                                     "claim_text": "1. A device", "locator": "alias/a1#claims"}],
                    family_links=[{"target": "A2", "basis": "continuation",
                                   "source_locator": "alias/a1#family"}])
        a2 = patent("A2", None, source_id="s1", source_locator="alias/a2#loc",
                    fields={"title": "Target record", "keywords": ["aliascoerce"]})
        a2["numbers"] = [{"publication_number": "US 2099/000702 A1"}]
        bb, core = run_bundle([a1, a2], [{"query_id": "T1", "type": "topic",
                                          "keywords": ["aliascoerce"]}], srcs)
        self.assertTrue(core["verification"]["verified"], core["verification"]["failures"])
        hits = hmap(qmap(core)["T1"])
        self.assertEqual(set(hits), {"A1", "A2"})
        h1 = hits["A1"]
        self.assertEqual((h1["title"], h1["abstract"], h1["claims_excerpt"]),
                         ("Listed title", "Part one part two", "1. A device"))
        cv = h1["claim_versions"][0]
        self.assertEqual((cv["version_id"], cv["as_of"], cv["kind"], cv["source_locator"],
                          cv["text_excerpt"]),
                         ("v1", "2099-01-02", "A1", "alias/a1#claims", "1. A device"))
        self.assertIn("alias/a1#claims", h1["locators"])
        self.assertIn("alias/a1#family", h1["locators"])
        self.assertEqual(hits["A2"]["numbers_normalized"][0]["canonical"],
                         "US-2099000702-A1")
        fams = [f for f in core["families"]["items"] if set(f["members"]) == {"A1", "A2"}]
        self.assertEqual(len(fams), 1)
        self.assertEqual(fams[0]["link_bases"], ["explicit_continuation"])
        self.assertEqual(fams[0]["edges"][0]["locator"], "alias/a1#family")
        rep = sp_verify.verify_result(copy.deepcopy(core), copy.deepcopy(bb))
        self.assertTrue(rep["verified"], rep["failures"])
        self.assertEqual((rep["checks_passed"], rep["checks_total"]), (11, 11))

    def test_auto_boundary_query_value_and_nested_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)

            def cli(args):
                env = dict(os.environ)
                env["PYTHONIOENCODING"] = "utf-8"
                env["PYTHONUTF8"] = "1"
                return subprocess.run([sys.executable, "-B", CLI] + list(args),
                                      capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", env=env)

            case = {
                "case_id": "auto-boundary-001",
                "meta": {"as_of": "2099-12-01", "stale_days": 90, "min_score": 2.0,
                         "synthetic": True},
                "sources": [
                    {"source_id": "s1", "name": "Declared Source", "version": "v1",
                     "query_date": "2099-11-30", "license_level": "green",
                     "license": "CC-BY fictional",
                     "license_boundary": {"permitted_fields": ["title", "abstract"],
                                          "retention": "60 days",
                                          "confidentiality": "none",
                                          "attribution": "cite source"}},
                    {"source_id": "s2", "name": "Undeclared Source", "version": "v1",
                     "query_date": "2099-11-30", "license_level": "yellow"},
                ],
                "records": [
                    {"record_id": "R1", "kind": "patent", "source_id": "s1",
                     "source_locator": "auto/r1#p1",
                     "numbers": ["US 2099/000601 A1"],
                     "title": "Declared boundaryalias record",
                     "keywords": ["boundaryalias"],
                     "facsimile": "missing-scan.pdf"},
                ],
                "queries": [
                    {"query_id": "N1", "type": "number", "value": "US 2099/000601 A1"},
                    {"query_id": "T1", "type": "topic", "keywords": ["boundaryalias"]},
                ],
            }
            case_path = td / "case.json"
            case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            bundle_path = td / "bundle.json"
            r = cli(["auto", str(case_path), str(bundle_path)])
            self.assertEqual(r.returncode, 0, r.stderr)
            ab = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertEqual((ab["stale_days"], ab["min_score"], ab["synthetic"]),
                             (90, 2.0, True))
            asrcs = {s["source_id"]: s for s in ab["sources"]}
            self.assertEqual(asrcs["s1"]["license_boundary"]["retention"], "60 days")
            self.assertNotIn("license_boundary", asrcs["s2"])
            raw_q = {q["query_id"]: q for q in ab["queries"]}
            self.assertEqual(raw_q["N1"]["number"], "US 2099/000601 A1")
            self.assertTrue(any("s2" in t and "许可边界" in t for t in ab["_todo"]))
            self.assertFalse(any("s1" in t and "许可边界" in t for t in ab["_todo"]))
            self.assertTrue(any("missing-scan.pdf" in t and "未在本地找到" in t
                                for t in ab["_todo"]))
            out_dir = td / "out"
            r = cli(["run", str(bundle_path), str(out_dir)])
            self.assertEqual(r.returncode, 0, r.stderr)
            res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
            self.assertTrue(res["verification"]["verified"], res["verification"]["failures"])
            self.assertTrue(res["synthetic_input"])
            rsrcs = {s["source_id"]: s for s in res["sources"]}
            b1 = rsrcs["s1"]["license_boundary"]
            self.assertEqual((b1["status"], b1["declared_missing"]), ("complete", []))
            self.assertEqual(b1["field_scope_declared"], ["title", "abstract"])
            self.assertEqual(b1["retention"], "60 days")
            b2 = rsrcs["s2"]["license_boundary"]
            self.assertEqual(b2["status"], "partial_not_declared")
            self.assertEqual(b2["declared_missing"],
                             ["permitted_fields", "retention", "confidentiality"])
            rq_pairs = {(i["scope"], i["code"]) for i in res["review_queue"]}
            self.assertIn(("s2", "R-LICENSE-BOUNDARY-MISSING"), rq_pairs)
            self.assertNotIn(("s1", "R-LICENSE-BOUNDARY-MISSING"), rq_pairs)
            qs = qmap(res)
            self.assertEqual([h["record_id"] for h in qs["N1"]["hits"]], ["R1"])
            self.assertEqual([h["record_id"] for h in qs["T1"]["hits"]], ["R1"])


if __name__ == "__main__":
    unittest.main()
