"""Naive baseline builder and gold-based scoring for reading-kg (stdlib only)."""
from __future__ import annotations

import json
from pathlib import Path

try:
    from . import kgbind, kgbuild, kgcorpus, kgquery
except ImportError:  # CLI use: scripts directory on sys.path
    import kgbind
    import kgbuild
    import kgcorpus
    import kgquery

NAIVE_SCHEMA = "reading-kg-naive/1"


def _resolve_naive(ref, key_to_node, ident_index):
    r = kgcorpus.clean_text(ref)
    if r in key_to_node:
        return key_to_node[r]
    ids = ident_index.get(kgcorpus.identity_name(r), [])
    return ids[0] if len(ids) == 1 else None


def naive_build(corpus, claims):
    """Baseline: no quote verification, global casefold name merge, all claim edges accepted, co-occurrence edges."""
    claims = claims if isinstance(claims, dict) else {}
    key_to_node = {}
    ident_index = {}
    naive_nodes = []
    key_to_group = {}
    for i, raw in enumerate(claims.get("nodes") or []):
        if not isinstance(raw, dict):
            continue
        key = kgcorpus.clean_text(raw.get("key") or raw.get("id") or "node[%d]" % i)
        name = kgcorpus.clean_text(raw.get("name") or "")
        ident = kgcorpus.identity_name(name)
        if not ident:
            continue
        ntype = kgcorpus.clean_text(raw.get("type") or "entity").lower() or "entity"
        node = key_to_group.get(ident)
        if node is None:
            node = {"id": "N%03d" % (len(naive_nodes) + 1), "name": name, "type": ntype, "aliases": [], "sources": [], "member_keys": [], "mentions": [], "degree": 0}
            naive_nodes.append(node)
            key_to_group[ident] = node
            ident_index.setdefault(ident, []).append(node["id"])
        elif name != node["name"] and name not in node["aliases"]:
            node["aliases"].append(name)
        if key not in node["member_keys"]:
            node["member_keys"].append(key)
        key_to_node[key] = node["id"]
        sid = raw.get("source_id")
        if sid and sid not in node["sources"]:
            node["sources"].append(sid)
        node["mentions"].append({"claim_key": key, "name_as_written": name, "source_id": sid, "paragraph_id": raw.get("paragraph_id"), "quote": raw.get("quote") or "", "char_start": None, "char_end": None, "match": "unchecked", "grounding": "unchecked"})
    node_by_id = {n["id"]: n for n in naive_nodes}
    for node in naive_nodes:
        for nm in [node["name"]] + node["aliases"]:
            ident = kgcorpus.identity_name(nm)
            if ident and node["id"] not in ident_index.setdefault(ident, []):
                ident_index[ident].append(node["id"])
        node["sources"] = sorted(node["sources"])

    edges = []
    claim_to_edge = {}
    for i, raw in enumerate(claims.get("relations") or []):
        if not isinstance(raw, dict):
            continue
        s = _resolve_naive(raw.get("source"), key_to_node, ident_index)
        t = _resolve_naive(raw.get("target"), key_to_node, ident_index)
        if not s or not t:
            continue
        eid = "E%03d" % (len(edges) + 1)
        rid = kgcorpus.clean_text(raw.get("id") or ("r[%d]" % i))
        edges.append({"id": eid, "type": kgcorpus.clean_text(raw.get("type") or "RELATED").upper(), "subject": s, "object": t, "subject_name": node_by_id[s]["name"], "object_name": node_by_id[t]["name"], "source_id": kgcorpus.clean_text(raw.get("source_id")), "paragraph_id": kgcorpus.clean_text(raw.get("paragraph_id")), "quote": raw.get("quote") or "", "char_start": None, "char_end": None, "match": "unchecked", "claim_id": rid, "claim_ids": [rid], "attribution": kgcorpus.clean_text(raw.get("attribution") or "author").lower(), "strength": "unchecked", "condition": kgcorpus.clean_text(raw.get("condition") or "") or None, "condition_evidence": None, "flags": [], "notes": "accepted without verification (naive baseline)"})
        claim_to_edge[rid] = eid
    n_claim_edges = len(edges)

    surfaces = []
    for node in naive_nodes:
        for nm in [node["name"]] + node["aliases"]:
            low = nm.casefold().strip()
            if len(low) >= 2:
                surfaces.append((low, node["id"]))
    for p in corpus.get("paragraphs", []):
        text = p.get("text") or ""
        low = text.casefold()
        present = sorted({nid for surf, nid in surfaces if surf in low})
        for x in range(len(present)):
            for y in range(x + 1, len(present)):
                a, b = present[x], present[y]
                edges.append({"id": "E%03d" % (len(edges) + 1), "type": "RELATED", "subject": a, "object": b, "subject_name": node_by_id[a]["name"], "object_name": node_by_id[b]["name"], "source_id": p.get("source_id"), "paragraph_id": p.get("paragraph_id"), "quote": text, "char_start": None, "char_end": None, "match": "unchecked", "claim_id": "cooccurrence", "claim_ids": ["cooccurrence"], "attribution": "inferred", "strength": "cooccurrence", "condition": None, "condition_evidence": None, "flags": ["cooccurrence"], "notes": "same-paragraph co-occurrence (naive baseline)"})
    n_cooc = len(edges) - n_claim_edges
    for e in edges:
        for nid in (e["subject"], e["object"]):
            node_by_id[nid]["degree"] += 1

    not_est = []
    for i, raw in enumerate(claims.get("not_established") or []):
        if not isinstance(raw, dict):
            continue
        a = _resolve_naive(raw.get("a"), key_to_node, ident_index) or kgcorpus.clean_text(raw.get("a"))
        b = _resolve_naive(raw.get("b"), key_to_node, ident_index) or kgcorpus.clean_text(raw.get("b"))
        not_est.append({"id": kgcorpus.clean_text(raw.get("id") or ("NE%d" % (i + 1))), "a": a, "a_name": node_by_id[a]["name"] if a in node_by_id else a, "b": b, "b_name": node_by_id[b]["name"] if b in node_by_id else b, "reason": kgcorpus.clean_text(raw.get("reason") or "relation not established by the cited text"), "source_id": kgcorpus.clean_text(raw.get("source_id")), "paragraph_id": kgcorpus.clean_text(raw.get("paragraph_id")), "quote": raw.get("quote") or "", "evidence_status": "unchecked"})

    merges = []
    for node in naive_nodes:
        if len(node["member_keys"]) > 1:
            merges.append({"id": "NM%03d" % (len(merges) + 1), "members": list(node["member_keys"]), "node_ids": [node["id"]], "basis_kind": "name_similarity_global", "automatic": True, "note": "shared surface form merged globally across sources without evidence (naive baseline)"})

    graph = {
        "schema": NAIVE_SCHEMA,
        "topic": kgcorpus.clean_text(claims.get("topic") or ""),
        "corpus_digest": corpus.get("stats", {}).get("digest", ""),
        "entity_types": sorted({n["type"] for n in naive_nodes}),
        "relation_types": sorted({e["type"] for e in edges}),
        "sources": [dict(s) for s in corpus.get("sources", [])],
        "nodes": naive_nodes,
        "edges": edges,
        "merges": merges,
        "non_merges": [],
        "refused_merges": [],
        "pending_merges": [],
        "acronym_conflicts": [],
        "cross_paper_candidates": [],
        "not_established": not_est,
        "rejected": [],
        "uncertainty": ["naive baseline: no quote verification, no merge guards, no attribution checks, co-occurrence edges are inferred"],
        "queries": [],
        "stats": {"sources": len(corpus.get("sources", [])), "paragraphs": len(corpus.get("paragraphs", [])), "node_claims": len(claims.get("nodes") or []), "relation_claims": len(claims.get("relations") or []), "nodes": len(naive_nodes), "mentions": sum(len(n["mentions"]) for n in naive_nodes), "edges": len(edges), "claim_edges": n_claim_edges, "cooccurrence_edges": n_cooc, "merges_applied": len(merges), "naive": True},
    }
    specs = kgbuild.compile_query_specs(claims.get("queries") or [], key_to_node, claim_to_edge)
    graph["queries"] = kgquery.run_queries(graph, specs)
    graph["stats"]["queries"] = len(graph["queries"])
    return graph


def query_facts(q, node_to_gold):
    """Translate one executed query into gold-normalised fact strings."""
    facts = set()
    qtype = q.get("type")
    res = q.get("result") or {}
    if qtype == "neighbors":
        ng = node_to_gold.get(res.get("node"))
        for row in res.get("edges", []):
            og = node_to_gold.get(row.get("neighbor"))
            a, b = (ng, og) if row.get("direction") == "out" else (og, ng)
            facts.add("edge:%s|%s|%s" % (a or "?", str(row.get("type") or "").upper(), b or "?"))
    elif qtype == "search":
        for row in res.get("nodes", []):
            facts.add("node:%s" % (node_to_gold.get(row.get("node")) or row.get("node")))
        for row in res.get("edges", []):
            a = node_to_gold.get(row.get("subject"))
            b = node_to_gold.get(row.get("object"))
            facts.add("edge:%s|%s|%s" % (a or "?", str(row.get("type") or "").upper(), b or "?"))
    elif qtype == "cross_paper":
        for cand in res.get("matched_nodes", []):
            g = node_to_gold.get(cand.get("node")) or cand.get("node")
            for src in cand.get("sources", []):
                facts.add("node:%s@%s" % (g, src.get("source_id")))
    elif qtype == "undetermined":
        for item in res.get("not_established", []):
            a = node_to_gold.get(item.get("a")) or item.get("a") or "?"
            b = node_to_gold.get(item.get("b")) or item.get("b") or "?"
            facts.add("ne:%s|%s" % tuple(sorted([a, b])))
        for item in res.get("pending_merges", []):
            facts.add("pm:%s" % item.get("id"))
        for item in res.get("cross_paper_candidates", []):
            facts.add("cpc:%s" % item.get("name"))
    elif qtype == "evidence":
        rec = res.get("record") or {}
        if res.get("kind") == "edge":
            a = node_to_gold.get(rec.get("subject")) or rec.get("subject") or "?"
            b = node_to_gold.get(rec.get("object")) or rec.get("object") or "?"
            base = "edge:%s|%s|%s" % (a, str(rec.get("type") or "").upper(), b)
            facts.add(base)
            facts.add("%s@%s:%s" % (base, rec.get("source_id"), rec.get("paragraph_id")))
            ce = rec.get("condition_evidence")
            if isinstance(ce, dict) and ce.get("quote"):
                facts.add("cond:%s@%s:%s" % (base, ce.get("source_id"), ce.get("paragraph_id")))
        else:
            g = node_to_gold.get(rec.get("id")) or rec.get("id")
            facts.add("node:%s" % g)
            for m in rec.get("mentions", []):
                facts.add("node:%s@%s:%s" % (g, m.get("source_id"), m.get("paragraph_id")))
    elif qtype == "path":
        for path in res.get("paths", []):
            facts.add("path:" + "->".join(node_to_gold.get(n) or n for n in path.get("nodes", [])))
    elif qtype == "node":
        for n in res.get("matches", []):
            g = node_to_gold.get(n.get("node")) or n.get("node")
            facts.add("node:%s" % g)
            for s in n.get("sources", []):
                facts.add("node:%s@%s" % (g, s))
    elif qtype == "sources":
        for s in res.get("sources", []):
            facts.add("source:%s" % s.get("source_id"))
    return facts


def _ident_set(names):
    out = set()
    for name in names:
        ident = kgcorpus.identity_name(name)
        if ident:
            out.add(ident)
    return out


def _f1(p, r):
    return round(2 * p * r / (p + r), 4) if (p + r) else 0.0


def score_graph(graph, gold, corpus=None):
    """Compare a graph against gold entities, relations and per-query fact expectations."""
    entities = [g for g in (gold.get("entities") or []) if isinstance(g, dict) and g.get("id")]
    order = {g["id"]: i for i, g in enumerate(entities)}
    by_id = {g["id"]: g for g in entities}
    gold_idents = {g["id"]: _ident_set([g.get("name", "")] + list(g.get("aliases") or [])) for g in entities}
    nodes = list(graph.get("nodes") or [])
    node_to_gold = {}
    gold_to_nodes = {}
    wrong_merges = 0
    spurious_nodes = 0
    for n in nodes:
        idents = _ident_set([n.get("name", "")] + list(n.get("aliases") or []))
        matches = [g["id"] for g in entities if idents & gold_idents[g["id"]]]
        if not matches:
            node_to_gold[n["id"]] = None
            spurious_nodes += 1
            continue
        srcs = set(n.get("sources") or [])
        node_name = kgcorpus.identity_name(n.get("name", ""))
        matches.sort(key=lambda gid: (-len(set(by_id[gid].get("sources") or []) & srcs), 0 if node_name in gold_idents[gid] else 1, order[gid]))
        primary = matches[0]
        node_to_gold[n["id"]] = primary
        gold_to_nodes.setdefault(primary, []).append(n["id"])
        # A wrong merge is a node whose evidence spans sources beyond the gold object it maps to
        # (shared names alone are not counted; same-name gold objects are disambiguated by source).
        allowed = set(by_id[primary].get("sources") or [])
        if allowed and not srcs.issubset(allowed):
            wrong_merges += 1
    n_nodes = len(nodes)
    matched_nodes = sum(1 for v in node_to_gold.values() if v)
    covered = len(gold_to_nodes)
    duplicate_nodes = sum(len(v) - 1 for v in gold_to_nodes.values())
    entity_precision = matched_nodes / n_nodes if n_nodes else 0.0
    entity_recall = covered / len(entities) if entities else 0.0

    gold_rels = [r for r in (gold.get("relations") or []) if isinstance(r, dict)]
    view = kgbind.CorpusView(corpus) if corpus else None
    para_text = {}
    if corpus:
        for p in corpus.get("paragraphs", []):
            para_text[(p.get("source_id"), p.get("paragraph_id"))] = kgcorpus.clean_text(p.get("text") or "")
    edges = list(graph.get("edges") or [])
    covered_rels = set()
    correct = 0
    wrong_source = 0
    grounded_all = 0
    correct_grounded = 0
    full_para_quotes = 0
    for e in edges:
        sid, pid, quote = e.get("source_id"), e.get("paragraph_id"), e.get("quote") or ""
        if view is not None:
            loc = kgbind.locate_quote(view, sid, pid, quote)
            grounded = loc["status"] == "verified" and loc["source_id"] == sid and loc["paragraph_id"] == pid
        else:
            grounded = e.get("match") in ("exact", "normalized") and isinstance(e.get("char_start"), int)
        if grounded:
            grounded_all += 1
        if quote and (sid, pid) in para_text and kgcorpus.clean_text(quote) == para_text[(sid, pid)]:
            full_para_quotes += 1
        a = node_to_gold.get(e.get("subject"))
        b = node_to_gold.get(e.get("object"))
        if not a or not b:
            continue
        etype = str(e.get("type") or "").upper()
        cand_idx = [i for i, r in enumerate(gold_rels) if str(r.get("type") or "").upper() == etype and r.get("subject") == a and r.get("object") == b]
        if not cand_idx:
            continue
        good_idx = [i for i in cand_idx if not gold_rels[i].get("sources") or sid in gold_rels[i]["sources"]]
        if not good_idx:
            wrong_source += 1
            continue
        correct += 1
        covered_rels.update(good_idx)
        if grounded:
            correct_grounded += 1
    n_edges = len(edges)
    rel_precision = correct / n_edges if n_edges else 0.0
    rel_recall = len(covered_rels) / len(gold_rels) if gold_rels else 0.0

    q_scores = {}
    for q in graph.get("queries") or []:
        qid = q.get("id")
        expected = (gold.get("queries") or {}).get(qid) or {}
        exp_facts = set(expected.get("facts") or [])
        actual = query_facts(q, node_to_gold)
        hit = exp_facts & actual
        qp = len(hit) / len(actual) if actual else (1.0 if not exp_facts else 0.0)
        qr = len(hit) / len(exp_facts) if exp_facts else 1.0
        q_scores[qid] = {"status": q.get("status"), "expected_status": expected.get("status"), "status_match": (expected.get("status") is None or expected.get("status") == q.get("status")), "facts": sorted(actual), "expected_facts": sorted(exp_facts), "missing": sorted(exp_facts - actual), "extra": sorted(actual - exp_facts), "precision": round(qp, 4), "recall": round(qr, 4)}
    q_status = sum(1 for v in q_scores.values() if v["status_match"])
    q_prec = round(sum(v["precision"] for v in q_scores.values()) / len(q_scores), 4) if q_scores else 0.0
    q_rec = round(sum(v["recall"] for v in q_scores.values()) / len(q_scores), 4) if q_scores else 0.0

    mentions_total = sum(len(n.get("mentions") or []) for n in nodes)
    mentions_grounded = 0
    if view is not None:
        for n in nodes:
            for m in n.get("mentions") or []:
                loc = kgbind.locate_quote(view, m.get("source_id"), m.get("paragraph_id"), m.get("quote") or "")
                if loc["status"] == "verified" and loc["source_id"] == m.get("source_id") and loc["paragraph_id"] == m.get("paragraph_id"):
                    mentions_grounded += 1
    else:
        mentions_grounded = sum(1 for n in nodes for m in n.get("mentions") or [] if m.get("match") in ("exact", "normalized"))

    metrics = {
        "nodes_total": n_nodes, "nodes_matched": matched_nodes, "spurious_nodes": spurious_nodes,
        "gold_entities": len(entities), "gold_entities_covered": covered,
        "duplicate_nodes": duplicate_nodes, "wrong_merges": wrong_merges,
        "entity_precision": round(entity_precision, 4), "entity_recall": round(entity_recall, 4), "entity_f1": _f1(entity_precision, entity_recall),
        "edges_total": n_edges, "edges_correct": correct, "spurious_edges": n_edges - correct, "wrong_source_edges": wrong_source,
        "gold_relations": len(gold_rels), "gold_relations_covered": len(covered_rels),
        "relation_precision": round(rel_precision, 4), "relation_recall": round(rel_recall, 4), "relation_f1": _f1(rel_precision, rel_recall),
        "grounded_edges": grounded_all, "evidence_grounded_rate": round(grounded_all / n_edges, 4) if n_edges else 0.0,
        "correct_edges_grounded_rate": round(correct_grounded / correct, 4) if correct else 0.0,
        "full_paragraph_quotes": full_para_quotes,
        "mentions_total": mentions_total, "mentions_grounded": mentions_grounded,
        "mention_grounded_rate": round(mentions_grounded / mentions_total, 4) if mentions_total else 0.0,
        "queries_total": len(q_scores), "query_status_matches": q_status,
        "query_fact_precision": q_prec, "query_facts_recall": q_rec,
        "node_to_gold": node_to_gold, "covered_gold_entities": sorted(gold_to_nodes), "covered_gold_relations": sorted(covered_rels),
        "queries": q_scores, "gold_query_ids": sorted((gold.get("queries") or {}).keys()),
    }
    return metrics


COMPARE_KEYS = (
    ("entity_precision", "entity precision"),
    ("entity_recall", "entity recall"),
    ("entity_f1", "entity F1"),
    ("duplicate_nodes", "duplicate nodes"),
    ("wrong_merges", "wrong merges"),
    ("spurious_nodes", "spurious nodes"),
    ("relation_precision", "relation precision"),
    ("relation_recall", "relation recall"),
    ("relation_f1", "relation F1"),
    ("spurious_edges", "spurious edges"),
    ("wrong_source_edges", "wrong-source edges"),
    ("evidence_grounded_rate", "evidence grounded rate (all edges)"),
    ("correct_edges_grounded_rate", "grounded rate among correct edges"),
    ("full_paragraph_quotes", "edges quoting a whole paragraph"),
    ("mentions_grounded", "grounded node mentions"),
    ("query_status_matches", "query status matches"),
    ("query_fact_precision", "query fact precision"),
    ("query_facts_recall", "query fact recall"),
)


def compare(pipeline_graph, naive_graph, gold, corpus=None, outdir=None):
    """Score the guarded pipeline and the naive baseline against the same gold set."""
    hp = score_graph(pipeline_graph, gold, corpus)
    hn = score_graph(naive_graph, gold, corpus)
    table = {key: {"label": label, "pipeline": hp.get(key), "naive": hn.get(key)} for key, label in COMPARE_KEYS}
    qids = sorted(set(hp["queries"]) | set(hn["queries"]))
    doc = {
        "schema": "reading-kg-compare/1",
        "note": "Self-made synthetic example with a hand-written gold set; numbers are self-test evidence, not an official score.",
        "table": table,
        "pipeline": {k: v for k, v in hp.items() if k != "node_to_gold"},
        "naive": {k: v for k, v in hn.items() if k != "node_to_gold"},
        "queries": {qid: {"pipeline": hp["queries"].get(qid), "naive": hn["queries"].get(qid)} for qid in qids},
    }
    if outdir:
        out = Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "compare.json").write_text(kgbuild.dumps_json(doc), encoding="utf8", newline="\n")
        (out / "compare.md").write_text(render_compare_md(doc), encoding="utf8", newline="\n")
    return doc


def render_compare_md(doc):
    lines = ["# reading-kg: guarded pipeline vs naive baseline", "", "Self-made synthetic example with a hand-written gold set; these numbers are self-test evidence, not an official score.", "", "| metric | pipeline (reading-kg) | naive baseline |", "| --- | --- | --- |"]
    for key, label in COMPARE_KEYS:
        row = (doc.get("table") or {}).get(key) or {}
        lines.append("| %s | %s | %s |" % (label, row.get("pipeline"), row.get("naive")))
    lines.append("")
    lines.append("## Per-query facts")
    lines.append("")
    for qid in sorted(doc.get("queries") or {}):
        entry = doc["queries"][qid] or {}
        for cond in ("pipeline", "naive"):
            q = entry.get(cond)
            if not q:
                continue
            lines.append("- %s / %s: status=%s (expected %s) precision=%s recall=%s" % (qid, cond, q.get("status"), q.get("expected_status"), q.get("precision"), q.get("recall")))
            if q.get("missing"):
                lines.append("  - missing: %s" % "; ".join(q["missing"]))
            if q.get("extra"):
                extra = q["extra"]
                shown = "; ".join(extra[:8]) + (" ... (+%d)" % (len(extra) - 8) if len(extra) > 8 else "")
                lines.append("  - extra: %s" % shown)
    lines.append("")
    return "\n".join(lines)
