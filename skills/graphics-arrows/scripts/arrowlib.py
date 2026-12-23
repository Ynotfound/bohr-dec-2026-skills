"""Deterministic helpers for relation diagrams: parse, audit, layout, render, verify.

Standard library only; stable ordering; no randomness, network or clock reads.
Inputs are tolerant JSON mappings; see references/contract.md for the schema.
"""
import html
import json
import re

ORIENTATIONS = {"landscape": (1600, 900), "portrait": (900, 1600), "square": (1200, 1200)}

DIR_WORDS = (
    ("forward", ("forward", "->", "→", "正向", "单向", "s2t", "source_to_target", "fwd", "right", "down")),
    ("reverse", ("reverse", "<-", "←", "反向", "逆向", "t2s", "target_to_source", "rev", "back", "left", "up")),
    ("both", ("both", "<->", "↔", "双向", "bidirectional", "two_way", "two-way", "mutual")),
    ("none", ("none", "--", "—", "无", "undirected", "无向", "plain", "line", "no_arrow")),
)
ARROW_WORDS = (
    ("target", ("forward", "target", "end", "to_target", "->", "→", "正向", "终点")),
    ("source", ("source", "start", "back", "reverse", "<-", "←", "反向", "起点")),
    ("both", ("both", "<->", "↔", "双向")),
    ("none", ("none", "--", "无", "无箭头", "undirected")),
)
ORIENT_WORDS = (
    ("landscape", ("landscape", "horizontal", "wide", "横版", "横向", "横图")),
    ("portrait", ("portrait", "vertical", "tall", "竖版", "纵向", "竖图")),
    ("square", ("square", "方形", "正方形")),
)


def _norm(v):
    return re.sub(r"\s+", " ", str(v)).strip()


def _match(v, table, default=None):
    if v is None:
        return default
    t = _norm(v).lower()
    for name, words in table:
        if t in words:
            return name
    for name, words in table:
        for w in words:
            if w and w in t:
                return name
    return default


def _first(d, keys, default=None):
    if not isinstance(d, dict):
        return default
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            return d[k]
    return default


NODE_ID_KEYS = ("id", "node_id", "key", "name", "编号", "节点")
NODE_LABEL_KEYS = ("label", "text", "title", "name", "显示文字", "标签", "文字")
REL_SRC_KEYS = ("source", "src", "from", "start", "tail", "起点", "源", "上游")
REL_TGT_KEYS = ("target", "tgt", "to", "dst", "end", "head", "终点", "目标", "下游")
REL_DIR_KEYS = ("direction", "dir", "arrow", "箭头", "方向", "arrow_direction", "kind")
REL_LABEL_KEYS = ("label", "text", "作用", "含义", "meaning", "relation", "name", "title")
EDGE_ARROW_KEYS = ("arrow", "arrow_at", "arrowhead", "direction", "dir", "箭头", "方向", "arrow_end")


def parse_nodes(raw):
    nodes = []
    seen = set()
    if isinstance(raw, dict):
        for k, v in raw.items():
            nid = _norm(k)
            if isinstance(v, dict):
                label = _norm(_first(v, NODE_LABEL_KEYS, k))
            else:
                label = _norm(v if v not in (None, "") else k)
            if nid and nid not in seen:
                nodes.append({"id": nid, "label": label or nid})
                seen.add(nid)
        return nodes
    if not isinstance(raw, list):
        return nodes
    for i, item in enumerate(raw):
        if isinstance(item, str):
            nid = _norm(item)
            label = nid
        elif isinstance(item, dict):
            nid = _norm(_first(item, NODE_ID_KEYS, "N%d" % (i + 1)))
            label = _norm(_first(item, NODE_LABEL_KEYS, nid))
        else:
            continue
        if not nid or nid in seen:
            continue
        nodes.append({"id": nid, "label": label or nid})
        seen.add(nid)
    return nodes


def parse_relations(raw, node_ids=None):
    rels = []
    if isinstance(raw, dict):
        tmp = []
        for k, v in raw.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("id", k)
                tmp.append(item)
        raw = tmp
    if not isinstance(raw, list):
        return rels
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        src = _first(item, REL_SRC_KEYS)
        tgt = _first(item, REL_TGT_KEYS)
        if src is None or tgt is None:
            continue
        src = _norm(src)
        tgt = _norm(tgt)
        d = _match(_first(item, REL_DIR_KEYS, "forward"), DIR_WORDS, "forward")
        if d == "reverse":
            src, tgt = tgt, src
            d = "forward"
        label = _first(item, REL_LABEL_KEYS, "")
        rid = _norm(_first(item, ("id", "relation_id", "编号"), "R%d" % (i + 1)))
        rels.append({"id": rid, "src": src, "tgt": tgt, "dir": d,
                     "label": _norm(label) if label else ""})
    return rels


def parse_observed(raw):
    edges = []
    if isinstance(raw, dict):
        tmp = []
        for k, v in raw.items():
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("id", k)
                tmp.append(item)
        raw = tmp
    if not isinstance(raw, list):
        return edges
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        src = _first(item, REL_SRC_KEYS)
        tgt = _first(item, REL_TGT_KEYS)
        if src is None or tgt is None:
            continue
        arrow = _match(_first(item, EDGE_ARROW_KEYS, "target"), ARROW_WORDS, "target")
        edges.append({"src": _norm(src), "tgt": _norm(tgt), "arrow": arrow,
                      "label": _norm(_first(item, REL_LABEL_KEYS, "") or ""),
                      "ref": _norm(_first(item, ("ref", "relation_id", "id"), "") or "")})
    return edges


def parse_layout(raw):
    out = {"orientation": "landscape", "width": None, "height": None}
    if isinstance(raw, str):
        raw = {"orientation": raw}
    if not isinstance(raw, dict):
        return out
    o = _match(_first(raw, ("orientation", "direction", "mode", "版面", "版式", "目标版面")), ORIENT_WORDS)
    if o:
        out["orientation"] = o
    w = _first(raw, ("width", "canvas_width", "宽", "宽度"))
    h = _first(raw, ("height", "canvas_height", "高", "高度"))
    for k, v in (("width", w), ("height", h)):
        if isinstance(v, (int, float)) and v > 0:
            out[k] = int(round(v))
    if out["width"] and out["height"] and _first(raw, ("orientation", "direction", "mode", "版面")) is None:
        if out["height"] > out["width"]:
            out["orientation"] = "portrait"
        elif out["width"] > out["height"]:
            out["orientation"] = "landscape"
        else:
            out["orientation"] = "square"
    return out


def find_payload(data):
    """Locate the sub-mapping that carries nodes/relations (search depth <= 3)."""
    if not isinstance(data, dict):
        return {}
    keys = ("nodes", "node_list", "节点", "relations", "relation_list", "edges", "关系")

    def has(d):
        return isinstance(d, dict) and any(k in d for k in keys)

    if has(data):
        return data
    queue = [data]
    for _ in range(3):
        nxt = []
        for d in queue:
            if not isinstance(d, dict):
                continue
            for k in ("case", "input", "task", "data", "payload", "material", "materials",
                      "figure", "diagram", "problem", "content"):
                v = d.get(k)
                if has(v):
                    return v
                if isinstance(v, dict):
                    nxt.append(v)
        queue = nxt
    return data


def _fatal(msg):
    import sys
    sys.stderr.write(str(msg) + "\n")
    raise SystemExit(2)


def load_case(path, observed_path=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as exc:
        _fatal("无法读取输入文件 %s：%s" % (path, exc.__class__.__name__))
    except ValueError as exc:
        _fatal("输入不是合法 JSON %s：%s" % (path, str(exc)[:120]))
    base = find_payload(data)
    nodes_raw = _first(base, ("nodes", "node_list", "nodes_list", "节点", "节点清单"))
    rel_raw = _first(base, ("relations", "relation_list", "relations_list", "expected_relations",
                            "correct_relations", "corrected_relations", "edges_expected", "edges",
                            "关系", "关系清单", "连线清单"))
    obs_raw = _first(base, ("observed_edges", "observed", "current_edges", "image_edges",
                            "observed_relations", "图中连线", "现有连线", "原图连线"))
    layout_raw = _first(base, ("target_layout", "target", "layout", "target_layout_spec", "版面", "目标版面"))
    nodes = parse_nodes(nodes_raw)
    rels = parse_relations(rel_raw)
    observed = parse_observed(obs_raw)
    if observed_path:
        try:
            with open(observed_path, "r", encoding="utf-8-sig") as f:
                odata = json.load(f)
        except OSError as exc:
            _fatal("无法读取观测文件 %s：%s" % (observed_path, exc.__class__.__name__))
        except ValueError as exc:
            _fatal("观测文件不是合法 JSON %s：%s" % (observed_path, str(exc)[:120]))
        ob = find_payload(odata)
        obs_val = _first(ob, ("observed_edges", "observed", "current_edges", "image_edges", "edges", "图中连线"), ob)
        observed = parse_observed(obs_val)
    spec = parse_layout(layout_raw)
    if spec["orientation"] == "landscape" and layout_raw is None:
        tl = _first(base, ("orientation", "target_orientation", "target_format", "orientation_target", "版面方向"))
        if tl is not None:
            spec = parse_layout({"orientation": tl})
    case_id = _first(base, ("case_id", "id"), _first(data, ("case_id", "id"), ""))
    title = _first(base, ("title", "name", "caption"), _first(data, ("title", "name"), ""))
    contract = _first(base, ("output_contract", "contract"), _first(data, ("output_contract", "contract"), {}))
    if not isinstance(contract, dict):
        contract = {}
    return {"case_id": _norm(case_id), "title": _norm(title), "nodes": nodes, "relations": rels,
            "observed": observed, "layout": spec, "contract": contract, "raw": data}


def _alias_map(nodes):
    alias = {}
    for n in nodes:
        alias.setdefault(n["id"].lower(), n["id"])
        alias.setdefault(n["label"].lower(), n["id"])
    return alias


def _resolve(v, alias):
    if v is None:
        return None
    s = _norm(v)
    return alias.get(s.lower(), s)


def audit(nodes, relations, observed):
    """Compare the arrows read from the image with the authoritative relation list."""
    alias = _alias_map(nodes)
    findings = []
    used_rel = set()
    used_obs = set()
    norm_obs = []
    for oi, o in enumerate(observed):
        a = _resolve(o["src"], alias)
        b = _resolve(o["tgt"], alias)
        norm_obs.append((a, b))
        if a is None or b is None:
            findings.append({"code": "unreadable_edge", "observed_index": oi, "edge": [o["src"], o["tgt"]],
                             "message": "无法解析连线端点", "fix": "manual_check"})
            used_obs.add(oi)
            continue
        if a == b:
            findings.append({"code": "self_loop", "observed_index": oi, "edge": [a, b],
                             "message": "自环不在关系清单中", "fix": "remove_edge"})
            used_obs.add(oi)
            continue
        cand = None
        for ei, e in enumerate(relations):
            if ei in used_rel:
                continue
            if {_resolve(e["src"], alias), _resolve(e["tgt"], alias)} == {a, b}:
                cand = ei
                break
        if cand is None:
            hint = None
            if o.get("ref"):
                for ei, e in enumerate(relations):
                    if ei not in used_rel and e["id"] == o["ref"]:
                        hint = {"id": e["id"], "source": e["src"], "target": e["tgt"], "dir": e["dir"]}
                        break
            if hint is not None:
                for ei2, e2 in enumerate(relations):
                    if e2["id"] == hint["id"]:
                        used_rel.add(ei2)
                        break
            findings.append({"code": "wrong_target", "observed_index": oi, "edge": [a, b],
                             "observed_arrow": o["arrow"], "candidate": hint,
                             "message": "原图连线两端不在给定关系清单中",
                             "fix": "rewire_endpoint" if hint else "manual_check"})
            used_obs.add(oi)
            continue
        e = relations[cand]
        used_rel.add(cand)
        used_obs.add(oi)
        es = _resolve(e["src"], alias)
        et = _resolve(e["tgt"], alias)
        arrow = o["arrow"]
        base = {"relation_id": e["id"],
                "expected": {"source": es, "target": et, "dir": e["dir"], "label": e["label"]},
                "observed_index": oi, "observed": {"from": a, "to": b, "arrow": arrow}}
        if e["dir"] == "none":
            if arrow != "none":
                findings.append(dict(base, code="unexpected_arrowhead",
                                     message="关系清单为无向线，原图却画了箭头", fix="remove_arrowhead"))
        elif e["dir"] == "both":
            if arrow != "both":
                findings.append(dict(base, code="missing_arrowhead",
                                     message="关系清单为双向，原图未画出两端箭头", fix="add_arrowhead_both_ends"))
        else:
            semantic = None
            if arrow == "target":
                semantic = (a, b)
            elif arrow == "source":
                semantic = (b, a)
            if semantic is None:
                if arrow == "none":
                    findings.append(dict(base, code="missing_arrowhead",
                                         message="单向关系缺少箭头，应补在目标端点", fix="add_arrowhead_at_target"))
                else:
                    findings.append(dict(base, code="extra_arrowhead",
                                         message="单向关系被画成双向，应去掉多出的箭头", fix="keep_only_target_arrowhead"))
            elif semantic != (es, et):
                findings.append(dict(base, code="reversed_arrow",
                                     message="两端对象正确但箭头方向相反",
                                     fix="reverse_direction", draw_from=es, draw_to=et))
    missing = []
    for ei, e in enumerate(relations):
        if ei in used_rel:
            continue
        m = {"relation_id": e["id"], "source": _resolve(e["src"], alias), "target": _resolve(e["tgt"], alias),
             "dir": e["dir"], "label": e["label"]}
        missing.append(m)
        findings.append({"code": "missing_relation", "relation_id": e["id"], "expected": m,
                         "message": "原图中缺少该关系连线", "fix": "add_edge"})
    for f in findings:
        if f["code"] == "wrong_target" and f.get("candidate") is None:
            a, b = f["edge"]
            cands = []
            for ei, e in enumerate(relations):
                if ei in used_rel:
                    continue
                if e["src"] in (a, b) or e["tgt"] in (a, b):
                    cands.append({"id": e["id"], "source": e["src"], "target": e["tgt"], "dir": e["dir"]})
            if len(cands) == 1:
                f["candidate"] = cands[0]
                f["fix"] = "rewire_endpoint"
    counts = {}
    for f in findings:
        counts[f["code"]] = counts.get(f["code"], 0) + 1
    return {"ok": not findings, "n_nodes": len(nodes), "n_expected": len(relations),
            "n_observed": len(observed), "issue_counts": counts, "findings": findings,
            "missing_relations": missing,
            "unmatched_observed": [{"index": i, "edge": list(norm_obs[i]), "arrow": observed[i]["arrow"]}
                                   for i in range(len(observed)) if i not in used_obs]}


def text_units(s):
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in str(s))


def wrap_label(label, max_units=14):
    lines = []
    for para in str(label).split("\n"):
        cur = ""
        cu = 0
        for ch in para:
            w = 2 if ord(ch) > 0x2E7F else 1
            if cu + w > max_units and cur:
                lines.append(cur)
                cur = ""
                cu = 0
            cur += ch
            cu += w
        lines.append(cur if cur else " ")
    return lines or [" "]


def box_size(label):
    lines = wrap_label(label)
    units = max(text_units(l) for l in lines)
    w = max(96, min(280, 14 * units + 36))
    h = max(52, 24 * len(lines) + 26)
    return w, h, lines


def assign_layers(nodes, relations):
    """Longest-path layering on a DAG obtained by dropping DFS back edges."""
    ids = [n["id"] for n in nodes]
    idx = {nid: i for i, nid in enumerate(ids)}
    succ = {i: [] for i in ids}
    for r in relations:
        if r["src"] not in succ or r["tgt"] not in succ or r["src"] == r["tgt"]:
            continue
        if r["tgt"] not in succ[r["src"]]:
            succ[r["src"]].append(r["tgt"])
        if r["dir"] in ("both", "none") and r["src"] not in succ[r["tgt"]]:
            succ[r["tgt"]].append(r["src"])
    dag = {i: [] for i in ids}
    state = {i: 0 for i in ids}
    removed = []
    for root in ids:
        if state[root]:
            continue
        state[root] = 1
        stack = [(root, iter(succ[root]))]
        while stack:
            u, it = stack[-1]
            try:
                v = next(it)
            except StopIteration:
                state[u] = 2
                stack.pop()
                continue
            if state[v] == 0:
                dag[u].append(v)
                state[v] = 1
                stack.append((v, iter(succ[v])))
            elif state[v] == 1:
                removed.append([u, v])
            else:
                dag[u].append(v)
    for k in dag:
        seen = set()
        out = []
        for v in dag[k]:
            if v not in seen:
                seen.add(v)
                out.append(v)
        dag[k] = out
    rank = {i: 0 for i in ids}
    for _ in range(len(ids) + 1):
        changed = False
        for u in ids:
            for v in dag[u]:
                if rank[v] < rank[u] + 1:
                    rank[v] = rank[u] + 1
                    changed = True
        if not changed:
            break
    has_edge = {i: bool(succ[i]) for i in ids}
    for i in ids:
        for v in succ[i]:
            has_edge[v] = True
    maxr = max(rank.values()) if rank else 0
    if maxr > 0:
        for i in ids:
            if not has_edge[i]:
                rank[i] = maxr
    order = {}
    for i in ids:
        order.setdefault(rank[i], []).append(i)
    layers = {r: list(order[r]) for r in order}
    for _ in range(3):
        for r in sorted(layers):
            if r == 0:
                continue
            pos = {}
            for rr, lst in layers.items():
                for pi, nid in enumerate(lst):
                    pos[nid] = (pi + 0.5) / max(1, len(lst))
            def bary(nid):
                ps = [pos[u] for u in ids if nid in dag[u]]
                if not ps:
                    ps = [pos[u] for u in succ[nid] if rank.get(u, 10 ** 6) < r]
                return sum(ps) / len(ps) if ps else pos.get(nid, 0.5)
            layers[r] = sorted(layers[r], key=lambda nid: (bary(nid), idx[nid]))
    ordered = [layers[r] for r in sorted(layers)]
    return ordered, removed


def _port(box, side, i, n):
    span = box["w"] if side in ("T", "B") else box["h"]
    off = 0.0 if n <= 1 else (i - (n - 1) / 2.0) * min(18.0, span / (n + 1.0))
    cx = box["x"] + box["w"] / 2.0
    cy = box["y"] + box["h"] / 2.0
    if side == "L":
        return [round(box["x"], 1), round(cy + off, 1)]
    if side == "R":
        return [round(box["x"] + box["w"], 1), round(cy + off, 1)]
    if side == "T":
        return [round(cx + off, 1), round(box["y"], 1)]
    return [round(cx + off, 1), round(box["y"] + box["h"], 1)]


def route_edges(layout_doc, relations):
    horiz = layout_doc["flows"] == "horizontal"
    boxes = {b["id"]: b for b in layout_doc["nodes"]}
    lidx = {}
    for li, lst in enumerate(layout_doc["layers"]):
        for nid in lst:
            lidx[nid] = li
    plan = []
    counts = {}
    for ri, r in enumerate(relations):
        s = boxes.get(r["src"])
        t = boxes.get(r["tgt"])
        if s is None or t is None or r["src"] == r["tgt"]:
            continue
        forward = lidx[r["src"]] < lidx[r["tgt"]]
        if horiz:
            ss, ts = ("R", "L") if forward else ("T", "T")
        else:
            ss, ts = ("B", "T") if forward else ("R", "R")
        plan.append((ri, r, s, t, forward, ss, ts))
        counts[(s["id"], ss)] = counts.get((s["id"], ss), 0) + 1
        counts[(t["id"], ts)] = counts.get((t["id"], ts), 0) + 1
    used = {}
    edges = []
    channel = 0
    for ri, r, s, t, forward, ss, ts in plan:
        k1 = (s["id"], ss)
        i1 = used.get(k1, 0)
        used[k1] = i1 + 1
        k2 = (t["id"], ts)
        i2 = used.get(k2, 0)
        used[k2] = i2 + 1
        p0 = _port(s, ss, i1, counts[k1])
        p3 = _port(t, ts, i2, counts[k2])
        if forward and horiz:
            mx = round((p0[0] + p3[0]) / 2.0, 1)
            pts = [p0, [mx, p0[1]], [mx, p3[1]], p3]
        elif forward and not horiz:
            my = round((p0[1] + p3[1]) / 2.0, 1)
            pts = [p0, [p0[0], my], [p3[0], my], p3]
        elif horiz:
            top = min(s["y"], t["y"]) - 30 - 14 * channel
            top = max(layout_doc["margin"] * 0.5 + layout_doc["title_band"], top)
            channel += 1
            pts = [p0, [p0[0], top], [p3[0], top], p3]
        else:
            right = max(s["x"] + s["w"], t["x"] + t["w"]) + 30 + 14 * channel
            right = min(layout_doc["canvas"]["width"] - layout_doc["margin"] * 0.4, right)
            channel += 1
            pts = [p0, [right, p0[1]], [right, p3[1]], p3]
        pts = [[round(float(x), 1), round(float(y), 1)] for x, y in pts]
        edges.append({"relation_id": r["id"], "source": r["src"], "target": r["tgt"], "dir": r["dir"],
                      "label": r["label"], "points": pts,
                      "marker_start": r["dir"] == "both",
                      "marker_end": r["dir"] in ("forward", "both")})
    layout_doc["edges"] = edges
    return layout_doc


def layout(nodes, relations, orientation="portrait", width=None, height=None, title=""):
    """Layered collision-free layout along the reading axis of the target canvas."""
    if not nodes:
        raise ValueError("no nodes to lay out")
    W0, H0 = ORIENTATIONS.get(orientation, ORIENTATIONS["portrait"])
    W = int(width) if width else W0
    H = int(height) if height else H0
    margin = 60
    lane_gap = 84
    node_gap = 36
    title_h = 56 if title else 0
    horiz = orientation == "landscape"
    layer_list, removed = assign_layers(nodes, relations)
    nmap = {n["id"]: n for n in nodes}
    sizes = {n["id"]: box_size(n["label"]) for n in nodes}
    L = len(layer_list)
    layer_depths = []
    layer_cross = []
    for lst in layer_list:
        if horiz:
            layer_depths.append(max(sizes[nid][0] for nid in lst))
            layer_cross.append(sum(sizes[nid][1] for nid in lst) + node_gap * (len(lst) - 1))
        else:
            layer_depths.append(max(sizes[nid][1] for nid in lst))
            layer_cross.append(sum(sizes[nid][0] for nid in lst) + node_gap * (len(lst) - 1))
    prim_cap = (W if horiz else H) - 2 * margin
    cross_cap = (H if horiz else W) - 2 * margin - title_h
    total_depth = sum(layer_depths) + lane_gap * (L - 1)
    expanded = False
    if total_depth > prim_cap:
        prim_cap = total_depth
        expanded = True
        if horiz:
            W = total_depth + 2 * margin
        else:
            H = total_depth + 2 * margin + title_h
    max_cross = max(layer_cross)
    if max_cross > cross_cap:
        cross_cap = max_cross
        expanded = True
        if horiz:
            H = max_cross + 2 * margin + title_h
        else:
            W = max_cross + 2 * margin
    slack = max(0.0, prim_cap - total_depth)
    gap_eff = lane_gap + (slack / (L - 1) if L > 1 else 0.0)
    gap_eff = min(gap_eff, 220.0)
    used = sum(layer_depths) + gap_eff * (L - 1)
    start = margin + (prim_cap - used) / 2.0
    boxes = []
    cursor = start
    for li, lst in enumerate(layer_list):
        d = layer_depths[li]
        c = layer_cross[li]
        cc = margin + title_h + (cross_cap - c) / 2.0
        for nid in lst:
            bw, bh, lines = sizes[nid]
            if horiz:
                x = cursor + (d - bw) / 2.0
                y = cc
                cc += bh + node_gap
            else:
                x = cc
                y = cursor + (d - bh) / 2.0
                cc += bw + node_gap
            boxes.append({"id": nid, "label": nmap[nid]["label"], "lines": lines,
                          "x": round(x, 1), "y": round(y, 1), "w": bw, "h": bh})
        cursor += d + gap_eff
    doc = {"orientation": orientation, "canvas": {"width": int(round(W)), "height": int(round(H))},
           "flows": "horizontal" if horiz else "vertical", "title": title,
           "margin": margin, "title_band": title_h, "canvas_expanded": expanded,
           "nodes": boxes, "layers": [[nid for nid in lst] for lst in layer_list],
           "reversed_for_cycles": removed}
    doc = route_edges(doc, relations)
    if width and height and (doc["canvas"]["width"] != int(width) or doc["canvas"]["height"] != int(height)):
        fx = float(width) / doc["canvas"]["width"]
        fy = float(height) / doc["canvas"]["height"]
        f = min(fx, fy)
        for b in doc["nodes"]:
            b["x"] = round(b["x"] * f, 1)
            b["y"] = round(b["y"] * f, 1)
            b["w"] = round(b["w"] * f, 1)
            b["h"] = round(b["h"] * f, 1)
        for e in doc["edges"]:
            e["points"] = [[round(p[0] * f, 1), round(p[1] * f, 1)] for p in e["points"]]
        doc["margin"] = round(doc["margin"] * f, 1)
        doc["title_band"] = round(doc["title_band"] * f, 1)
        doc["canvas"] = {"width": int(width), "height": int(height)}
        doc["scaled_to_target"] = round(f, 4)
    return doc


def _rect_gap(a, b):
    dx = max(b["x"] - (a["x"] + a["w"]), a["x"] - (b["x"] + b["w"]), 0.0)
    dy = max(b["y"] - (a["y"] + a["h"]), a["y"] - (b["y"] + b["h"]), 0.0)
    if dx == 0.0 and dy == 0.0:
        return -min(min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]),
                    min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return round((dx * dx + dy * dy) ** 0.5, 1)


def _seg_rect(p, q, box, pad=0.0):
    xmin = box["x"] + pad
    ymin = box["y"] + pad
    xmax = box["x"] + box["w"] - pad
    ymax = box["y"] + box["h"] - pad
    dx = q[0] - p[0]
    dy = q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, p[0] - xmin), (dx, xmax - p[0]), (-dy, p[1] - ymin), (dy, ymax - p[1])):
        if abs(pk) < 1e-12:
            if qk < 0:
                return False
        else:
            t = qk / pk
            if pk < 0:
                if t > t1:
                    return False
                t0 = max(t0, t)
            else:
                if t < t0:
                    return False
                t1 = min(t1, t)
    return t0 <= t1


def _seg_cross(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1 = orient(a, b, c)
    o2 = orient(a, b, d)
    o3 = orient(c, d, a)
    o4 = orient(c, d, b)
    eps = 1e-9
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and \
       ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)):
        t = o3 / (o3 - o4)
        return (int(round(c[0] + t * (d[0] - c[0]))), int(round(c[1] + t * (d[1] - c[1]))))
    return None


def measure_layout(doc):
    boxes = [b for b in doc.get("nodes", []) if not b.get("dummy")]
    edges = doc.get("edges", [])
    W = doc.get("canvas", {}).get("width", 0)
    H = doc.get("canvas", {}).get("height", 0)
    issues = []
    node_overlaps = 0
    gaps = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            g = _rect_gap(boxes[i], boxes[j])
            if g < 0:
                node_overlaps += 1
            else:
                gaps.append(g)
    min_gap = min(gaps) if gaps else 0.0
    out_of_bounds = 0
    for b in boxes:
        if b["x"] < 0 or b["y"] < 0 or b["x"] + b["w"] > W + 0.01 or b["y"] + b["h"] > H + 0.01:
            out_of_bounds += 1
    hits = 0
    hit_edges = []
    for e in edges:
        pts = e.get("points", [])
        src, tgt = e.get("source"), e.get("target")
        hit = False
        for si in range(len(pts) - 1):
            p, q = pts[si], pts[si + 1]
            for b in boxes:
                if b["id"] == src and si == 0:
                    continue
                if b["id"] == tgt and si == len(pts) - 2:
                    continue
                if _seg_rect(p, q, b, pad=1.5):
                    hit = True
        if hit:
            hits += 1
            hit_edges.append(e.get("relation_id"))
    cross_pts = set()
    for i in range(len(edges)):
        for j in range(i + 1, len(edges)):
            ea, eb = edges[i], edges[j]
            if {ea.get("source"), ea.get("target")} == {eb.get("source"), eb.get("target")}:
                continue
            pa, pb = ea.get("points", []), eb.get("points", [])
            for si in range(len(pa) - 1):
                for sj in range(len(pb) - 1):
                    pt = _seg_cross(pa[si], pa[si + 1], pb[sj], pb[sj + 1])
                    if pt is not None:
                        cross_pts.add(pt)
    marker_bad = 0
    for e in edges:
        d = e.get("dir")
        want_start = d == "both"
        want_end = d in ("forward", "both")
        if bool(e.get("marker_start")) != want_start or bool(e.get("marker_end")) != want_end:
            marker_bad += 1
    orient = doc.get("orientation")
    orientation_ok = True
    if orient == "portrait":
        orientation_ok = H >= W
    elif orient == "landscape":
        orientation_ok = W >= H
    if node_overlaps:
        issues.append("node_overlaps=%d" % node_overlaps)
    if out_of_bounds:
        issues.append("out_of_bounds=%d" % out_of_bounds)
    if hits:
        issues.append("edge_node_hits=%d" % hits)
    if marker_bad:
        issues.append("marker_mismatch=%d" % marker_bad)
    if not orientation_ok:
        issues.append("orientation_mismatch")
    metrics = {"nodes": len(boxes), "edges": len(edges), "canvas": [W, H],
               "node_overlaps": node_overlaps, "out_of_bounds": out_of_bounds,
               "min_box_gap": min_gap, "edge_node_hits": hits, "hit_edges": hit_edges,
               "edge_crossings": len(cross_pts), "marker_mismatch": marker_bad,
               "orientation_ok": orientation_ok}
    return {"ok": not issues, "metrics": metrics, "issues": issues}


def verify_layout(doc, case):
    issues = []
    exp_nodes = case.get("nodes", [])
    exp_ids = [n["id"] for n in exp_nodes]
    got_ids = [b["id"] for b in doc.get("nodes", []) if not b.get("dummy")]
    if set(got_ids) != set(exp_ids) or len(got_ids) != len(exp_ids):
        issues.append("node_set_mismatch: missing=%s extra=%s" % (
            sorted(set(exp_ids) - set(got_ids)), sorted(set(got_ids) - set(exp_ids))))
    labels = {n["id"]: n["label"] for n in exp_nodes}
    for b in doc.get("nodes", []):
        if b["id"] in labels and b.get("label") != labels[b["id"]]:
            issues.append("label_changed:" + b["id"])
    exp_rels = case.get("relations", [])
    edges = doc.get("edges", [])
    if len(edges) != len(exp_rels):
        issues.append("edge_count_mismatch: expected=%d got=%d" % (len(exp_rels), len(edges)))
    by_id = {}
    for e in edges:
        by_id.setdefault(e.get("relation_id"), []).append(e)
    for r in exp_rels:
        got = by_id.get(r["id"], [])
        if len(got) != 1:
            issues.append("relation_missing_or_duplicated:" + r["id"])
            continue
        g = got[0]
        if (g.get("source"), g.get("target"), g.get("dir"), g.get("label", "")) != (r["src"], r["tgt"], r["dir"], r["label"]):
            issues.append("relation_changed:" + r["id"])
    spec = case.get("layout", {})
    if spec.get("orientation") and doc.get("orientation") != spec["orientation"]:
        issues.append("orientation_target_mismatch")
    if spec.get("width") and doc.get("canvas", {}).get("width") != spec["width"]:
        issues.append("width_target_mismatch")
    if spec.get("height") and doc.get("canvas", {}).get("height") != spec["height"]:
        issues.append("height_target_mismatch")
    m = measure_layout(doc)
    issues.extend(m["issues"])
    return {"ok": not issues, "issues": issues, "metrics": m["metrics"]}


def render_svg(doc):
    W = doc["canvas"]["width"]
    H = doc["canvas"]["height"]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
           'font-family="Noto Sans CJK SC, Source Han Sans SC, Arial, sans-serif">' % (W, H, W, H),
           '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
           'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#1f2d3d"/></marker></defs>',
           '<rect x="0" y="0" width="%d" height="%d" fill="#ffffff"/>' % (W, H)]
    if doc.get("title"):
        out.append('<text x="%d" y="34" text-anchor="middle" font-size="22" font-weight="bold" '
                   'fill="#1f2d3d">%s</text>' % (W // 2, html.escape(doc["title"])))
    for e in doc["edges"]:
        pts = " ".join("%s,%s" % (p[0], p[1]) for p in e["points"])
        attrs = ['points="%s"' % pts, 'fill="none"', 'stroke="#33475b"', 'stroke-width="2.2"']
        if e.get("marker_end"):
            attrs.append('marker-end="url(#arrow)"')
        if e.get("marker_start"):
            attrs.append('marker-start="url(#arrow)"')
        out.append('<polyline %s/>' % " ".join(attrs))
    for e in doc["edges"]:
        if not e.get("label"):
            continue
        pts = e["points"]
        best = (pts[0], pts[1])
        bestlen = -1.0
        for i in range(len(pts) - 1):
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            if dx * dx + dy * dy > bestlen:
                bestlen = dx * dx + dy * dy
                best = (pts[i], pts[i + 1])
        mx = round((best[0][0] + best[1][0]) / 2.0, 1)
        my = round((best[0][1] + best[1][1]) / 2.0, 1)
        lw = max(36.0, text_units(e["label"]) * 7.0 + 12.0)
        out.append('<rect x="%s" y="%s" width="%s" height="20" rx="4" fill="#ffffff" fill-opacity="0.92"/>'
                   % (round(mx - lw / 2.0, 1), round(my - 10.0, 1), lw))
        out.append('<text x="%s" y="%s" text-anchor="middle" font-size="13" fill="#33475b">%s</text>'
                   % (mx, round(my + 4.0, 1), html.escape(e["label"])))
    for n in doc["nodes"]:
        if n.get("dummy"):
            continue
        x, y, w, h = n["x"], n["y"], n["w"], n["h"]
        out.append('<rect x="%s" y="%s" width="%s" height="%s" rx="10" fill="#f4f8fc" stroke="#2c4a66" '
                   'stroke-width="2.2"/>' % (x, y, w, h))
        lines = n["lines"]
        lh = 24
        ty = y + h / 2.0 - (lh * len(lines)) / 2.0 + 17.0
        for i, ln in enumerate(lines):
            out.append('<text x="%s" y="%s" text-anchor="middle" font-size="16" fill="#16222e">%s</text>'
                       % (round(x + w / 2.0, 1), round(ty + i * lh, 1), html.escape(ln)))
    out.append('</svg>')
    return "\n".join(out) + "\n"


ARROW_PHRASE = {"forward": "单向箭头，从起点指向终点", "both": "两端均有箭头（双向）", "none": "无箭头连线"}
ARROW_SYM = {"forward": "→", "both": "↔", "none": "—"}
ORIENT_CN = {"landscape": "横版", "portrait": "竖版", "square": "方形"}


def _finding_text(f, labels):
    code = f.get("code")
    e = f.get("expected") or {}
    o = f.get("observed") or {}
    rid = f.get("relation_id", "")
    if code == "missing_relation":
        return "补画缺失连线（%s）：%s %s %s，%s" % (
            rid, labels.get(e.get("source"), e.get("source")), ARROW_SYM.get(e.get("dir"), "-"),
            labels.get(e.get("target"), e.get("target")), ARROW_PHRASE.get(e.get("dir"), ""))
    src_l = labels.get(e.get("source"), e.get("source"))
    tgt_l = labels.get(e.get("target"), e.get("target"))
    if code == "reversed_arrow":
        return "翻转箭头方向（%s）：原图 %s → %s 方向相反，应画成 %s %s %s" % (
            rid, labels.get(o.get("from"), o.get("from")), labels.get(o.get("to"), o.get("to")),
            src_l, ARROW_SYM.get(e.get("dir"), "→"), tgt_l)
    if code == "missing_arrowhead":
        return "补画箭头（%s）：%s %s %s 需要%s" % (rid, src_l, ARROW_SYM.get(e.get("dir"), "→"), tgt_l, ARROW_PHRASE.get(e.get("dir"), ""))
    if code == "extra_arrowhead":
        return "去掉多余箭头（%s）：%s 与 %s 之间只保留指向 %s 的单向箭头" % (rid, src_l, tgt_l, tgt_l)
    if code == "unexpected_arrowhead":
        return "去掉箭头（%s）：%s 与 %s 之间应为无箭头连线" % (rid, src_l, tgt_l)
    if code == "wrong_target":
        a, b = f.get("edge", ["?", "?"])
        cand = f.get("candidate")
        if cand:
            return "修正错误连线：原图 %s — %s 不在清单中，应改为 %s | %s %s %s" % (
                labels.get(a, a), labels.get(b, b), cand["id"], labels.get(cand["source"], cand["source"]),
                ARROW_SYM.get(cand["dir"], "→"), labels.get(cand["target"], cand["target"]))
        return "核对错误连线：原图 %s — %s 不在给定关系清单中，需重连到正确对象或删除" % (labels.get(a, a), labels.get(b, b))
    if code == "self_loop":
        return "删除自环连线：%s" % labels.get(f.get("edge", ["?"])[0], "?")
    return "核对问题类型 %s" % code


def build_prompt(case, audit_res, doc):
    labels = {b["id"]: b["label"] for b in doc["nodes"]}
    W = doc["canvas"]["width"]
    H = doc["canvas"]["height"]
    lines = ["【任务】依据给定关系清单修正原关系图中的连线与箭头，并按目标版面重绘为可直接用于论文的清晰示意图。",
             "【图题】%s" % (case.get("title") or "关系图"),
             "【目标版面】%s，画布 %d x %d 像素（宽 x 高）。" % (ORIENT_CN.get(doc["orientation"], doc["orientation"]), W, H),
             "【必须保留的节点】共 %d 个，文字不得改动、删减或合并：" % len([n for n in doc["nodes"] if not n.get("dummy")])]
    for n in doc["nodes"]:
        if n.get("dummy"):
            continue
        cx = round((n["x"] + n["w"] / 2.0) / W * 100.0, 1)
        cy = round((n["y"] + n["h"] / 2.0) / H * 100.0, 1)
        lines.append("- %s（中心约在画布宽度 %.1f%%、高度 %.1f%% 处）" % (n["label"], cx, cy))
    lines.append("【必须绘制的连线与箭头方向】共 %d 条，端点、方向与标注以下表为准：" % len(doc["edges"]))
    for i, e in enumerate(doc["edges"], 1):
        lbl = "（标注：%s）" % e["label"] if e["label"] else ""
        lines.append("%d. %s %s %s：%s%s" % (i, labels.get(e["source"], e["source"]),
                                            ARROW_SYM.get(e["dir"], "→"), labels.get(e["target"], e["target"]),
                                            ARROW_PHRASE.get(e["dir"], e["dir"]), lbl))
    findings = (audit_res or {}).get("findings") or []
    if findings:
        lines.append("【相对原图必须修正的问题】共 %d 处：" % len(findings))
        for f in findings:
            lines.append("- " + _finding_text(f, labels))
    lines.append("【排版与可读性要求】")
    flow_cn = "从左到右分层排列" if doc["flows"] == "horizontal" else "从上到下分层排列"
    lines.append("- 节点按流程方向%s；同一层节点等距分布，节点框之间保留明显空隙，互不遮挡。" % flow_cn)
    lines.append("- 连线采用水平/垂直折线，从节点边框中点进出；同层或回指连线从节点外侧绕行，不穿过任何节点框。")
    lines.append("- 每条连线的文字标注放在该线中段并加白色底衬；节点文字居中，字号统一。")
    lines.append("- 保持背景干净，深色线条与文字，线条不与节点框或文字重叠。")
    lines.append("【禁止事项】不得新增、删除、改名、合并或拆分任何节点；不得增删或改写任何关系的端点、方向与标注；不得靠删节点或删连线腾出空间；不要加入与关系清单无关的装饰、图例或水印。")
    if audit_res is not None and not findings:
        lines.append("【核对】原图观测未发现待修正项；仍须逐条按上表核对端点与方向后再绘制。")
    lines.append("【输出】按上述版面生成一张完整关系图图片，逐条核对节点、连线、箭头方向与标注与清单一致。")
    return "\n".join(lines) + "\n"


def naive_layout(nodes, relations, orientation="landscape", width=None, height=None, title=""):
    """Baseline: input order in one lane, straight center-to-center lines, no fitting."""
    W0, H0 = ORIENTATIONS.get(orientation, ORIENTATIONS["portrait"])
    W = int(width) if width else W0
    H = int(height) if height else H0
    horiz = orientation == "landscape"
    margin = 60
    gap = 24
    boxes = []
    cur = float(margin)
    for n in nodes:
        bw, bh, lines = box_size(n["label"])
        if horiz:
            x, y = cur, (H - bh) / 2.0
            cur += bw + gap
        else:
            x, y = (W - bw) / 2.0, cur
            cur += bh + gap
        boxes.append({"id": n["id"], "label": n["label"], "lines": lines,
                      "x": round(x, 1), "y": round(y, 1), "w": bw, "h": bh})
    boxes_map = {b["id"]: b for b in boxes}
    edges = []
    for r in relations:
        s = boxes_map.get(r["src"])
        t = boxes_map.get(r["tgt"])
        if s is None or t is None:
            continue
        p0 = [round(s["x"] + s["w"] / 2.0, 1), round(s["y"] + s["h"] / 2.0, 1)]
        p3 = [round(t["x"] + t["w"] / 2.0, 1), round(t["y"] + t["h"] / 2.0, 1)]
        edges.append({"relation_id": r["id"], "source": r["src"], "target": r["tgt"], "dir": r["dir"],
                      "label": r["label"], "points": [p0, p3],
                      "marker_start": r["dir"] == "both", "marker_end": r["dir"] in ("forward", "both")})
    return {"orientation": orientation, "canvas": {"width": W, "height": H},
            "flows": "horizontal" if horiz else "vertical", "title": title,
            "margin": margin, "title_band": 56 if title else 0, "canvas_expanded": False,
            "nodes": boxes, "layers": [[n["id"] for n in nodes]], "reversed_for_cycles": [],
            "edges": edges}


def compare_layouts(case, good_doc):
    spec = case.get("layout", {})
    naive = naive_layout(case["nodes"], case["relations"], spec.get("orientation", "landscape"),
                         spec.get("width"), spec.get("height"), case.get("title", ""))
    nm = measure_layout(naive)["metrics"]
    gm = measure_layout(good_doc)["metrics"]
    keys = ("node_overlaps", "out_of_bounds", "edge_node_hits", "edge_crossings")
    return {"naive": nm, "layered": gm,
            "naive_ok": measure_layout(naive)["ok"],
            "layered_ok": measure_layout(good_doc)["ok"],
            "improved": [k for k in keys if gm[k] < nm[k]],
            "regressed": [k for k in keys if gm[k] > nm[k]]}


def contract_fields(contract):
    if not isinstance(contract, dict):
        return []
    for k in ("required_fields", "fields", "output_fields", "must_have", "required"):
        v = contract.get(k)
        if isinstance(v, list):
            return [str(x) for x in v]
        if isinstance(v, dict):
            return [str(x) for x in v.keys()]
    return []


def build_result(case, audit_res, doc, comparison, artifacts, metrics=None):
    edges_rows = [{"relation_id": e["relation_id"], "source": e["source"], "target": e["target"],
                   "direction": e["dir"], "label": e["label"]} for e in doc["edges"]]
    findings = list((audit_res or {}).get("findings") or [])
    counts = (audit_res or {}).get("issue_counts", {})
    uncertainties = []
    if not case.get("observed"):
        uncertainties.append("输入未提供原图观测连线，箭头核对仅依据关系清单，需在原图上人工确认。")
    for f in findings:
        if f.get("fix") == "manual_check":
            uncertainties.append("问题需人工判断：" + f.get("message", ""))
    if doc.get("canvas_expanded") and not doc.get("scaled_to_target"):
        uncertainties.append("节点/连线条目较多，画布已自动扩展至 %dx%d 以保证可读性。" % (
            doc["canvas"]["width"], doc["canvas"]["height"]))
    if doc.get("scaled_to_target"):
        uncertainties.append("内容超出给定画布，已整体等比缩放至目标尺寸（比例 %.3f）。" % doc["scaled_to_target"])
    cont = case.get("contract") or {}
    required = contract_fields(cont)
    res = {
        "case_id": case.get("case_id", ""),
        "status": "completed",
        "summary": {
            "nodes": len([b for b in doc["nodes"] if not b.get("dummy")]), "relations": len(doc["edges"]),
            "observed_edges": len(case.get("observed", [])),
            "fixes": len(findings), "issue_counts": counts,
            "orientation": doc["orientation"], "canvas": doc["canvas"],
        },
        "corrected_relations": edges_rows,
        "arrow_fixes": findings,
        "layout": {"orientation": doc["orientation"], "flows": doc["flows"],
                   "canvas": doc["canvas"],
                   "node_positions": [{"id": b["id"], "label": b["label"], "x": b["x"], "y": b["y"],
                                       "w": b["w"], "h": b["h"]} for b in doc["nodes"] if not b.get("dummy")],
                   "canvas_expanded": bool(doc.get("canvas_expanded")),
                   "scaled_to_target": doc.get("scaled_to_target")},
        "readability": metrics if metrics is not None else measure_layout(doc)["metrics"],
        "comparison_with_naive": comparison,
        "artifacts": artifacts,
        "uncertainties": uncertainties,
    }
    missing = [f for f in required if f not in res]
    if required:
        res["contract_required_fields"] = required
        res["contract_missing_fields"] = missing
    return res
