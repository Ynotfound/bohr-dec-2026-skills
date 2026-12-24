"""Regression tests for the plugin-team skill (stdlib only, offline, deterministic).

Covers: SKILL.md frontmatter and package hygiene, demo end-to-end metrics for two
materials plus one revision, determinism, shipped workshop artifacts, handoff
protocol semantics, resolve guards, contribution accounting, tamper detection,
CLI exit codes from an unrelated working directory, and documentation honesty.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SKILL_DIR = REPO_ROOT / "skills" / "plugin-team"
SCRIPT = SKILL_DIR / "scripts" / "cowork.py"
ASSETS = SKILL_DIR / "assets"
WORKSHOP = ASSETS / "workshop"
GS = ASSETS / "green_space"
OD = ASSETS / "other_domain"

spec = importlib.util.spec_from_file_location("plugin_team_cowork", SCRIPT)
cw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cw)

ALLOWED_SUFFIXES = {".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".tex", ".py",
                    ".sh", ".js", ".html", ".css", ".svg"}


def run_cli(*args, cwd=None):
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    return subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, encoding="utf8", cwd=str(cwd or REPO_ROOT), env=env)


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    return path


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


class BaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pt-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def demo(self, name="demo"):
        out = self.tmp / name
        res = cw.do_demo(out, ASSETS)
        return out, res

    def init_ws(self, name="ws", with_b=True):
        ws = self.tmp / name
        cw.do_init(ws, GS / "batch.json", by="A", session="setup")
        cw.do_screen(ws, "A", GS / "screen_a.json", "initial", "s1")
        if with_b:
            cw.do_screen(ws, "B", GS / "screen_b.json", "initial", "s1")
        return ws

    def assertCoworkError(self, fn, fragment):
        try:
            fn()
        except cw.CoWorkError as exc:
            self.assertIn(fragment, str(exc))
            return str(exc)
        self.fail("expected CoWorkError containing %r" % fragment)


class PackageTests(unittest.TestCase):
    def test_skill_frontmatter_is_strict_yaml_for_name_and_description(self):
        text = (SKILL_DIR / "SKILL.md").read_text("utf8")
        self.assertTrue(text.startswith("---\n"))
        end = text.index("\n---\n", 4)
        block = text[4:end]
        lines = block.splitlines()
        keys = {}
        for line in lines:
            self.assertIn(": ", line)
            key, value = line.split(": ", 1)
            self.assertNotIn(key, keys)
            keys[key] = value
        self.assertEqual(set(keys), {"name", "description"})
        self.assertEqual(keys["name"], "plugin-team")
        desc = keys["description"]
        self.assertTrue(desc.startswith('"') and desc.endswith('"'))
        parsed = json.loads(desc)
        self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in parsed))
        self.assertIn("plugin-team", text)
        self.assertGreater(len(text), 2000)

    def test_submission_has_required_headings_and_honesty_note(self):
        sub = (SKILL_DIR / "SUBMISSION.md").read_text("utf8")
        for head in ("## 好任务", "## 好作品", "## 好效果"):
            self.assertIn(head, sub)
        self.assertIn("自造样例，不代表官方评分", sub)
        self.assertIn("真实合作者", sub)
        self.assertIn("作者自测", sub)
        self.assertIn("未在科学空间桌面客户端内实测", sub)

    def test_readme_documents_environment_handoff_and_honest_client_status(self):
        readme = (SKILL_DIR / "README.md").read_text("utf8")
        for needle in ("未在科学空间桌面客户端内实测", "命令行等价入口", "Python", "标准库", "assets/workshop",
                       "demo", "verify", "workshop_log.json", "交接"):
            self.assertIn(needle, readme)
        self.assertIn("protocol.md", readme)
        self.assertIn("green_space", readme)

    def test_package_hygiene_limits_extensions_and_utf8(self):
        files = sorted(p for p in SKILL_DIR.rglob("*") if p.is_file())
        self.assertGreaterEqual(len(files), 20)
        self.assertLessEqual(len(files), 50)
        total = 0
        for p in files:
            rel = p.relative_to(SKILL_DIR)
            self.assertNotIn("__pycache__", rel.parts)
            self.assertIn(p.suffix, ALLOWED_SUFFIXES, str(rel))
            self.assertNotIn(p.suffix, {".jsonl", ".zip", ".png", ".jpg", ".jpeg", ".pdf"})
            data = p.read_bytes()
            self.assertLessEqual(len(data), 500 * 1024, str(rel))
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), str(rel))
            text = data.decode("utf8")
            if p.suffix != ".py":
                self.assertNotIn(chr(92), text, "backslash found in " + str(rel))
            total += len(data)
        self.assertLessEqual(total, 2 * 1024 * 1024)
        self.assertTrue((SKILL_DIR / "scripts" / "cowork.py").is_file())

    def test_workshop_folder_has_expected_artifacts(self):
        names = sorted(p.name for p in WORKSHOP.iterdir() if p.is_file())
        self.assertEqual(len(names), 14)
        for needle in ("handoff_01_a_screened.json", "handoff_02_b_screened_supplemented.json",
                       "handoff_03_disagreements.md", "handoff_04_final_decisions.json",
                       "handoff_05_contribution_report.json", "handoff_06_verify_report.json",
                       "workshop_log_v1.json", "workshop_log_v2.json", "demo_summary.json"):
            self.assertIn(needle, names)


class DemoFlowTests(BaseCase):
    def test_demo_end_to_end_metrics_for_two_materials_and_revision(self):
        out, res = self.demo()
        m = res["materials"]
        v1 = m["green_space_v1"]
        self.assertEqual((v1["records"], v1["final_include"], v1["final_exclude"], v1["pending"], v1["deferred"]), (12, 9, 3, 0, 0))
        self.assertEqual(v1["status"], "complete")
        self.assertEqual(v1["raw_agreement"], 0.8333)
        self.assertEqual(v1["cohen_kappa"], 0.625)
        self.assertEqual((v1["disagree"], v1["needs_discussion"], v1["resolved"], v1["handoff_entries"]), (2, 2, 2, 8))
        self.assertTrue(v1["verify_ok"])
        self.assertEqual(v1["workflow_status"], "complete")
        v2 = m["green_space_v2"]
        self.assertEqual((v2["records"], v2["final_include"], v2["final_exclude"]), (12, 7, 5))
        self.assertEqual(v2["status"], "complete")
        self.assertEqual(v2["raw_agreement"], 0.8333)
        self.assertEqual(v2["cohen_kappa"], 0.6571)
        self.assertEqual((v2["disagree"], v2["resolved"], v2["stale_resolutions"]), (2, 2, 1))
        self.assertEqual(v2["archived_decisions"], {"A": 1, "B": 1})
        self.assertEqual((v2["revisions"], v2["handoff_entries"]), (1, 14))
        self.assertTrue(v2["verify_ok"])
        od = m["other_domain"]
        self.assertEqual((od["records"], od["final_include"], od["final_exclude"]), (6, 4, 2))
        self.assertEqual(od["raw_agreement"], 0.8333)
        self.assertEqual(od["cohen_kappa"], 0.6667)
        self.assertEqual((od["disagree"], od["resolved"], od["handoff_entries"]), (1, 1, 6))
        self.assertTrue(od["verify_ok"])
        self.assertEqual(od["status"], "complete")
        ws1 = read_json(out / "green_space_v1" / "out" / "04_final_decisions.json")
        self.assertEqual(ws1["summary"]["final_include_ids"],
                         ["GS-001", "GS-002", "GS-004", "GS-005", "GS-007", "GS-008", "GS-009", "GS-011", "GS-012"])
        self.assertEqual(ws1["summary"]["final_exclude_ids"], ["GS-003", "GS-006", "GS-010"])
        ws2 = read_json(out / "green_space_v2" / "out" / "04_final_decisions.json")
        self.assertEqual(ws2["summary"]["final_include_ids"],
                         ["GS-001", "GS-005", "GS-007", "GS-008", "GS-011", "GS-012", "GS-013"])
        self.assertEqual(ws2["summary"]["final_exclude_ids"], ["GS-002", "GS-003", "GS-004", "GS-006", "GS-010"])
        self.assertEqual([r["id"] for r in ws2["stale_resolutions"]], ["GS-004"])
        self.assertIn("abstract", ws2["stale_resolutions"][0]["stale_reason"])
        batch2 = read_json(out / "green_space_v2" / "batch.json")
        self.assertEqual(batch2["batch_id"], "GS-2026-v2")
        self.assertEqual(batch2["version"], 2)
        self.assertNotIn("GS-009", [r["id"] for r in batch2["records"]])
        self.assertEqual([r["id"] for r in batch2["withdrawn"]], ["GS-009"])
        rev = batch2["revisions"][0]
        self.assertEqual(rev["added_ids"], ["GS-013"])
        self.assertEqual([u["id"] for u in rev["updated"]], ["GS-002", "GS-004"])
        self.assertEqual([w["id"] for w in rev["withdrawn"]], ["GS-009"])
        self.assertEqual(rev["needs_rescreen_ids"], ["GS-002", "GS-004", "GS-013"])

    def test_demo_is_deterministic_byte_for_byte(self):
        out_a, _ = self.demo("a")
        out_b, _ = self.demo("b")
        files_a = sorted(p.relative_to(out_a).as_posix() for p in out_a.rglob("*") if p.is_file())
        files_b = sorted(p.relative_to(out_b).as_posix() for p in out_b.rglob("*") if p.is_file())
        self.assertEqual(files_a, files_b)
        self.assertEqual(len(files_a), 28)
        for rel in files_a:
            ba = (out_a / rel).read_bytes()
            self.assertEqual(ba, (out_b / rel).read_bytes(), rel)
            self.assertNotIn(chr(92), ba.decode("utf8"), rel)

    def test_shipped_workshop_artifacts_match_fresh_demo(self):
        out, _ = self.demo()
        ws1, ws2, ws3 = out / "green_space_v1", out / "green_space_v2", out / "other_domain"
        mapping = [
            (ws1 / "workshop_log.json", "workshop_log_v1.json"),
            (ws1 / "out/01_screened_a.json", "handoff_01_a_screened.json"),
            (ws1 / "out/02_screened_b.json", "handoff_02_b_screened_supplemented.json"),
            (ws1 / "out/03_disagreements.json", "handoff_03_disagreements.json"),
            (ws1 / "out/03_disagreements.md", "handoff_03_disagreements.md"),
            (ws1 / "out/04_final_decisions.json", "handoff_04_final_decisions.json"),
            (ws1 / "out/05_contribution_report.json", "handoff_05_contribution_report.json"),
            (ws1 / "out/06_verify_report.json", "handoff_06_verify_report.json"),
            (ws2 / "workshop_log.json", "workshop_log_v2.json"),
            (ws2 / "out/04_final_decisions.json", "v2_04_final_decisions.json"),
            (ws2 / "out/05_contribution_report.json", "v2_05_contribution_report.json"),
            (ws2 / "out/06_verify_report.json", "v2_06_verify_report.json"),
            (ws3 / "out/05_contribution_report.json", "other_05_contribution_report.json"),
            (out / "demo_summary.json", "demo_summary.json"),
        ]
        for src, name in mapping:
            self.assertEqual((WORKSHOP / name).read_bytes(), src.read_bytes(), name)

    def test_demo_refuses_non_empty_output_dir(self):
        out = self.tmp / "occupied"
        out.mkdir()
        (out / "x.txt").write_text("x", encoding="utf8")
        self.assertCoworkError(lambda: cw.do_demo(out, ASSETS), "必须为空或不存在")


class ProtocolTests(BaseCase):
    def test_merge_lists_only_open_items_and_supplement_closes_missing(self):
        ws = self.init_ws()
        r = cw.do_merge(ws, by="B", session="review")
        c = r["counts"]
        self.assertEqual((c["records"], c["agree_include"], c["agree_exclude"], c["disagree"]), (12, 6, 3, 2))
        self.assertEqual((c["missing_b"], c["missing_a"], c["missing_both"], c["agreed"], c["needs_discussion"]), (1, 0, 0, 9, 3))
        self.assertEqual(r["agreement"]["both_screened"], 11)
        self.assertEqual(r["agreement"]["raw_rate"], 0.8182)
        self.assertEqual(r["agreement"]["cohen_kappa_include_vs_not"], 0.6071)
        self.assertEqual([(i["id"], i["status"]) for i in r["items"]],
                         [("GS-004", "disagree"), ("GS-008", "disagree"), ("GS-012", "missing_b")])
        doc = read_json(ws / "out" / "03_disagreements.json")
        item = doc["items"][0]
        self.assertIn("手机信令", item["abstract"])
        self.assertEqual(item["a"]["decision"], "include")
        self.assertEqual(item["b"]["decision"], "exclude")
        self.assertTrue(item["a"]["reason"] and item["b"]["reason"])
        self.assertIn("讨论", item["prompt"])
        self.assertNotIn("GS-001", [i["id"] for i in doc["items"]])
        md = (ws / "out" / "03_disagreements.md").read_text("utf8")
        for rid in ("GS-004", "GS-008", "GS-012"):
            self.assertIn("### ", md)
            self.assertIn(rid, md)
        self.assertIn("手机信令估算真实访问量并含2019年同期对照", md)
        self.assertIn("仅用手机信令估算，未包含实地使用调查或访谈", md)
        head, tail = md.split("\n---\n", 1)
        open_part = head.split("## 需讨论条目（3）", 1)[1]
        self.assertEqual(open_part.count("### "), 3)
        self.assertIn("### 1. GS-004 · 意见不同", open_part)
        self.assertIn("### 2. GS-008 · 意见不同", open_part)
        self.assertIn("### 3. GS-012 · B 尚未筛选", open_part)
        self.assertIn("- 摘要: 利用2020年2月至4月某市手机信令数据估算主要城市公园的访问量", open_part)
        self.assertNotIn("### ", tail)
        self.assertIn("一致条目（不展开理由）: 共同保留 GS-001", tail)
        self.assertIn("共同排除 GS-003、GS-006、GS-010", tail)
        self.assertNotIn("基于手机信令估算的城市公园访问量变化", tail)
        self.assertNotIn("GS-004", tail)
        r2 = cw.do_screen(ws, "B", GS / "screen_b_supplement.json", "supplement", "review")
        self.assertEqual((r2["imported"], r2["screened"], r2["not_screened"]), (1, 12, 0))
        r3 = cw.do_merge(ws, by="B", session="review")
        self.assertEqual(r3["counts"]["missing_b"], 0)
        self.assertEqual(r3["counts"]["agree_include"], 7)
        self.assertEqual(r3["counts"]["agreed"], 10)
        self.assertEqual(r3["agreement"]["raw_rate"], 0.8333)
        self.assertEqual(r3["agreement"]["cohen_kappa_include_vs_not"], 0.625)
        self.assertEqual([i["id"] for i in r3["items"]], ["GS-004", "GS-008"])

    def test_screen_normalization_idempotency_and_replacement_history(self):
        ws = self.init_ws()
        sb = read_json(ws / "out" / "02_screened_b.json")
        self.assertEqual(sb["counts"]["screened"], 11)
        self.assertEqual(sb["not_screened_ids"], ["GS-012"])
        self.assertEqual(sb["warnings"], ["not_screened:GS-012"])
        cw.do_screen(ws, "B", GS / "screen_b_supplement.json", "supplement", "review")
        log_before = (ws / "workshop_log.json").read_bytes()
        again = cw.do_screen(ws, "B", GS / "screen_b_supplement.json", "supplement", "review")
        self.assertTrue(again.get("unchanged"))
        self.assertEqual(log_before, (ws / "workshop_log.json").read_bytes())
        sb = read_json(ws / "out" / "02_screened_b.json")
        self.assertEqual([r["round"] for r in sb["rounds"]], ["initial", "supplement"])
        self.assertEqual([r["imported"] for r in sb["rounds"]], [11, 1])
        self.assertEqual(sum(1 for h in sb["history"] if h["action"] == "import"), 12)
        self.assertEqual(len(sb["decisions"]), 12)
        self.assertEqual(sb["decisions"][0]["id"], "GS-001")
        self.assertEqual(sb["decisions"][-1]["id"], "GS-012")
        change = write_json(self.tmp / "change_g5.json", {"decisions": [
            {"id": "GS-005", "decision": "exclude", "reason": "补充：样本为志愿者非随机抽样，改判排除"}]})
        r = cw.do_screen(ws, "B", change, "supplement", "review")
        self.assertEqual((r["imported"], r["replaced"], r["rescreened"], r["screened"]), (0, 1, 0, 12))
        sb = read_json(ws / "out" / "02_screened_b.json")
        self.assertEqual(sb["decisions"][4]["decision"], "exclude")
        rep = sb["history"][-1]
        self.assertEqual((rep["id"], rep["action"]), ("GS-005", "replace"))
        self.assertEqual(rep["previous"]["decision"], "include")
        self.assertEqual(rep["current"]["decision"], "exclude")
        self.assertEqual(len(sb["history"]), 13)

    def test_resolve_guards_defer_rerelease_and_finalize_states(self):
        ws = self.init_ws()
        cw.do_merge(ws, by="B")
        missing = write_json(self.tmp / "r_missing.json", {"resolutions": [
            {"id": "GS-012", "final": "include", "rationale": "x"}]})
        agreed = write_json(self.tmp / "r_agreed.json", {"resolutions": [
            {"id": "GS-001", "final": "exclude", "rationale": "x"}]})
        norat = write_json(self.tmp / "r_norat.json", {"resolutions": [
            {"id": "GS-004", "final": "include", "rationale": "  "}]})
        badtok = write_json(self.tmp / "r_badtok.json", {"resolutions": [
            {"id": "GS-004", "final": "maybe", "rationale": "x"}]})
        unk = write_json(self.tmp / "r_unk.json", {"resolutions": [
            {"id": "GS-999", "final": "include", "rationale": "x"}]})
        dup = write_json(self.tmp / "r_dup.json", {"resolutions": [
            {"id": "GS-004", "final": "include", "rationale": "x"},
            {"id": "GS-004", "final": "exclude", "rationale": "y"}]})
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", missing), "请先补筛")
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", agreed), "不能用 resolve 覆盖共识")
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", norat), "缺少 rationale")
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", badtok), "final 无效")
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", unk), "未知文献编号")
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", dup), "编号重复")
        self.assertFalse((ws / "out" / "04_final_decisions.json").exists())
        cw.do_screen(ws, "B", GS / "screen_b_supplement.json", "supplement", "review")
        cw.do_merge(ws, by="B", session="review")
        defer = write_json(self.tmp / "r_defer.json", {"resolutions": [
            {"id": "GS-004", "final": "暂缓", "rationale": "需要查看全文方法部分再定"}]})
        cw.do_resolve(ws, "B", defer, session="discuss")
        cw.do_finalize(ws, by="A", session="confirm")
        fin = read_json(ws / "out" / "04_final_decisions.json")
        self.assertEqual(fin["summary"]["status"], "needs_followup")
        self.assertEqual(fin["summary"]["deferred_ids"], ["GS-004"])
        self.assertEqual(fin["summary"]["pending_ids"], ["GS-008"])
        row4 = [r for r in fin["table"] if r["id"] == "GS-004"][0]
        self.assertEqual((row4["final"], row4["source"], row4["outcome_vs_initial"]), ("deferred", "deferred", "deferred"))
        row8 = [r for r in fin["table"] if r["id"] == "GS-008"][0]
        self.assertEqual((row8["final"], row8["source"], row8["pending_reason"]), ("undecided", "pending", "disagree_unresolved"))
        rep = cw.do_verify(ws)
        self.assertTrue(rep["ok"])
        self.assertEqual((rep["workflow_status"], rep["failed"]), ("needs_followup", 0))
        final_wf = [c for c in rep["checks"] if c["name"] == "workflow_complete"][0]
        self.assertFalse(final_wf["ok"])
        self.assertFalse(final_wf["critical"])
        re4 = write_json(self.tmp / "r_re4.json", {"resolutions": [
            {"id": "GS-004", "final": "include", "rationale": "读完全文后确认有实地校验，保留", "evidence": "方法：用出入口计数校验信令估算。"}]})
        cw.do_resolve(ws, "A", re4, session="discuss")
        fin = read_json(ws / "out" / "04_final_decisions.json")
        item4 = [r for r in fin["resolved_items"] if r["id"] == "GS-004"][0]
        self.assertEqual((item4["final"], item4["adjudicator"], item4["outcome_vs_initial"]), ("include", "A", "matches_a"))
        self.assertEqual(len(item4["history"]), 1)
        self.assertEqual(item4["history"][0]["final"], "defer")
        self.assertEqual(item4["history"][0]["adjudicator"], "B")
        self.assertIn("replaced_at_seq", item4["history"][0])
        r8 = write_json(self.tmp / "r_8.json", {"resolutions": [
            {"id": "GS-008", "final": "include", "rationale": "摘要确有使用频率测量", "evidence": "摘要：测量绿道使用频率。"}]})
        cw.do_resolve(ws, "B", r8, session="discuss")
        cw.do_finalize(ws, by="A", session="confirm")
        rep = cw.do_verify(ws)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["workflow_status"], "complete")
        self.assertEqual((rep["passed"], rep["failed"]), (8, 0))
        report = read_json(ws / "out" / "05_contribution_report.json")
        self.assertEqual(report["outcomes"], {"matches_a": 1, "matches_b": 1, "matches_both": 0, "matches_neither": 0, "deferred": 0})
        self.assertEqual(report["members"]["A"]["adjudications"], 1)
        self.assertEqual(report["members"]["B"]["adjudications"], 1)
        self.assertEqual(report["members"]["A"]["resolutions_favouring_own_initial"], 1)
        self.assertEqual(report["members"]["B"]["resolutions_favouring_own_initial"], 1)
        self.assertEqual([r["id"] for r in report["disagreement_table"]], ["GS-004", "GS-008"])

    def test_contribution_report_accounts_each_member(self):
        out, _ = self.demo()
        r1 = read_json(out / "green_space_v1" / "out" / "05_contribution_report.json")
        a, b = r1["members"]["A"], r1["members"]["B"]
        self.assertEqual((a["decisions_in_force"], a["include"], a["exclude"], a["reasons_present"]), (12, 8, 4, 12))
        self.assertEqual((a["initial_imported"], len(a["rounds"]), a["adjudications"]), (12, 1, 0))
        self.assertEqual((b["decisions_in_force"], b["include"], b["exclude"], b["reasons_present"]), (12, 8, 4, 12))
        self.assertEqual((b["initial_imported"], len(b["rounds"]), b["adjudications"]), (11, 2, 2))
        self.assertEqual(b["rounds"][1]["round"], "supplement")
        self.assertEqual(b["rounds"][1]["source_file"], "screen_b_supplement.json")
        self.assertEqual(b["history_counts"], {"import": 12, "replace": 0, "rescreen": 0})
        self.assertEqual((a["resolutions_favouring_own_initial"], b["resolutions_favouring_own_initial"]), (1, 1))
        self.assertEqual(r1["outcomes"], {"matches_a": 1, "matches_b": 1, "matches_both": 0, "matches_neither": 0, "deferred": 0})
        self.assertEqual(r1["resolved_total"], 2)
        self.assertEqual(r1["status"], "complete")
        chain = r1["handoff_chain"]
        self.assertEqual([e["action"] for e in chain], ["init", "screen", "screen", "merge", "screen", "merge", "resolve", "finalize"])
        self.assertEqual([e["seq"] for e in chain], list(range(1, 9)))
        self.assertEqual([e["actor"] for e in chain], ["A", "A", "B", "B", "B", "B", "B", "A"])
        ws1 = out / "green_space_v1"
        for rel in ("batch.json", "out/01_screened_a.json", "out/02_screened_b.json", "out/03_disagreements.json",
                    "out/03_disagreements.md", "out/04_final_decisions.json"):
            self.assertEqual(r1["artifacts"][rel], hashlib.sha256((ws1 / rel).read_bytes()).hexdigest(), rel)
        r2 = read_json(out / "green_space_v2" / "out" / "05_contribution_report.json")
        self.assertEqual(r2["stale_resolutions"][0]["id"], "GS-004")
        self.assertEqual(r2["members"]["B"]["history_counts"], {"import": 13, "replace": 0, "rescreen": 2})
        self.assertEqual(r2["members"]["A"]["history_counts"], {"import": 13, "replace": 0, "rescreen": 2})
        self.assertEqual(r2["members"]["A"]["archived"], 1)
        self.assertEqual(r2["members"]["B"]["archived"], 1)
        self.assertEqual(r2["revisions"][0]["updated_ids"], ["GS-002", "GS-004"])
        self.assertEqual(r2["revisions"][0]["added_ids"], ["GS-013"])
        self.assertEqual(r2["revisions"][0]["withdrawn_ids"], ["GS-009"])
        self.assertEqual(len(r2["handoff_chain"]), 14)

    def test_uncertain_missing_csv_and_both_uncertain_flow(self):
        batch = write_json(self.tmp / "batch.json", {"batch_id": "T-1", "topic": "t", "criteria": {"include": ["x"], "exclude": "y"},
            "records": [{"id": "R%d" % i, "title": "t%d" % i, "abstract": "a%d" % i, "year": 2020 + i} for i in range(1, 6)]})
        ws = self.tmp / "ws"
        r = cw.do_init(ws, batch)
        self.assertEqual((r["batch_id"], r["records"]), ("T-1", 5))
        self.assertCoworkError(lambda: cw.do_init(ws, batch), "已初始化")
        nb = self.tmp / "not_empty"
        nb.mkdir()
        (nb / "keep.txt").write_text("x", encoding="utf8")
        self.assertCoworkError(lambda: cw.do_init(nb, batch), "非空")
        csv_b = self.tmp / "b.csv"
        csv_b.write_bytes("\ufeffid,decision,reason\nR1,保留,\"好, 含逗号的理由\"\nR2,排除,不好\nR3,待议,不确定\n".encode("utf8"))
        a_in = write_json(self.tmp / "sa.json", {"batch_id": "T-1", "member": "A", "decisions": [
            {"id": "R1", "decision": "include", "reason": "ok"},
            {"id": "R2", "decision": "include", "reason": "ok"},
            {"id": "R3", "decision": "uncertain", "reason": "unsure"},
            {"id": "R4", "decision": "exclude", "reason": ""}]})
        ra = cw.do_screen(ws, "A", a_in)
        rb = cw.do_screen(ws, "B", csv_b)
        self.assertEqual(ra["warnings"], ["missing_reason:R4", "not_screened:R5"])
        self.assertEqual(rb["warnings"], ["not_screened:R4,R5"])
        sb = read_json(ws / "out" / "02_screened_b.json")
        self.assertEqual(sb["decisions"][0]["reason"], "好, 含逗号的理由")
        m = cw.do_merge(ws)
        self.assertEqual(m["counts"], {"records": 5, "agree_include": 1, "agree_exclude": 0, "agree_uncertain": 1,
                                       "disagree": 1, "missing_a": 0, "missing_b": 1, "missing_both": 1, "agreed": 1, "needs_discussion": 4})
        self.assertEqual([(i["id"], i["status"]) for i in m["items"]],
                         [("R2", "disagree"), ("R3", "agree_uncertain"), ("R4", "missing_b"), ("R5", "missing_both")])
        self.assertEqual(m["agreement"]["both_screened"], 3)
        self.assertEqual(m["agreement"]["raw_rate"], 0.3333)
        sup_a = write_json(self.tmp / "sup_a.json", {"decisions": [{"id": "R5", "decision": "include", "reason": "ok"}]})
        sup_b = write_json(self.tmp / "sup_b.json", {"decisions": [
            {"id": "R4", "decision": "exclude", "reason": "ok"}, {"id": "R5", "decision": "exclude", "reason": "no"}]})
        cw.do_screen(ws, "A", sup_a, "supplement")
        cw.do_screen(ws, "B", sup_b, "supplement")
        m2 = cw.do_merge(ws)
        self.assertEqual([(i["id"], i["status"]) for i in m2["items"]],
                         [("R2", "disagree"), ("R3", "agree_uncertain"), ("R5", "disagree")])
        res1 = write_json(self.tmp / "res1.json", {"resolutions": [
            {"id": "R2", "final": "include", "rationale": "r2 why", "evidence": "e"},
            {"id": "R5", "final": "exclude", "rationale": "r5 why"}]})
        cw.do_resolve(ws, "B", res1)
        cw.do_finalize(ws, by="A")
        fin = read_json(ws / "out" / "04_final_decisions.json")
        self.assertEqual(fin["summary"]["status"], "needs_followup")
        self.assertEqual(fin["summary"]["pending_ids"], ["R3"])
        self.assertEqual([(r["id"], r["outcome_vs_initial"]) for r in fin["resolved_items"]],
                         [("R2", "matches_a"), ("R5", "matches_b")])
        res2 = write_json(self.tmp / "res2.json", {"resolutions": [{"id": "R3", "final": "include", "rationale": "r3 why"}]})
        cw.do_resolve(ws, "A", res2)
        fin = read_json(ws / "out" / "04_final_decisions.json")
        r3 = [r for r in fin["resolved_items"] if r["id"] == "R3"][0]
        self.assertEqual((r3["final"], r3["outcome_vs_initial"], r3["adjudicator"]), ("include", "matches_neither", "A"))
        cw.do_finalize(ws, by="A")
        cw.do_verify(ws)
        rep = cw.do_verify(ws)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["workflow_status"], "complete")
        report = read_json(ws / "out" / "05_contribution_report.json")
        self.assertEqual(report["outcomes"], {"matches_a": 1, "matches_b": 1, "matches_both": 0, "matches_neither": 1, "deferred": 0})
        self.assertEqual((report["counts"]["final_include"], report["counts"]["final_exclude"]), (3, 2))

    def test_empty_batch_flow(self):
        batch = write_json(self.tmp / "empty.json", {"batch_id": "EMPTY-1", "records": []})
        ws = self.tmp / "ws_empty"
        cw.do_init(ws, batch)
        empty = write_json(self.tmp / "none.json", {"decisions": []})
        cw.do_screen(ws, "A", empty)
        cw.do_screen(ws, "B", empty)
        m = cw.do_merge(ws)
        self.assertEqual(m["counts"]["records"], 0)
        self.assertIsNone(m["agreement"]["raw_rate"])
        self.assertIsNone(m["agreement"]["cohen_kappa_include_vs_not"])
        self.assertEqual(m["items"], [])
        cw.do_resolve(ws, "B", write_json(self.tmp / "empty_res.json", {"resolutions": []}))
        cw.do_finalize(ws, by="A")
        rep = cw.do_verify(ws)
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["workflow_status"], "complete")
        report = read_json(ws / "out" / "05_contribution_report.json")
        self.assertEqual(report["counts"]["records"], 0)
        self.assertEqual(report["agreement"]["both_screened"], 0)


class RevisionTests(BaseCase):
    def test_revise_invalidates_stale_entries_and_blocks_bad_patches(self):
        out, _ = self.demo()
        ws = self.tmp / "ws_rev"
        shutil.copytree(out / "green_space_v1", ws)
        before = (ws / "batch.json").read_bytes()
        snap = {p.relative_to(ws).as_posix(): p.read_bytes() for p in ws.rglob("*") if p.is_file()}
        bad_cases = [
            ({"target_batch_id": "OTHER", "withdrawn": ["GS-001"]}, "target_batch_id"),
            ({"updated": [{"id": "GS-001", "fields": {"title": "疫情期间城市公园访客量与使用模式变化：基于2020年春季出入口计数的观察研究"}}]}, "没有任何有效变更"),
            ({"withdrawn": ["GS-999"]}, "编号不存在"),
            ({"added": [{"id": "GS-001", "title": "dup"}]}, "已存在或重复"),
            ({"updated": [{"id": "GS-001", "fields": {"abstract": "new"}}], "withdrawn": ["GS-001"]}, "冲突"),
            ({"new_batch_id": "GS-2026-v1", "withdrawn": ["GS-001"]}, "不能与当前"),
            ({"updated": [{"id": "GS-001", "fields": {}}]}, "非空 fields"),
            ({"updated": [{"id": "GS-001", "fields": {"id": "X"}}]}, "不允许修改 id"),
        ]
        for i, (patch, fragment) in enumerate(bad_cases):
            p = write_json(self.tmp / ("bad_patch_%d.json" % i), patch)
            self.assertCoworkError(lambda p=p: cw.do_revise(ws, p, by="A"), fragment)
        self.assertEqual(before, (ws / "batch.json").read_bytes())
        after = {p.relative_to(ws).as_posix(): p.read_bytes() for p in ws.rglob("*") if p.is_file()}
        self.assertEqual(snap, after)
        r = cw.do_revise(ws, GS / "patch_v2.json", by="A", session="revise")
        self.assertEqual((r["version"], r["batch_id"]), (2, "GS-2026-v2"))
        self.assertEqual(r["needs_rescreen_ids"], ["GS-002", "GS-004", "GS-013"])
        self.assertEqual(r["members"]["A"], {"stale_added": ["GS-002", "GS-004"], "archived_added": 1,
                                             "stale_total": 2, "screened": 9, "not_screened": 3})
        self.assertEqual(r["members"]["B"]["stale_added"], ["GS-002", "GS-004"])
        self.assertEqual(r["summary"]["status"], "needs_followup")
        self.assertEqual((r["stale_resolutions"], r["summary"]["pending"]), (1, 3))
        sa = read_json(ws / "out" / "01_screened_a.json")
        sb = read_json(ws / "out" / "02_screened_b.json")
        for sc, member in ((sa, "A"), (sb, "B")):
            self.assertEqual(sc["batch_id"], "GS-2026-v2")
            self.assertEqual([s["id"] for s in sc["stale"]], ["GS-002", "GS-004"])
            self.assertEqual(sc["not_screened_ids"], ["GS-002", "GS-004", "GS-013"])
            self.assertEqual([a["id"] for a in sc["archived"]], ["GS-009"])
            self.assertEqual(sc["archived"][0]["decision"], "include")
            self.assertEqual(sc["counts"]["screened"], 9)
            self.assertEqual(sc["counts"]["stale"], 2)
            self.assertIn("awaiting_rescreen:GS-002,GS-004", sc["warnings"])
            self.assertEqual(member, sc["member"])
        fin = read_json(ws / "out" / "04_final_decisions.json")
        self.assertEqual([x["id"] for x in fin["resolved_items"]], ["GS-008"])
        self.assertEqual([x["id"] for x in fin["stale_resolutions"]], ["GS-004"])
        self.assertEqual(fin["summary"]["pending_ids"], ["GS-002", "GS-004", "GS-013"])
        self.assertEqual(fin["summary"]["deferred_ids"], [])
        self.assertEqual(fin["summary"]["final_include"], 6)
        self.assertEqual(fin["summary"]["final_exclude"], 3)
        self.assertEqual(fin["summary"]["pending"], 3)
        self.assertEqual(fin["summary"]["status"], "needs_followup")
        self.assertNotIn("GS-009", [row["id"] for row in fin["table"]])
        rep = cw.do_verify(ws)
        self.assertFalse(rep["ok"])
        failed = {c["name"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("merge_recomputed", failed)
        self.assertEqual(rep["workflow_status"], "needs_followup")
        self.assertCoworkError(lambda: cw.do_resolve(ws, "B", GS / "resolutions_v2.json"), "过期")

    def test_revise_rescreen_resolve_finalize_verify_round_trip(self):
        out, _ = self.demo()
        ws = self.tmp / "ws_rev"
        shutil.copytree(out / "green_space_v1", ws)
        cw.do_revise(ws, GS / "patch_v2.json", by="A", session="revise")
        ra = cw.do_screen(ws, "A", GS / "screen_a_rescreen_v2.json", "supplement", "rescreen")
        rb = cw.do_screen(ws, "B", GS / "screen_b_rescreen_v2.json", "supplement", "rescreen")
        self.assertEqual((ra["rescreened"], ra["imported"], ra["stale"], ra["not_screened"]), (2, 1, 0, 0))
        self.assertEqual((rb["rescreened"], rb["imported"], rb["stale"], rb["not_screened"]), (2, 1, 0, 0))
        sa = read_json(ws / "out" / "01_screened_a.json")
        self.assertEqual(sa["warnings"], [])
        self.assertEqual(sa["history"][-3]["action"], "rescreen")
        self.assertEqual(sa["history"][-1]["action"], "import")
        m = cw.do_merge(ws, by="B", session="review")
        self.assertEqual([(i["id"], i["status"]) for i in m["items"]],
                         [("GS-002", "disagree"), ("GS-008", "disagree")])
        self.assertEqual((m["counts"]["agree_include"], m["counts"]["agree_exclude"]), (6, 4))
        rv = cw.do_resolve(ws, "B", GS / "resolutions_v2.json", session="discuss")
        self.assertEqual((rv["resolved_submitted"], rv["resolved_total"]), (1, 2))
        self.assertEqual(rv["summary"]["status"], "complete")
        cw.do_finalize(ws, by="A", session="confirm")
        rep = cw.do_verify(ws)
        self.assertTrue(rep["ok"])
        self.assertEqual((rep["passed"], rep["failed"], rep["workflow_status"]), (8, 0, "complete"))
        fin = read_json(ws / "out" / "04_final_decisions.json")
        rows = {r["id"]: r for r in fin["table"]}
        self.assertEqual((rows["GS-002"]["final"], rows["GS-002"]["source"], rows["GS-002"]["adjudicator"], rows["GS-002"]["outcome_vs_initial"]),
                         ("exclude", "adjudicated", "B", "matches_b"))
        self.assertEqual((rows["GS-004"]["final"], rows["GS-004"]["source"], rows["GS-004"]["adjudicator"]), ("exclude", "agreed", None))
        self.assertEqual((rows["GS-008"]["final"], rows["GS-008"]["source"], rows["GS-008"]["outcome_vs_initial"]),
                         ("include", "adjudicated", "matches_b"))
        self.assertEqual((rows["GS-013"]["final"], rows["GS-013"]["source"]), ("include", "agreed"))
        self.assertEqual([r["id"] for r in fin["stale_resolutions"]], ["GS-004"])
        self.assertEqual(fin["stale_resolutions"][0]["final"], "include")
        report = read_json(ws / "out" / "05_contribution_report.json")
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["revisions"][0]["needs_rescreen_ids"], ["GS-002", "GS-004", "GS-013"])
        self.assertEqual(report["members"]["A"]["history_counts"]["rescreen"], 2)
        self.assertEqual(report["members"]["B"]["history_counts"]["rescreen"], 2)
        same = {k: report[k] for k in ("counts", "agreement", "members", "outcomes", "disagreement_table")}
        self.assertEqual(same["counts"]["final_include_ids"], ["GS-001", "GS-005", "GS-007", "GS-008", "GS-011", "GS-012", "GS-013"])
        self.assertEqual(same["counts"]["final_exclude_ids"], ["GS-002", "GS-003", "GS-004", "GS-006", "GS-010"])
        self.assertEqual(same["outcomes"], {"matches_a": 0, "matches_b": 2, "matches_both": 0, "matches_neither": 0, "deferred": 0})


class VerifyTests(BaseCase):
    def test_tamper_detection_on_each_artifact(self):
        out, _ = self.demo()
        ws = out / "green_space_v1"
        self.assertTrue(read_json(ws / "out" / "06_verify_report.json")["ok"])
        p04 = ws / "out" / "04_final_decisions.json"
        orig = p04.read_bytes()
        p04.write_bytes(orig + b" ")
        rep = cw.do_verify(ws)
        self.assertFalse(rep["ok"])
        failed = {c["name"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("artifact_hashes", failed)
        self.assertIn("contributions_recomputed", failed)
        self.assertEqual(read_json(ws / "out" / "06_verify_report.json")["ok"], False)
        p04.write_bytes(orig)
        self.assertTrue(cw.do_verify(ws)["ok"])
        pmd = ws / "out" / "03_disagreements.md"
        orig_md = pmd.read_bytes()
        pmd.write_bytes(orig_md.replace("### 1. GS-004".encode("utf8"), "### 1. GS-XXX".encode("utf8")))
        rep = cw.do_verify(ws)
        self.assertFalse(rep["ok"])
        failed = {c["name"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("merge_recomputed", failed)
        self.assertIn("artifact_hashes", failed)
        pmd.write_bytes(orig_md)
        p01 = ws / "out" / "01_screened_a.json"
        orig_a = p01.read_bytes()
        sc = json.loads(orig_a.decode("utf8"))
        sc["decisions"][0]["reason"] += "（被改动）"
        p01.write_text(cw.dumps(sc), encoding="utf8", newline="\n")
        rep = cw.do_verify(ws)
        self.assertFalse(rep["ok"])
        failed = {c["name"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("merge_recomputed", failed)
        self.assertIn("artifact_hashes", failed)
        self.assertIn("contributions_recomputed", failed)
        p01.write_bytes(orig_a)
        plog = ws / "workshop_log.json"
        orig_log = plog.read_bytes()
        log = json.loads(orig_log.decode("utf8"))
        log["entries"][-1]["actor"] = "X"
        plog.write_text(cw.dumps(log), encoding="utf8", newline="\n")
        rep = cw.do_verify(ws)
        self.assertFalse(rep["ok"])
        failed = {c["name"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("ledger_integrity", failed)
        plog.write_bytes(orig_log)
        self.assertTrue(cw.do_verify(ws)["ok"])

    def test_verify_missing_merge_and_no_write(self):
        ws = self.init_ws()
        rep = cw.do_verify(ws, write=False)
        self.assertFalse(rep["ok"])
        self.assertFalse((ws / "out" / "06_verify_report.json").exists())
        failed = {c["name"] for c in rep["checks"] if not c["ok"]}
        self.assertIn("merge_recomputed", failed)
        self.assertIn("resolutions_valid", failed)
        self.assertIn("contributions_recomputed", failed)
        self.assertIn("artifact_hashes", failed)
        self.assertFalse(rep["workflow_status"] == "complete")
        out, _ = self.demo()
        ws1 = out / "green_space_v1"
        report_path = ws1 / "out" / "06_verify_report.json"
        first = report_path.read_bytes()
        rep2 = cw.do_verify(ws1)
        self.assertTrue(rep2["ok"])
        self.assertEqual(first, report_path.read_bytes())
        report_path.unlink()
        rep3 = cw.do_verify(ws1, write=False)
        self.assertTrue(rep3["ok"])
        self.assertFalse(report_path.exists())


class CliTests(BaseCase):
    def test_cli_full_flow_from_unrelated_cwd_and_relative_outputs(self):
        ws = self.tmp / "cli_ws"
        steps = [
            ("init", ws, "--batch", GS / "batch.json", "--by", "A", "--session", "cli"),
            ("screen", ws, "--member", "A", "--input", GS / "screen_a.json", "--session", "cli"),
            ("screen", ws, "--member", "B", "--input", GS / "screen_b.json", "--session", "cli"),
            ("merge", ws, "--by", "B", "--session", "cli"),
            ("screen", ws, "--member", "B", "--input", GS / "screen_b_supplement.json", "--round", "supplement", "--session", "cli"),
            ("merge", ws, "--by", "B", "--session", "cli"),
            ("resolve", ws, "--member", "B", "--input", GS / "resolutions.json", "--session", "cli"),
            ("finalize", ws, "--by", "A", "--session", "cli"),
        ]
        for args in steps:
            cp = run_cli(*args, cwd=self.tmp)
            self.assertEqual(cp.returncode, 0, "%s: %s %s" % (args[0], cp.stdout[:200], cp.stderr[:200]))
            self.assertTrue(json.loads(cp.stdout)["ok"], args[0])
            self.assertNotIn("Traceback", cp.stderr)
        cp = run_cli("verify", ws, cwd=self.tmp)
        self.assertEqual(cp.returncode, 0, cp.stdout[:300])
        data = json.loads(cp.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["workflow_status"], "complete")
        self.assertTrue((ws / "out" / "06_verify_report.json").is_file())
        mode = self.tmp / "other_repo_copy"
        mode.mkdir()
        cp = run_cli("screen", ws, "--member", "A", "--input", GS / "screen_a.json", cwd=mode)
        self.assertEqual(cp.returncode, 0)
        self.assertTrue(json.loads(cp.stdout).get("unchanged"))
        for p in ws.rglob("*"):
            if p.is_file():
                text = p.read_text("utf8")
                self.assertNotIn(chr(92), text, str(p.name))
                self.assertNotIn(str(self.tmp), text, str(p.name))
                self.assertNotIn(str(REPO_ROOT), text, str(p.name))

    def test_cli_demo_and_occupied_dir(self):
        out = self.tmp / "cli_demo"
        cp = run_cli("demo", out, "--assets", ASSETS, cwd=self.tmp)
        self.assertEqual(cp.returncode, 0, cp.stderr[:300])
        data = json.loads(cp.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["materials"]["green_space_v1"]["status"], "complete")
        self.assertTrue((out / "demo_summary.json").is_file())
        cp2 = run_cli("demo", out, "--assets", ASSETS, cwd=self.tmp)
        self.assertEqual(cp2.returncode, 2)
        self.assertFalse(json.loads(cp2.stdout)["ok"])
        self.assertIn("必须为空或不存在", json.loads(cp2.stdout)["error"])
        self.assertNotIn("Traceback", cp2.stderr)

    def test_cli_invalid_inputs_exit_2_without_traceback(self):
        ws = self.tmp / "err_ws"
        cp = run_cli("init", ws, "--batch", GS / "batch.json", cwd=self.tmp)
        self.assertEqual(cp.returncode, 0)
        unknown = write_json(self.tmp / "u.json", {"decisions": [{"id": "GS-999", "decision": "include", "reason": "x"}]})
        dup = write_json(self.tmp / "d.json", {"decisions": [
            {"id": "GS-001", "decision": "include", "reason": "x"}, {"id": "GS-001", "decision": "exclude", "reason": "y"}]})
        badtok = write_json(self.tmp / "t.json", {"decisions": [{"id": "GS-001", "decision": "keep", "reason": "x"}]})
        wrong_batch = write_json(self.tmp / "wb.json", {"batch_id": "GS-9999", "decisions": []})
        wrong_member = write_json(self.tmp / "wm.json", {"member": "B", "decisions": []})
        bad_csv = self.tmp / "bad.csv"
        bad_csv.write_text("a,b\n1,2\n", encoding="utf8")
        malformed = self.tmp / "bad.json"
        malformed.write_text("{not json", encoding="utf8")
        not_utf8 = self.tmp / "bin.json"
        not_utf8.write_bytes(b"\xff\xfe\x00\x01")
        not_utf8_csv = self.tmp / "bin.csv"
        not_utf8_csv.write_bytes(b"\xff\xfe\x00\x01")
        cases = [
            (("screen", ws, "--member", "A", "--input", unknown), "未知文献编号"),
            (("screen", ws, "--member", "A", "--input", dup), "编号重复"),
            (("screen", ws, "--member", "A", "--input", badtok), "决定值无效"),
            (("screen", ws, "--member", "A", "--input", wrong_batch), "batch_id"),
            (("screen", ws, "--member", "A", "--input", wrong_member), "成员"),
            (("screen", ws, "--member", "A", "--input", bad_csv), "CSV 表头"),
            (("screen", ws, "--member", "A", "--input", malformed), "合法 JSON"),
            (("screen", ws, "--member", "A", "--input", not_utf8), "合法 UTF-8"),
            (("screen", ws, "--member", "A", "--input", not_utf8_csv), "合法 UTF-8"),
            (("screen", ws, "--member", "A", "--input", self.tmp / "absent.json"), "找不到"),
            (("screen", ws, "--member", "C", "--input", unknown), "成员标识"),
            (("screen", ws, "--member", "A", "--input", unknown, "--round", "weird"), "仅支持"),
            (("init", ws, "--batch", GS / "batch.json"), "已初始化"),
            (("merge", ws, "--by", "B"), "缺少 out/01_screened_a.json"),
            (("merge", ws, "--by", "X"), "--by 只能是"),
            (("resolve", ws, "--member", "B", "--input", unknown), "缺少 out/01_screened_a.json"),
            (("finalize", ws), "缺少 out/01_screened_a.json"),
            (("verify", self.tmp / "no_such_ws"), "未初始化"),
        ]
        for args, fragment in cases:
            cp = run_cli(*args, cwd=self.tmp)
            self.assertEqual(cp.returncode, 2, "%s: %s" % (args[0], cp.stdout[:200]))
            self.assertNotIn("Traceback", cp.stderr)
            payload = json.loads(cp.stdout)
            self.assertFalse(payload["ok"])
            self.assertIn(fragment, payload["error"], cp.stdout[:200])
        self.assertFalse((ws / "out" / "01_screened_a.json").exists())
        cp = run_cli("nonsense", cwd=self.tmp)
        self.assertEqual(cp.returncode, 2)
        cp = run_cli("--help", cwd=self.tmp)
        self.assertEqual(cp.returncode, 0)
        self.assertIn("plugin-team", cp.stdout)

    def test_cli_batch_validation_errors(self):
        dup = write_json(self.tmp / "dup_batch.json", {"batch_id": "B1", "records": [
            {"id": "R1", "title": "a"}, {"id": "R1", "title": "b"}]})
        nobid = write_json(self.tmp / "no_bid.json", {"records": []})
        badrecs = write_json(self.tmp / "bad_recs.json", {"batch_id": "B1", "records": "nope"})
        badrec = write_json(self.tmp / "bad_rec.json", {"batch_id": "B1", "records": [{"title": "no id"}]})
        strcrit = write_json(self.tmp / "strcrit.json", {"batch_id": "B2", "criteria": "only include", "records": [{"id": "R1", "title": "a"}]})
        for i, path in enumerate((dup, nobid, badrecs, badrec)):
            cp = run_cli("init", self.tmp / ("v%d" % i), "--batch", path, cwd=self.tmp)
            self.assertEqual(cp.returncode, 2, path.name)
            self.assertNotIn("Traceback", cp.stderr)
        cp = run_cli("init", self.tmp / "v_ok", "--batch", strcrit, cwd=self.tmp)
        self.assertEqual(cp.returncode, 0)
        batch = read_json(self.tmp / "v_ok" / "batch.json")
        self.assertEqual(batch["criteria"], {"include": ["only include"], "exclude": []})
        self.assertEqual(batch["records"][0]["abstract"], "")
        self.assertEqual(batch["version"], 1)


if __name__ == "__main__":
    unittest.main()
