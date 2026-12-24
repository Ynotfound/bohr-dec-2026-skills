"""reading-kg query engine: run structured queries over an exported graph.

Query specs are dicts: {"id", "ask", "type", "params"}. Results carry status,
result, evidence (paper metadata resolved per source_id) and undetermined items
instead of forcing an answer when the graph cannot support one.
"""
from __future__ import annotations

import re
from collections import deque

from kgcorpus import identity_name

STATUSES = {"answered", "no_result", "ambiguous_ref", "error"}


class GraphView:
    """Lookup helper around a graph dict (nodes, edges, sources, open questions)."""

    def __init__(self, graph):
        self.graph = graph if isinstance(graph, dict) else {}
        self.nodes = {n["id"]: n for n in self.graph.get("nodes", [])}
        self.edges = {e["id"]: e for e in self.graph.get("edges", [])}
        self.source_meta = {s["source_id"]: s for s in self.graph.get("sources", [])}
        self.by_name = {}
        for n in self.graph.get("nodes", []):
            for name in [n.get("name", "")] + list(n.get("aliases") or []):
                ident = identity_name(name)
                if ident and n["id"] not in self.by_name.get(ident, []):
                    self.by_name.setdefault(ident, []).append(n["id"])
        for ident in self.by_name:
            self.by_name[ident].sort()

    def resolve_node(self, ref, source_id=None):
        if not isinstance(ref, str) or not ref.strip():
            return "missing", []
        r = ref.strip()
        if r in self.nodes:
            return "ok", [r]
        ids = list(self.by_name.get(identity_name(r), []))
        if source_id:
            ids = [i for i in ids if source_id in (self.nodes[i].get("sources") or [])]
        if len(ids) == 1:
            return "ok", ids
        if len(ids) > 1:
            return "ambiguous", ids
        return "missing", []

    def resolve_edge(self, ref):
        if not isinstance(ref, str) or not ref.strip():
            return "missing", []
        r = ref.strip()
        if r in self.edges:
            return "ok", [r]
        matches = []
        for e in self.graph.get("edges", []):
            if r in [e.get("claim_id")] + list(e.get("claim_ids") or []):
                matches.append(e["id"])
        matches = sorted(set(matches))
        if len(matches) == 1:
            return "ok", matches
        if len(matches) > 1:
            return "ambiguous", matches
        return "missing", []

    def brief(self, nid):
        n = self.nodes[nid]
        return {"node": n["id"], "name": n["name"], "type": n["type"], "aliases": n.get("aliases", []), "sources": n.get("sources", [])}

    def node_payload(self, nid):
        n = self.nodes[nid]
        return {"node": n["id"], "name": n["name"], "type": n["type"], "aliases": n.get("aliases", []), "sources": n.get("sources", []), "mentions": n.get("mentions", [])}

    def ev_from_dict(self, item):
        if not isinstance(item, dict):
            return None
        sid = item.get("source_id")
        meta = self.source_meta.get(sid, {})
        return {"source_id": sid, "doi": meta.get("doi", ""), "title": meta.get("title", ""), "paragraph_id": item.get("paragraph_id"), "quote": item.get("quote"), "char_start": item.get("char_start"), "char_end": item.get("char_end")}

    def ev_from_edge(self, edge):
        ev = self.ev_from_dict(edge)
        if ev:
            ev["edge"] = edge["id"]
        return ev

    def ev_from_mention(self, mention, node_id=None):
        ev = self.ev_from_dict(mention)
        if ev and node_id:
            ev["node"] = node_id
        return ev

    def related_not_established(self, node_ids):
        out = []
        for item in self.graph.get("not_established", []):
            if item.get("a") in node_ids or item.get("b") in node_ids:
                out.append({k: item.get(k) for k in ("id", "a", "a_name", "b", "b_name", "reason", "source_id", "paragraph_id") if k in item})
        return out

    def related_conflicts(self, node_ids):
        ids = set(node_ids)
        out = []
        for item in self.graph.get("non_merges", []):
            refs = set(item.get("node_ids") or []) | {item.get("a"), item.get("b")}
            if refs & ids:
                out.append({k: item.get(k) for k in ("id", "kind", "a", "a_name", "b", "b_name", "node_ids", "reason", "automatic") if k in item})
        return out


def _ref_failure(view, out, st, ref, ids, kind="node"):
    if st == "ambiguous":
        out["status"] = "ambiguous_ref"
        out["result"] = {"ref": ref, "candidates": [view.brief(i) if kind == "node" else {"edge": i, "type": view.edges[i].get("type")} for i in ids]}
        out["undetermined"].append({"kind": "ambiguous_ref", "ref": ref, "candidates": ids, "reason": "reference matches several records; narrow it by node id or source_id"})
    else:
        out["status"] = "no_result"
        out["result"] = {"ref": ref, "candidates": []}
        out["notes"].append("reference not found in graph: %s" % ref)


def h_node(view, params, out):
    ref = params.get("node") or params.get("name")
    wanted_type = str(params.get("type") or "").lower()
    source_id = params.get("source_id")
    if ref is not None:
        st, ids = view.resolve_node(ref, source_id)
        if st != "ok":
            _ref_failure(view, out, st, ref, ids)
            return
        nodes = [view.nodes[i] for i in ids]
    else:
        nodes = list(view.graph.get("nodes", []))
    if wanted_type:
        nodes = [n for n in nodes if n.get("type") == wanted_type]
    if source_id:
        nodes = [n for n in nodes if source_id in n.get("sources", [])]
    nodes.sort(key=lambda n: n["id"])
    out["result"] = {"matches": [view.node_payload(n["id"]) for n in nodes]}
    for n in nodes:
        for m in n.get("mentions", []):
            out["evidence"].append(view.ev_from_mention(m, n["id"]))
    if not nodes:
        out["status"] = "no_result"


def h_neighbors(view, params, out):
    ref = params.get("node")
    direction = str(params.get("direction") or "both").lower()
    rtypes = [str(t).upper() for t in (params.get("relation_types") or [])]
    source_id = params.get("source_id")
    st, ids = view.resolve_node(ref, source_id)
    if st != "ok":
        _ref_failure(view, out, st, ref, ids)
        return
    nid = ids[0]
    rows = []
    for e in view.graph.get("edges", []):
        if e.get("subject") == nid and direction in ("out", "both"):
            d = "out"
            other = e.get("object")
        elif e.get("object") == nid and direction in ("in", "both"):
            d = "in"
            other = e.get("subject")
        else:
            continue
        if rtypes and str(e.get("type", "")).upper() not in rtypes:
            continue
        if other not in view.nodes:
            continue
        rows.append({"edge": e["id"], "type": e["type"], "direction": d, "neighbor": other, "neighbor_name": view.nodes[other]["name"], "neighbor_type": view.nodes[other]["type"], "source_id": e.get("source_id"), "paragraph_id": e.get("paragraph_id"), "quote": e.get("quote"), "strength": e.get("strength"), "attribution": e.get("attribution"), "condition": e.get("condition"), "flags": e.get("flags", [])})
        out["evidence"].append(view.ev_from_edge(e))
    rows.sort(key=lambda r: r["edge"])
    out["result"] = {"node": nid, "node_name": view.nodes[nid]["name"], "edges": rows}
    out["undetermined"] = view.related_not_established({nid})
    if not rows:
        out["status"] = "no_result"
        out["notes"].append("node exists but has no matching edges")


def h_path(view, params, out):
    try:
        max_hops = int(params.get("max_hops") or 3)
    except (TypeError, ValueError):
        max_hops = 3
    if not 1 <= max_hops <= 6:
        out["status"] = "error"
        out["notes"].append("max_hops must be between 1 and 6")
        return
    st1, ids1 = view.resolve_node(params.get("from"))
    if st1 != "ok":
        _ref_failure(view, out, st1, params.get("from"), ids1)
        return
    st2, ids2 = view.resolve_node(params.get("to"))
    if st2 != "ok":
        _ref_failure(view, out, st2, params.get("to"), ids2)
        return
    start, goal = ids1[0], ids2[0]
    rtypes = [str(t).upper() for t in (params.get("relation_types") or [])]
    directed = bool(params.get("directed", False))
    if start == goal:
        out["result"] = {"found": True, "hops": 0, "paths": [{"nodes": [start], "edges": []}]}
        return
    adj = {}
    for e in view.graph.get("edges", []):
        if rtypes and str(e.get("type", "")).upper() not in rtypes:
            continue
        adj.setdefault(e.get("subject"), []).append((e["id"], e.get("object"), "forward"))
        if not directed:
            adj.setdefault(e.get("object"), []).append((e["id"], e.get("subject"), "reverse"))
    for k in adj:
        adj[k].sort()
    dist = {start: 0}
    preds = {}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        if dist[cur] >= max_hops:
            continue
        for eid, nxt, orient in adj.get(cur, []):
            if nxt not in dist:
                dist[nxt] = dist[cur] + 1
                preds.setdefault(nxt, []).append((cur, eid, orient))
                queue.append(nxt)
            elif dist[nxt] == dist[cur] + 1:
                preds.setdefault(nxt, []).append((cur, eid, orient))
    if goal not in dist:
        out["status"] = "no_result"
        out["result"] = {"found": False, "paths": []}
        out["undetermined"] = view.related_not_established({start, goal})
        out["notes"].append("no path within max_hops")
        return
    paths = []

    def walk(node, acc_nodes, acc_edges, acc_orient):
        if len(paths) >= 20:
            return
        if node == start:
            paths.append((list(reversed(acc_nodes)), list(reversed(acc_edges)), list(reversed(acc_orient))))
            return
        for prev, eid, orient in sorted(preds.get(node, [])):
            walk(prev, acc_nodes + [prev], acc_edges + [eid], acc_orient + [orient])

    walk(goal, [goal], [], [])
    paths.sort(key=lambda p: (len(p[1]), p[1]))
    rows = []
    for nodes_seq, edges_seq, orient_seq in paths[:10]:
        edge_rows = []
        for eid, orient in zip(edges_seq, orient_seq):
            e = view.edges[eid]
            edge_rows.append({"edge": eid, "type": e.get("type"), "subject": e.get("subject"), "object": e.get("object"), "traversal": orient, "source_id": e.get("source_id"), "paragraph_id": e.get("paragraph_id"), "quote": e.get("quote")})
            out["evidence"].append(view.ev_from_edge(e))
        rows.append({"nodes": nodes_seq, "edges": edge_rows})
    out["result"] = {"found": True, "hops": len(paths[0][1]), "paths": rows}


def h_search(view, params, out):
    text = str(params.get("text") or "")
    terms = params.get("terms") or [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]+", text) if len(t) >= 2]
    if not terms:
        out["status"] = "error"
        out["notes"].append("search requires text or terms")
        return
    low_terms = [str(t).casefold() for t in terms]
    mode = str(params.get("match") or "all").lower()
    if mode not in ("all", "any"):
        mode = "all"
    raw_types = params.get("types") or ["node", "edge"]
    if isinstance(raw_types, str):
        raw_types = ["node", "edge"] if raw_types.lower() in ("both", "all") else [raw_types]
    types = {str(t).lower() for t in raw_types}
    rtypes = [str(t).upper() for t in (params.get("relation_types") or [])]

    def hit(hay):
        hay = hay.casefold()
        checks = [t in hay for t in low_terms]
        return all(checks) if mode == "all" else any(checks)

    nodes, edges = [], []
    if "node" in types:
        for n in view.graph.get("nodes", []):
            hay = " ".join([n.get("name", "")] + list(n.get("aliases") or []))
            if hit(hay):
                nodes.append(view.brief(n["id"]))
                for m in n.get("mentions", []):
                    out["evidence"].append(view.ev_from_mention(m, n["id"]))
    if "edge" in types:
        for e in view.graph.get("edges", []):
            if rtypes and str(e.get("type", "")).upper() not in rtypes:
                continue
            hay = " ".join([str(e.get("type") or ""), str(e.get("quote") or ""), str(e.get("condition") or "")])
            if hit(hay):
                edges.append({"edge": e["id"], "type": e.get("type"), "subject": e.get("subject"), "object": e.get("object"), "subject_name": e.get("subject_name"), "object_name": e.get("object_name"), "source_id": e.get("source_id"), "paragraph_id": e.get("paragraph_id"), "quote": e.get("quote"), "condition": e.get("condition"), "attribution": e.get("attribution"), "strength": e.get("strength")})
                out["evidence"].append(view.ev_from_edge(e))
    nodes.sort(key=lambda x: x["node"])
    edges.sort(key=lambda x: x["edge"])
    out["result"] = {"terms": terms, "match": mode, "nodes": nodes, "edges": edges}
    if not nodes and not edges:
        out["status"] = "no_result"


def h_cross_paper(view, params, out):
    ref = params.get("name") or params.get("node")
    st, ids = view.resolve_node(ref, params.get("source_id"))
    if st == "missing":
        out["status"] = "no_result"
        out["result"] = {"matched_nodes": []}
        out["notes"].append("reference not found in graph: %s" % ref)
        return
    cands = []
    for nid in ids:
        n = view.nodes[nid]
        per = []
        for sid in n.get("sources", []):
            meta = view.source_meta.get(sid, {})
            per.append({
                "source_id": sid,
                "doi": meta.get("doi", ""),
                "title": meta.get("title", ""),
                "mentions": [m for m in n.get("mentions", []) if m.get("source_id") == sid],
                "edge_ids": [e["id"] for e in view.graph.get("edges", []) if e.get("source_id") == sid and nid in (e.get("subject"), e.get("object"))],
            })
        works = sorted({(view.source_meta.get(s, {}).get("doi") or s) for s in n.get("sources", [])})
        cands.append({"node": nid, "name": n["name"], "type": n["type"], "aliases": n.get("aliases", []), "sources": per, "distinct_works": works, "cross_paper": len(works) > 1})
        for m in n.get("mentions", []):
            out["evidence"].append(view.ev_from_mention(m, nid))
        out["undetermined"].extend(view.related_conflicts([nid]))
    if len(ids) > 1:
        out["status"] = "ambiguous_ref"
        out["undetermined"].insert(0, {"kind": "ambiguous_name_across_nodes", "name": ref, "candidates": ids, "reason": "same name or alias maps to distinct nodes; they are not merged without explicit evidence"})
    out["result"] = {"matched_nodes": cands}


def h_evidence(view, params, out):
    ref = params.get("edge") or params.get("id") or params.get("node")
    kind = str(params.get("kind") or "").lower()
    if ref is None:
        out["status"] = "error"
        out["notes"].append("evidence query requires edge or node")
        return
    is_edge = kind == "edge" or (kind != "node" and (ref in view.edges or view.resolve_edge(ref)[0] != "missing"))
    if is_edge:
        st, ids = view.resolve_edge(ref)
        if st != "ok":
            _ref_failure(view, out, st, ref, ids, kind="edge")
            return
        e = view.edges[ids[0]]
        out["result"] = {"kind": "edge", "record": dict(e)}
        out["evidence"].append(view.ev_from_edge(e))
        cond_ev = e.get("condition_evidence")
        if isinstance(cond_ev, dict) and cond_ev.get("quote"):
            out["evidence"].append(view.ev_from_dict(cond_ev))
        return
    st, ids = view.resolve_node(ref, params.get("source_id"))
    if st != "ok":
        _ref_failure(view, out, st, ref, ids)
        return
    n = view.nodes[ids[0]]
    out["result"] = {"kind": "node", "record": dict(n)}
    for m in n.get("mentions", []):
        out["evidence"].append(view.ev_from_mention(m, ids[0]))


def h_conflicts(view, params, out):
    out["result"] = {
        "non_merges": view.graph.get("non_merges", []),
        "refused_merges": view.graph.get("refused_merges", []),
        "pending_merges": view.graph.get("pending_merges", []),
        "acronym_conflicts": view.graph.get("acronym_conflicts", []),
        "source_conflicts": view.graph.get("source_conflicts", []),
    }
    seen = set()

    def _add(ev):
        if not isinstance(ev, dict) or not ev.get("quote"):
            return
        key = (ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"))
        if key in seen:
            return
        seen.add(key)
        out["evidence"].append(view.ev_from_dict(ev))

    for item in out["result"]["non_merges"]:
        if not isinstance(item, dict):
            continue
        _add(item.get("evidence"))
        for exp in item.get("expansions") or []:
            _add(exp)
    for ac in out["result"]["acronym_conflicts"]:
        if isinstance(ac, dict):
            for exp in ac.get("expansions") or []:
                _add(exp)
    for cf in out["result"]["source_conflicts"]:
        if isinstance(cf, dict):
            for st in cf.get("statements") or []:
                _add(st)
    if not any(out["result"].values()):
        out["status"] = "no_result"


def h_undetermined(view, params, out):
    out["result"] = {
        "not_established": view.graph.get("not_established", []),
        "pending_merges": view.graph.get("pending_merges", []),
        "cross_paper_candidates": view.graph.get("cross_paper_candidates", []),
    }
    for item in out["result"]["not_established"]:
        if item.get("quote"):
            out["evidence"].append(view.ev_from_dict(item))
    if not any(out["result"].values()):
        out["status"] = "no_result"


def h_sources(view, params, out):
    rows = []
    for s in view.graph.get("sources", []):
        sid = s["source_id"]
        row = dict(s)
        row["nodes"] = sum(1 for n in view.graph.get("nodes", []) if sid in (n.get("sources") or []))
        row["edges"] = sum(1 for e in view.graph.get("edges", []) if e.get("source_id") == sid)
        rows.append(row)
    out["result"] = {"sources": rows}
    if not rows:
        out["status"] = "no_result"


HANDLERS = {
    "node": h_node,
    "neighbors": h_neighbors,
    "path": h_path,
    "search": h_search,
    "cross_paper": h_cross_paper,
    "evidence": h_evidence,
    "conflicts": h_conflicts,
    "undetermined": h_undetermined,
    "sources": h_sources,
}


def _dedupe_evidence(items):
    seen = set()
    out = []
    for ev in items:
        if not ev:
            continue
        key = (ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"), ev.get("char_start"), ev.get("char_end"))
        if key in seen:
            continue
        seen.add(key)
        out.append(ev)
    return out


def run_query(graph_or_view, spec):
    view = graph_or_view if isinstance(graph_or_view, GraphView) else GraphView(graph_or_view)
    spec = spec if isinstance(spec, dict) else {}
    qtype = str(spec.get("type") or "")
    params = spec.get("params") if isinstance(spec.get("params"), dict) else {}
    out = {"status": "answered", "result": {}, "evidence": [], "undetermined": [], "notes": []}
    handler = HANDLERS.get(qtype)
    if handler is None:
        out["status"] = "error"
        out["notes"].append("unknown query type: %s" % (qtype or "<empty>"))
    else:
        try:
            handler(view, params, out)
        except Exception as exc:
            out["status"] = "error"
            out["notes"].append("query failed: %s: %s" % (type(exc).__name__, str(exc)[:120]))
    out["evidence"] = _dedupe_evidence(out["evidence"])
    return {
        "id": str(spec.get("id") or ""),
        "ask": str(spec.get("ask") or ""),
        "type": qtype,
        "params": params,
        "status": out["status"] if out["status"] in STATUSES else "error",
        "result": out["result"],
        "evidence": out["evidence"],
        "undetermined": out["undetermined"],
        "notes": out["notes"],
    }


def run_queries(graph, specs):
    view = GraphView(graph)
    results = []
    seen = set()
    for spec in specs or []:
        res = run_query(view, spec)
        if not res["id"] or res["id"] in seen:
            res["id"] = "Q%d" % (len(results) + 1)
        seen.add(res["id"])
        if not res["ask"]:
            res["notes"].append("missing ask text")
        results.append(res)
    return results
