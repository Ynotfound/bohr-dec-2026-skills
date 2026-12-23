import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "skills", "graphics-arrows")
SCRIPTS = os.path.join(SKILL, "scripts")
ASSETS = os.path.join(SKILL, "assets")
CLI = os.path.join(SCRIPTS, "relgraph.py")
SAMPLE_CASE = os.path.join(ASSETS, "sample_case.json")
SAMPLE_OBS = os.path.join(ASSETS, "sample_observed.json")
sys.path.insert(0, SCRIPTS)

import arrowlib as A
import routing as R


def run_cli(*args):
    return subprocess.run([sys.executable, "-B", CLI] + list(args), capture_output=True,
                          text=True, encoding="utf-8", cwd=SKILL)


def tmpdir(case):
    path = tempfile.mkdtemp(prefix="arrows_")
    case.addCleanup(shutil.rmtree, path, True)
    return path


class ParseTests(unittest.TestCase):
    def test_parse_nodes_dict_and_list(self):
        d = A.parse_nodes({"N1": "干旱信号", "N2": {"label": "受体"}})
        self.assertEqual([(n["id"], n["label"]) for n in d], [("N1", "干旱信号"), ("N2", "受体")])
        lst = A.parse_nodes([{"id": "A", "text": "甲"}, "乙", {"name": "A", "label": "重复"}])
        self.assertEqual([(n["id"], n["label"]) for n in lst], [("A", "甲"), ("乙", "乙")])

    def test_direction_normalization(self):
        rels = A.parse_relations([
            {"from": "A", "to": "B", "direction": "反向", "label": "抑制"},
            {"from": "B", "to": "C", "direction": "<->"},
            {"from": "C", "to": "D", "arrow": "无"},
            {"from": "D", "to": "A"},
        ])
        self.assertEqual((rels[0]["src"], rels[0]["tgt"], rels[0]["dir"]), ("B", "A", "forward"))
        self.assertEqual(rels[1]["dir"], "both")
        self.assertEqual(rels[2]["dir"], "none")
        self.assertEqual(rels[3]["dir"], "forward")

    def test_parse_layout_orientation(self):
        self.assertEqual(A.parse_layout({"orientation": "竖版"})["orientation"], "portrait")
        s = A.parse_layout({"width": 900, "height": 1600})
        self.assertEqual((s["orientation"], s["width"], s["height"]), ("portrait", 900, 1600))
        self.assertEqual(A.parse_layout({"版面": "横版", "宽": 1280, "高": 720})["orientation"], "landscape")

    def test_load_case_nested_chinese_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "case.json")
            data = {"case_id": "c-1", "case": {"title": "示例", "节点": {"A": "甲", "B": "乙"},
                    "关系": [{"起点": "A", "终点": "B", "方向": "正向", "含义": "激活"}],
                    "目标版面": {"orientation": "竖版"}},
                    "output_contract": {"required_fields": ["case_id", "notes"]}}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            case = A.load_case(path)
        self.assertEqual(case["case_id"], "c-1")
        self.assertEqual(case["title"], "示例")
        self.assertEqual(case["layout"]["orientation"], "portrait")
        self.assertEqual(A.contract_fields(case["contract"]), ["case_id", "notes"])
        self.assertEqual(case["relations"][0]["label"], "激活")


class AuditTests(unittest.TestCase):
    def nodes(self):
        return A.parse_nodes(["N1", "N2", "N3"])

    def test_reversed_arrow(self):
        nodes = self.nodes()
        rels = A.parse_relations([{"id": "R1", "source": "N1", "target": "N2"}])
        obs = A.parse_observed([{"from": "N2", "to": "N1", "arrow": "target"}])
        res = A.audit(nodes, rels, obs)
        self.assertEqual(res["issue_counts"], {"reversed_arrow": 1})
        f = res["findings"][0]
        self.assertEqual((f["fix"], f["draw_from"], f["draw_to"]), ("reverse_direction", "N1", "N2"))

    def test_wrong_target_with_ref_and_unique_candidate(self):
        nodes = self.nodes()
        rels = A.parse_relations([
            {"id": "R1", "source": "N1", "target": "N2"},
            {"id": "R2", "source": "N2", "target": "N3"},
        ])
        obs = A.parse_observed([
            {"from": "N1", "to": "N2", "arrow": "target"},
            {"from": "N1", "to": "N3", "arrow": "target", "ref": "R2"},
        ])
        res = A.audit(nodes, rels, obs)
        codes = res["issue_counts"]
        self.assertEqual(codes, {"wrong_target": 1})
        f = res["findings"][0]
        self.assertEqual(f["candidate"]["id"], "R2")
        self.assertEqual(f["fix"], "rewire_endpoint")
        self.assertEqual(res["missing_relations"], [])

    def test_missing_and_extra_arrowheads(self):
        nodes = self.nodes()
        rels = A.parse_relations([
            {"id": "R1", "source": "N1", "target": "N2"},
            {"id": "R2", "source": "N2", "target": "N3", "direction": "无"},
            {"id": "R3", "source": "N3", "target": "N1"},
        ])
        obs = A.parse_observed([
            {"from": "N1", "to": "N2", "arrow": "both"},
            {"from": "N2", "to": "N3", "arrow": "target"},
            {"from": "N3", "to": "N1", "arrow": "none"},
        ])
        res = A.audit(nodes, rels, obs)
        self.assertEqual(res["issue_counts"], {"extra_arrowhead": 1, "unexpected_arrowhead": 1, "missing_arrowhead": 1})
        fixes = sorted(f["fix"] for f in res["findings"])
        self.assertEqual(fixes, ["add_arrowhead_at_target", "keep_only_target_arrowhead", "remove_arrowhead"])

    def test_bidirectional_and_clean_audit(self):
        nodes = self.nodes()
        rels = A.parse_relations([{"id": "R1", "source": "N1", "target": "N2", "direction": "双向"}])
        bad = A.audit(nodes, rels, A.parse_observed([{"from": "N1", "to": "N2", "arrow": "target"}]))
        self.assertEqual(bad["findings"][0]["fix"], "add_arrowhead_both_ends")
        good = A.audit(nodes, rels, A.parse_observed([{"from": "N2", "to": "N1", "arrow": "both"}]))
        self.assertTrue(good["ok"])
        self.assertEqual(good["findings"], [])

    def test_alias_by_label_and_missing_relation(self):
        nodes = A.parse_nodes([{"id": "N1", "label": "甲"}, {"id": "N2", "label": "乙"}])
        rels = A.parse_relations([{"id": "R1", "source": "甲", "target": "乙"},
                                  {"id": "R2", "source": "乙", "target": "甲"}])
        obs = A.parse_observed([{"from": "N1", "to": "N2", "arrow": "target"}])
        res = A.audit(nodes, rels, obs)
        self.assertTrue(res["ok"] is False)
        self.assertEqual(res["missing_relations"][0]["relation_id"], "R2")
        self.assertEqual(res["missing_relations"][0]["source"], "N2")

    def test_sample_audit_issue_counts(self):
        case = A.load_case(SAMPLE_CASE, SAMPLE_OBS)
        res = A.audit(case["nodes"], case["relations"], case["observed"])
        self.assertEqual(res["issue_counts"], {"reversed_arrow": 1, "missing_arrowhead": 1,
                                               "wrong_target": 1, "missing_relation": 1})
        self.assertEqual(len(res["findings"]), 4)



class LayoutTests(unittest.TestCase):
    def test_sample_portrait_layout_clean(self):
        case = A.load_case(SAMPLE_CASE, SAMPLE_OBS)
        spec = case["layout"]
        doc = R.layout(case["nodes"], case["relations"], spec["orientation"], spec["width"], spec["height"], case["title"])
        ver = A.verify_layout(doc, case)
        self.assertTrue(ver["ok"], ver["issues"])
        m = ver["metrics"]
        self.assertEqual((m["node_overlaps"], m["out_of_bounds"], m["edge_node_hits"]), (0, 0, 0))
        self.assertTrue(m["orientation_ok"])
        self.assertEqual(m["canvas"], [900, 1600])
        self.assertEqual(m["nodes"], 7)
        self.assertEqual(m["edges"], 9)
        self.assertTrue(len(doc["waypoints"]) >= 1)

    def test_landscape_layout_and_labels(self):
        case = A.load_case(SAMPLE_CASE)
        doc = R.layout(case["nodes"], case["relations"], "landscape", None, None, "横版测试")
        ver = A.verify_layout(doc, {"nodes": case["nodes"], "relations": case["relations"],
                                    "layout": {"orientation": "landscape"}})
        self.assertTrue(ver["ok"], ver["issues"])
        self.assertGreater(doc["canvas"]["width"], doc["canvas"]["height"])
        self.assertEqual(doc["flows"], "horizontal")
        real = [b for b in doc["nodes"] if not b.get("dummy")]
        self.assertEqual(sorted(b["label"] for b in real), sorted(n["label"] for n in case["nodes"]))

    def test_cycle_and_isolated_node(self):
        nodes = A.parse_nodes(["A", "B", "C", "D"])
        rels = A.parse_relations([{"source": "A", "target": "B"}, {"source": "B", "target": "C"},
                                  {"source": "C", "target": "A"}])
        doc = R.layout(nodes, rels, "portrait")
        self.assertTrue(doc["reversed_for_cycles"])
        ver = A.verify_layout(doc, {"nodes": nodes, "relations": rels, "layout": {"orientation": "portrait"}})
        self.assertTrue(ver["ok"], ver["issues"])
        self.assertEqual(ver["metrics"]["edges"], 3)
        self.assertIn("D", [nid for layer in doc["layers"] for nid in layer])

    def test_long_edge_waypoints_and_no_dummy_rendering(self):
        nodes = A.parse_nodes(["A", "B", "C", "D", "E"])
        rels = A.parse_relations([{"source": "A", "target": "B"}, {"source": "B", "target": "C"},
                                  {"source": "C", "target": "D"}, {"source": "D", "target": "E"},
                                  {"id": "skip", "source": "A", "target": "E"}])
        doc = R.layout(nodes, rels, "portrait")
        skip = [e for e in doc["edges"] if e["relation_id"] == "skip"][0]
        self.assertGreaterEqual(len(skip["points"]), 6)
        self.assertEqual(len(doc["waypoints"]), 3)
        svg = A.render_svg(doc)
        self.assertNotIn("~w", svg)
        self.assertEqual(len([b for b in doc["nodes"] if not b.get("dummy")]), 5)

    def test_small_canvas_expands(self):
        nodes = A.parse_nodes(["节点%s" % chr(65 + i) for i in range(12)])
        rels = A.parse_relations([{"source": nodes[i]["id"], "target": nodes[i + 1]["id"]} for i in range(11)])
        doc = R.layout(nodes, rels, "portrait")
        self.assertTrue(doc["canvas_expanded"])
        self.assertGreater(doc["canvas"]["height"], 1600)
        ver = A.verify_layout(doc, {"nodes": nodes, "relations": rels, "layout": {"orientation": "portrait"}})
        self.assertTrue(ver["ok"], ver["issues"])

    def test_explicit_target_size_scaled(self):
        nodes = A.parse_nodes(["N%d" % i for i in range(1, 7)])
        rels = A.parse_relations([{"source": "N%d" % i, "target": "N%d" % (i + 1)} for i in range(1, 6)])
        doc = R.layout(nodes, rels, "portrait", 400, 600, "")
        self.assertEqual(doc["canvas"], {"width": 400, "height": 600})
        self.assertIn("scaled_to_target", doc)
        ver = A.verify_layout(doc, {"nodes": nodes, "relations": rels,
                                    "layout": {"orientation": "portrait", "width": 400, "height": 600}})
        self.assertTrue(ver["ok"], ver["issues"])


class RenderTests(unittest.TestCase):
    def test_svg_deterministic_and_escaped(self):
        nodes = A.parse_nodes([{"id": "A", "label": "α<β & 通路"}, "普通节点"])
        rels = A.parse_relations([{"source": "A", "target": "普通节点", "label": "作用<1>"}])
        doc = R.layout(nodes, rels, "portrait", title="图 <1> & 测试")
        svg1 = A.render_svg(doc)
        svg2 = A.render_svg(doc)
        self.assertEqual(svg1, svg2)
        self.assertIn("&lt;β &amp; 通路", svg1)
        self.assertIn('marker-end="url(#arrow)"', svg1)
        self.assertIn("作用&lt;1&gt;", svg1)
        self.assertTrue(svg1.startswith("<?xml"))

    def test_prompt_content_and_determinism(self):
        case = A.load_case(SAMPLE_CASE, SAMPLE_OBS)
        audit = A.audit(case["nodes"], case["relations"], case["observed"])
        spec = case["layout"]
        doc = R.layout(case["nodes"], case["relations"], spec["orientation"], spec["width"], spec["height"], case["title"])
        p1 = A.build_prompt(case, audit, doc)
        p2 = A.build_prompt(case, audit, doc)
        self.assertEqual(p1, p2)
        self.assertIn("900 x 1600", p1)
        self.assertIn("禁止事项", p1)
        self.assertIn("翻转箭头方向", p1)
        self.assertIn("双向", p1)
        for label in ("干旱信号", "膜受体激酶", "渗透调节"):
            self.assertIn(label, p1)

    def test_build_result_merges_contract(self):
        case = A.load_case(SAMPLE_CASE, SAMPLE_OBS)
        audit = A.audit(case["nodes"], case["relations"], case["observed"])
        spec = case["layout"]
        doc = R.layout(case["nodes"], case["relations"], spec["orientation"], spec["width"], spec["height"], case["title"])
        comp = A.compare_layouts(case, doc)
        case["contract"] = {"required_fields": ["case_id", "change_notes", "corrected_relations"]}
        res = A.build_result(case, audit, doc, comp, ["diagram.svg"])
        self.assertEqual(res["case_id"], "fictional-sample-01")
        self.assertEqual(res["status"], "completed")
        self.assertEqual(len(res["corrected_relations"]), 9)
        self.assertEqual(len(res["arrow_fixes"]), 4)
        self.assertEqual(res["contract_missing_fields"], ["change_notes"])
        self.assertGreater(comp["naive"]["edge_node_hits"], comp["layered"]["edge_node_hits"])
        json.dumps(res, ensure_ascii=False)

    def test_verify_detects_tampering(self):
        case = A.load_case(SAMPLE_CASE, SAMPLE_OBS)
        spec = case["layout"]
        doc = R.layout(case["nodes"], case["relations"], spec["orientation"], spec["width"], spec["height"], case["title"])
        real = [b for b in doc["nodes"] if not b.get("dummy")]
        real[1]["x"] = real[0]["x"]
        real[1]["y"] = real[0]["y"]
        doc["edges"][0]["marker_start"] = True
        doc["edges"].pop()
        ver = A.verify_layout(doc, case)
        self.assertFalse(ver["ok"])
        joined = " ".join(ver["issues"])
        self.assertIn("node_overlaps", joined)
        self.assertIn("marker_mismatch", joined)
        self.assertIn("edge_count_mismatch", joined)


class CliTests(unittest.TestCase):
    def test_inspect_and_audit(self):
        r = run_cli("inspect", SAMPLE_CASE, "--observed", SAMPLE_OBS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nodes: 7", r.stdout)
        self.assertIn("observed_edges: 8", r.stdout)
        r = run_cli("audit", SAMPLE_CASE, "--observed", SAMPLE_OBS)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("issues: 4", r.stdout)

    def test_plan_verify_roundtrip_and_determinism(self):
        tmp = tmpdir(self)
        out1 = os.path.join(tmp, "a")
        out2 = os.path.join(tmp, "b")
        res_path = os.path.join(tmp, "result.json")
        r = run_cli("plan", SAMPLE_CASE, out1, "--observed", SAMPLE_OBS, "--result", res_path, "--quiet")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for name in ("layout.json", "diagram.svg", "prompt.txt", "report.txt"):
            self.assertTrue(os.path.isfile(os.path.join(out1, name)), name)
        self.assertTrue(os.path.isfile(res_path))
        res = json.load(open(res_path, encoding="utf-8"))
        self.assertEqual(res["case_id"], "fictional-sample-01")
        self.assertEqual(res["contract_missing_fields"], [])
        self.assertTrue(res["verification"]["ok"])
        r = run_cli("verify", os.path.join(out1, "layout.json"), SAMPLE_CASE, "--observed", SAMPLE_OBS, "--json")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(json.loads(r.stdout)["ok"])
        r = run_cli("plan", SAMPLE_CASE, out2, "--observed", SAMPLE_OBS, "--quiet")
        self.assertEqual(r.returncode, 0)
        for name in ("layout.json", "diagram.svg", "prompt.txt"):
            b1 = open(os.path.join(out1, name), "rb").read()
            b2 = open(os.path.join(out2, name), "rb").read()
            self.assertEqual(b1, b2, name)

    def test_demo_command(self):
        tmp = tmpdir(self)
        out = os.path.join(tmp, "demo")
        r = run_cli("demo", out)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("发现 4 处需修正", r.stdout)
        self.assertIn("复核: 通过", r.stdout)
        res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
        self.assertEqual(res["comparison_with_naive"]["layered"]["edge_node_hits"], 0)
        self.assertGreater(res["comparison_with_naive"]["naive"]["edge_node_hits"], 0)

    def test_bad_inputs_exit_code_2(self):
        tmp = tmpdir(self)
        bad_rel = os.path.join(tmp, "bad_rel.json")
        with open(bad_rel, "w", encoding="utf-8") as f:
            json.dump({"case_id": "x", "nodes": ["A"], "relations": [{"source": "A", "target": "GHOST"}]}, f)
        r = run_cli("inspect", bad_rel)
        self.assertEqual(r.returncode, 2)
        self.assertIn("不存在的节点", r.stdout + r.stderr)
        bad_json = os.path.join(tmp, "bad.json")
        with open(bad_json, "w", encoding="utf-8") as f:
            f.write("{not json")
        r = run_cli("plan", bad_json, os.path.join(tmp, "o"))
        self.assertEqual(r.returncode, 2)
        r = run_cli("inspect", os.path.join(tmp, "missing.json"))
        self.assertEqual(r.returncode, 2)
        empty = os.path.join(tmp, "empty.json")
        with open(empty, "w", encoding="utf-8") as f:
            json.dump({"nodes": [], "relations": []}, f)
        r = run_cli("plan", empty, os.path.join(tmp, "o2"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("缺少节点清单", r.stdout + r.stderr)
        r = run_cli("verify", os.path.join(tmp, "nope.json"), SAMPLE_CASE)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
