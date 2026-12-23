"""Layered relayout with orthogonal corridor routing (standard library only).

Long forward edges get dummy waypoints in intermediate layers; every segment
runs inside the free corridor between two layer bands. Back edges and
same-layer edges are routed through a reserved outside lane. Deterministic.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arrowlib as A


def _corridor(horiz, n_layers, band_top, band_bot, band_left, band_right):
    def corridor(li):
        if li < 0:
            return (band_left[0] - 30.0) if horiz else (band_top[0] - 30.0)
        if li >= n_layers - 1:
            return (band_right[n_layers - 1] + 30.0) if horiz else (band_bot[n_layers - 1] + 30.0)
        if horiz:
            return (band_right[li] + band_left[li + 1]) / 2.0
        return (band_bot[li] + band_top[li + 1]) / 2.0
    return corridor


def route_edges(doc, relations):
    horiz = doc["flows"] == "horizontal"
    boxes = {b["id"]: b for b in doc["nodes"]}
    lidx = {bid: b["layer"] for bid, b in boxes.items()}
    wp = doc.pop("_wp", {})
    n_layers = max(lidx.values()) + 1 if lidx else 0
    band_top, band_bot, band_left, band_right = {}, {}, {}, {}
    for b in doc["nodes"]:
        li = b["layer"]
        band_top[li] = min(band_top.get(li, 1e18), b["y"])
        band_bot[li] = max(band_bot.get(li, -1e18), b["y"] + b["h"])
        band_left[li] = min(band_left.get(li, 1e18), b["x"])
        band_right[li] = max(band_right.get(li, -1e18), b["x"] + b["w"])
    corridor = _corridor(horiz, n_layers, band_top, band_bot, band_left, band_right)
    plan = []
    for ri, r in enumerate(relations):
        if r["src"] not in lidx or r["tgt"] not in lidx or r["src"] == r["tgt"]:
            continue
        a, b = lidx[r["src"]], lidx[r["tgt"]]
        if a < b:
            chain = [r["src"]]
            for li in range(a + 1, b):
                chain.append(wp[(ri, li)])
            chain.append(r["tgt"])
            plan.append((ri, r, "forward", chain))
        else:
            plan.append((ri, r, "lane", None))
    exit_key = "R" if horiz else "B"
    entry_key = "L" if horiz else "T"
    exit_counts, entry_counts = {}, {}
    for ri, r, kind, chain in plan:
        if kind == "forward":
            for k in range(len(chain) - 1):
                s_id, t_id = chain[k], chain[k + 1]
                exit_counts[s_id] = exit_counts.get(s_id, 0) + 1
                entry_counts[t_id] = entry_counts.get(t_id, 0) + 1
        else:
            exit_counts[r["src"]] = exit_counts.get(r["src"], 0) + 1
            entry_counts[r["tgt"]] = entry_counts.get(r["tgt"], 0) + 1
    exit_used, entry_used = {}, {}
    W = doc["canvas"]["width"]
    H = doc["canvas"]["height"]
    reserve = doc.get("lane_reserve", 0)
    lane_no = 0
    edges = []
    for ri, r, kind, chain in plan:
        pts = []
        if kind == "forward":
            for k in range(len(chain) - 1):
                s = boxes[chain[k]]
                t = boxes[chain[k + 1]]
                si = exit_used.get(s["id"], 0)
                exit_used[s["id"]] = si + 1
                ti = entry_used.get(t["id"], 0)
                entry_used[t["id"]] = ti + 1
                p0 = A._port(s, exit_key, si, exit_counts[s["id"]])
                p3 = A._port(t, entry_key, ti, entry_counts[t["id"]])
                c = round(corridor(s["layer"]), 1)
                if horiz:
                    seg = [p0, [c, p0[1]], [c, p3[1]], p3]
                else:
                    seg = [p0, [p0[0], c], [p3[0], c], p3]
                for p in seg:
                    if not pts or pts[-1] != p:
                        pts.append(p)
        else:
            s = boxes[r["src"]]
            t = boxes[r["tgt"]]
            si = exit_used.get(s["id"], 0)
            exit_used[s["id"]] = si + 1
            ti = entry_used.get(t["id"], 0)
            entry_used[t["id"]] = ti + 1
            p0 = A._port(s, exit_key, si, exit_counts[s["id"]])
            p3 = A._port(t, entry_key, ti, entry_counts[t["id"]])
            c1 = round(corridor(s["layer"]), 1)
            c2 = round(corridor(t["layer"] - 1), 1)
            if horiz:
                lane = round(H - doc["margin"] - reserve + 30.0 + 14.0 * lane_no, 1)
                seg = [p0, [c1, p0[1]], [c1, lane], [c2, lane], [c2, p3[1]], p3]
            else:
                lane = round(W - doc["margin"] - reserve + 30.0 + 14.0 * lane_no, 1)
                seg = [p0, [p0[0], c1], [lane, c1], [lane, c2], [p3[0], c2], p3]
            lane_no += 1
            for p in seg:
                if not pts or pts[-1] != p:
                    pts.append(p)
        pts = [[round(float(x), 1), round(float(y), 1)] for x, y in pts]
        edges.append({"relation_id": r["id"], "source": r["src"], "target": r["tgt"], "dir": r["dir"],
                      "label": r["label"], "points": pts,
                      "marker_start": r["dir"] == "both",
                      "marker_end": r["dir"] in ("forward", "both")})
    doc["edges"] = edges
    return doc


def layout(nodes, relations, orientation="portrait", width=None, height=None, title=""):
    """Layered layout along the reading axis of the target canvas."""
    if not nodes:
        raise ValueError("no nodes to lay out")
    W0, H0 = A.ORIENTATIONS.get(orientation, A.ORIENTATIONS["portrait"])
    W = int(width) if width else W0
    H = int(height) if height else H0
    margin = 60
    lane_gap = 84
    node_gap = 36
    title_h = 56 if title else 0
    horiz = orientation == "landscape"
    layer_list, removed = A.assign_layers(nodes, relations)
    sizes = {n["id"]: A.box_size(n["label"]) for n in nodes}
    labels = {n["id"]: n["label"] for n in nodes}
    lidx = {}
    for li, lst in enumerate(layer_list):
        for nid in lst:
            lidx[nid] = li
    wp = {}
    special_count = 0
    for ri, r in enumerate(relations):
        if r["src"] not in lidx or r["tgt"] not in lidx or r["src"] == r["tgt"]:
            continue
        a, b = lidx[r["src"]], lidx[r["tgt"]]
        if a < b:
            for li in range(a + 1, b):
                did = "~w%d_%d" % (ri, li)
                wp[(ri, li)] = did
                lidx[did] = li
                sizes[did] = (14, 14, [" "])
                layer_list[li].append(did)
        else:
            special_count += 1
    reserve = (50 + 14 * special_count) if special_count else 0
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
    prim_cap = (W if horiz else H) - 2 * margin - (0 if horiz else title_h)
    cross_cap = (H if horiz else W) - 2 * margin - (title_h if horiz else 0) - reserve
    prim_origin = margin if horiz else margin + title_h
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
            H = max_cross + 2 * margin + title_h + reserve
        else:
            W = max_cross + 2 * margin + reserve
    slack = max(0.0, prim_cap - total_depth)
    gap_eff = lane_gap + (slack / (L - 1) if L > 1 else 0.0)
    gap_eff = min(gap_eff, 220.0)
    used = sum(layer_depths) + gap_eff * (L - 1)
    cursor = prim_origin + (prim_cap - used) / 2.0
    boxes = []
    for li, lst in enumerate(layer_list):
        d = layer_depths[li]
        c = layer_cross[li]
        cc = (margin + title_h if horiz else margin) + (cross_cap - c) / 2.0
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
            is_dummy = nid.startswith("~w")
            box = {"id": nid, "label": "" if is_dummy else labels[nid], "lines": lines,
                   "x": round(x, 1), "y": round(y, 1), "w": bw, "h": bh, "layer": li}
            if is_dummy:
                box["dummy"] = True
            boxes.append(box)
        cursor += d + gap_eff
    doc = {"orientation": orientation, "canvas": {"width": int(round(W)), "height": int(round(H))},
           "flows": "horizontal" if horiz else "vertical", "title": title,
           "margin": margin, "title_band": title_h, "canvas_expanded": expanded,
           "lane_reserve": reserve,
           "nodes": boxes,
           "layers": [[nid for nid in lst if not nid.startswith("~w")] for lst in layer_list],
           "waypoints": [{"id": did, "relation_index": k[0], "layer": k[1]} for k, did in sorted(wp.items())],
           "reversed_for_cycles": removed}
    doc["_wp"] = wp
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
        doc["lane_reserve"] = round(doc["lane_reserve"] * f, 1)
        doc["canvas"] = {"width": int(width), "height": int(height)}
        doc["scaled_to_target"] = round(f, 4)
    return doc
