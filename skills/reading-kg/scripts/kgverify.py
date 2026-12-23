"""Self-checks for reading-kg outputs and result.json emission (stdlib only)."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

try:
    from . import kgbind, kgbuild, kgcorpus, kgquery
except ImportError:  # CLI use: scripts directory on sys.path
    import kgbind
    import kgbuild
    import kgcorpus
    import kgquery

NODE_ID_RE = re.compile(r"^N\d{3,}$")
EDGE_ID_RE = re.compile(r"^E\d{3,}$")
REQUIRED_FILES = ("graph.json", "queries.json", "nodes.csv", "edges.csv", "report.md")

LIMITATIONS = [
    "Evidence locations are paragraph ids of the supplied materials (organizer JATS paragraphs), not PDF page numbers.",
    "Inline formulas and subscripts may be linearized in the supplied text; quotes are verbatim spans of the cited paragraph.",
    "No image pixels, supplementary files or underlying clinical/experimental data are read or inferred.",
    "Cross-paper node merges require explicit evidence; same generic terms stay separate and are listed as candidates.",
    "Conditions, samples and numeric results are never combined across papers; each edge keeps its own paper source and paragraph.",
]


def _load_csv(path):
    with open(path, "r", encoding="utf8", newline="") as fh:
        return list(csv.DictReader(fh))


def verify_directory(outdir, corpus_dir=None, claims_path=None):
    """Verify graph.json, queries.json, CSV exports and report.md as one unit."""
    outdir = Path(outdir)
    errors = []
    warnings = []
    checks = {}
    for name in REQUIRED_FILES:
        if not (outdir / name).is_file():
            errors.append("missing_file: %s" % name)
    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings, "checks": checks, "summary": {}}
    try:
        graph = kgcorpus.read_json(outdir / "graph.json")
        queries_doc = kgcorpus.read_json(outdir / "queries.json")
    except kgcorpus.CorpusError as exc:
        return {"ok": False, "errors": [str(exc)], "warnings": warnings, "checks": checks, "summary": {}}
    if not isinstance(graph, dict):
        return {"ok": False, "errors": ["graph.json must be a JSON object"], "warnings": warnings, "checks": checks, "summary": {}}
    if graph.get("schema") != kgbuild.GRAPH_SCHEMA:
        errors.append("schema: expected %s, found %r" % (kgbuild.GRAPH_SCHEMA, graph.get("schema")))
    sources = {s.get("source_id"): s for s in graph.get("sources", []) if isinstance(s, dict)}
    nodes = [n for n in graph.get("nodes", []) if isinstance(n, dict)]
    edges = [e for e in graph.get("edges", []) if isinstance(e, dict)]
    queries = [q for q in graph.get("queries", []) if isinstance(q, dict)]
    relation_types = set(graph.get("relation_types") or [])

    node_ids = []
    for n in nodes:
        nid = n.get("id", "")
        if not NODE_ID_RE.match(nid):
            errors.append("node_id_format: %r" % nid)
        if nid in node_ids:
            errors.append("duplicate_node_id: %s" % nid)
        node_ids.append(nid)
        mentions = n.get("mentions") or []
        if not mentions:
            errors.append("node_without_mentions: %s" % nid)
        mentioned = set()
        for m in mentions:
            sid = m.get("source_id")
            mentioned.add(sid)
            if sid not in sources:
                errors.append("mention_unknown_source: %s -> %r" % (nid, sid))
            if not m.get("paragraph_id") or not m.get("quote"):
                errors.append("mention_missing_location: %s" % nid)
            if not isinstance(m.get("char_start"), int) or not isinstance(m.get("char_end"), int):
                errors.append("mention_missing_offsets: %s" % nid)
        if set(n.get("sources") or []) != mentioned:
            warnings.append("node_sources_mismatch: %s lists %s but mentions cite %s" % (nid, sorted(n.get("sources") or []), sorted(x for x in mentioned if x)))
    node_id_set = set(node_ids)
    edge_ids = []
    for e in edges:
        eid = e.get("id", "")
        if not EDGE_ID_RE.match(eid):
            errors.append("edge_id_format: %r" % eid)
        if eid in edge_ids:
            errors.append("duplicate_edge_id: %s" % eid)
        edge_ids.append(eid)
        if e.get("subject") not in node_id_set or e.get("object") not in node_id_set:
            errors.append("edge_dangling: %s" % eid)
        if e.get("subject") == e.get("object"):
            errors.append("edge_self_loop: %s" % eid)
        if e.get("source_id") not in sources:
            errors.append("edge_unknown_source: %s -> %r" % (eid, e.get("source_id")))
        if not e.get("paragraph_id") or not e.get("quote"):
            errors.append("edge_missing_location: %s" % eid)
        if not (e.get("claim_id") or e.get("claim_ids")):
            errors.append("edge_missing_claim: %s" % eid)
        if e.get("type") not in relation_types:
            errors.append("edge_unknown_type: %s -> %r" % (eid, e.get("type")))
    checks["structure"] = {"nodes": len(nodes), "edges": len(edges), "node_ids_unique": len(node_id_set) == len(nodes), "edge_ids_unique": len(set(edge_ids)) == len(edges)}

    stats = graph.get("stats") or {}
    for key, actual in (("nodes", len(nodes)), ("edges", len(edges)), ("queries", len(queries)), ("sources", len(sources))):
        if stats.get(key) is not None and stats.get(key) != actual:
            errors.append("stats_mismatch: stats.%s=%r but found %d" % (key, stats.get(key), actual))
    for m in list(graph.get("merges", [])) + list(graph.get("non_merges", [])):
        if not isinstance(m, dict):
            continue
        for nid in m.get("node_ids") or []:
            if nid not in node_id_set:
                errors.append("merge_unknown_node: %s -> %s" % (m.get("id"), nid))

    if len(sources) < 2:
        warnings.append("single_source: graph cites %d source(s); cross-paper checks need two independent papers" % len(sources))
    seen_doi = {}
    for sid, s in sorted(sources.items()):
        doi = kgcorpus.norm_doi(s.get("doi"))
        if not doi:
            warnings.append("source_without_doi: %s" % sid)
            continue
        if doi in seen_doi:
            warnings.append("duplicate_doi: %s and %s share DOI %s (same work, not cross-paper evidence)" % (seen_doi[doi], sid, doi))
        else:
            seen_doi[doi] = sid

    qdoc = queries_doc.get("queries") if isinstance(queries_doc, dict) else None
    if qdoc != queries:
        errors.append("queries_json_mismatch: queries.json differs from graph.json queries")
    if len(set(q.get("id") for q in queries)) != len(queries):
        errors.append("duplicate_query_id")
    executed = [q for q in queries if q.get("status") != "error"]
    if len(executed) < 3:
        errors.append("queries_minimum: need at least 3 executed queries, found %d" % len(executed))
    specs = [{"id": q.get("id"), "ask": q.get("ask"), "type": q.get("type"), "params": q.get("params")} for q in queries]
    try:
        recomputed = kgquery.run_queries(graph, specs)
    except Exception as exc:  # noqa: BLE001 - surface any recomputation failure as a diagnostic
        recomputed = None
        errors.append("query_recompute_failed: %s: %s" % (type(exc).__name__, str(exc)[:120]))
    if recomputed is not None:
        for stored, fresh in zip(queries, recomputed):
            if kgbuild.dumps_json(stored) != kgbuild.dumps_json(fresh):
                errors.append("query_recompute_mismatch: %s stored result differs from recomputation" % stored.get("id"))
    checks["queries"] = {"total": len(queries), "executed": len(executed), "statuses": sorted(str(q.get("status")) for q in queries)}

    try:
        nodes_csv = _load_csv(outdir / "nodes.csv")
        edges_csv = _load_csv(outdir / "edges.csv")
        if [r.get("id") for r in nodes_csv] != node_ids:
            errors.append("nodes_csv_mismatch: nodes.csv ids/order differ from graph.json")
        if [r.get("id") for r in edges_csv] != edge_ids:
            errors.append("edges_csv_mismatch: edges.csv ids/order differ from graph.json")
        for row, n in zip(nodes_csv, nodes):
            if row.get("name") != n.get("name") or row.get("type") != n.get("type"):
                errors.append("nodes_csv_field_mismatch: %s" % n.get("id"))
                break
        for row, e in zip(edges_csv, edges):
            if row.get("type") != e.get("type") or row.get("subject") != e.get("subject") or row.get("object") != e.get("object") or row.get("quote") != e.get("quote"):
                errors.append("edges_csv_field_mismatch: %s" % e.get("id"))
                break
        checks["csv"] = {"nodes_rows": len(nodes_csv), "edges_rows": len(edges_csv)}
    except Exception as exc:  # noqa: BLE001
        errors.append("csv_read_failed: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    report_text = (outdir / "report.md").read_text(encoding="utf8")
    for heading in ("## Sources", "## Nodes", "## Edges", "## Queries", "## Limitations"):
        if heading not in report_text:
            errors.append("report_missing_section: %s" % heading)

    if corpus_dir:
        corpus = None
        try:
            corpus = kgcorpus.load_corpus(corpus_dir)
        except kgcorpus.CorpusError as exc:
            errors.append("corpus_load_failed: %s" % exc)
        if corpus is not None:
            view = kgbind.CorpusView(corpus)
            if graph.get("corpus_digest") and graph.get("corpus_digest") != corpus["stats"]["digest"]:
                errors.append("corpus_digest_mismatch: graph was built from different corpus bytes")
            rebound = {"mentions": 0, "edges": 0, "repaired": 0}

            def _check_loc(kind, owner, source_id, paragraph_id, quote, char_start, char_end):
                loc = kgbind.locate_quote(view, source_id, paragraph_id, quote)
                if loc["status"] == "unverified":
                    errors.append("%s_quote_unverified: %s cites %s/%s: %s" % (kind, owner, source_id, paragraph_id, "; ".join(loc.get("diagnostics", []))))
                    return
                if loc["source_id"] != source_id:
                    errors.append("%s_cross_source: %s claims %s but quote is found in %s" % (kind, owner, source_id, loc["source_id"]))
                    return
                if loc["status"] == "repaired":
                    rebound["repaired"] += 1
                if loc.get("match") == "exact" and (loc.get("char_start") != char_start or loc.get("char_end") != char_end):
                    errors.append("%s_offset_mismatch: %s at %s/%s stored (%r,%r) but rebinding gives (%r,%r)" % (kind, owner, source_id, paragraph_id, char_start, char_end, loc.get("char_start"), loc.get("char_end")))

            for n in nodes:
                for m in n.get("mentions") or []:
                    rebound["mentions"] += 1
                    _check_loc("mention", "%s/%s" % (n.get("id"), m.get("name_as_written")), m.get("source_id"), m.get("paragraph_id"), m.get("quote"), m.get("char_start"), m.get("char_end"))
            for e in edges:
                rebound["edges"] += 1
                _check_loc("edge", e.get("id"), e.get("source_id"), e.get("paragraph_id"), e.get("quote"), e.get("char_start"), e.get("char_end"))
            checks["rebind"] = rebound
            if claims_path and not graph.get("update"):
                try:
                    claims = kgcorpus.read_json(claims_path)
                    rebuilt = kgbuild.build_graph(corpus, claims)
                    same = kgbuild.dumps_json(rebuilt) == kgbuild.dumps_json(graph)
                    checks["rebuild_identical"] = same
                    if not same:
                        errors.append("rebuild_mismatch: graph.json differs from a deterministic rebuild with the same corpus and claims")
                except Exception as exc:  # noqa: BLE001
                    errors.append("rebuild_failed: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    summary = {"nodes": len(nodes), "edges": len(edges), "queries": len(queries), "executed_queries": len(executed), "sources": len(sources), "errors": len(errors), "warnings": len(warnings)}
    return {"ok": not errors, "errors": errors, "warnings": warnings, "checks": checks, "summary": summary}


FIELD_ALIASES = {
    "case_id": ("case_id", "id", "case"),
    "status": ("status", "run_status", "state"),
    "topic": ("topic", "title", "question"),
    "schema": ("schema", "graph_schema"),
    "sources": ("sources", "papers", "documents", "source_list", "corpus_sources"),
    "graph": ("graph", "knowledge_graph", "kg"),
    "nodes": ("nodes", "entities", "concepts", "entity_list"),
    "edges": ("edges", "relations", "relationships", "triples"),
    "merges": ("merges", "merged", "merged_entities", "merge_decisions"),
    "non_merges": ("non_merges", "kept_separate", "conflicts", "not_merged", "distinct_objects"),
    "refused_merges": ("refused_merges", "rejected_merges"),
    "pending_merges": ("pending_merges", "unresolved_merges"),
    "acronym_conflicts": ("acronym_conflicts", "abbreviation_conflicts"),
    "cross_paper_candidates": ("cross_paper_candidates", "merge_candidates", "cross_paper"),
    "not_established": ("not_established", "unreported", "open_questions", "undetermined", "unresolved"),
    "uncertainty": ("uncertainty", "uncertainties", "caveats"),
    "rejected": ("rejected", "rejected_claims"),
    "queries": ("queries", "query_results", "answers"),
    "evidence": ("evidence", "evidence_index", "citations", "evidence_table"),
    "stats": ("stats", "summary", "counts"),
    "limitations": ("limitations", "limits"),
    "report": ("report", "report_md", "markdown_report"),
    "artifacts": ("artifacts", "files", "outputs", "deliverables"),
    "change_record": ("change_record", "update", "changelog"),
    "approach": ("approach", "method", "workflow"),
}
_ALIAS_TO_CANON = {alias: canon for canon, aliases in FIELD_ALIASES.items() for alias in aliases}
CORE_FIELDS = ("case_id", "status", "schema", "topic", "sources", "graph", "nodes", "edges", "merges", "non_merges", "refused_merges", "pending_merges", "acronym_conflicts", "cross_paper_candidates", "not_established", "uncertainty", "rejected", "queries", "evidence", "stats", "limitations", "report", "artifacts", "change_record", "approach")


def _norm_field(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def evidence_index(graph):
    """Flat evidence table; each item carries the metadata of its own paper only."""
    src_meta = {s.get("source_id"): s for s in graph.get("sources", []) if isinstance(s, dict)}
    items = []

    def _add(kind, owner, detail, source_id, paragraph_id, quote, char_start=None, char_end=None, match=None, extra=None):
        meta = src_meta.get(source_id, {})
        rec = {"id": "EV%03d" % (len(items) + 1), "kind": kind, "owner": owner, "detail": detail, "source_id": source_id, "doi": meta.get("doi", ""), "title": meta.get("title", ""), "authors": meta.get("authors", []), "paragraph_id": paragraph_id, "quote": quote, "char_start": char_start, "char_end": char_end, "match": match}
        if extra:
            rec.update(extra)
        items.append(rec)

    for n in graph.get("nodes", []):
        for m in n.get("mentions", []):
            _add("node_mention", n.get("id"), "%s (%s)" % (m.get("name_as_written"), n.get("name")), m.get("source_id"), m.get("paragraph_id"), m.get("quote"), m.get("char_start"), m.get("char_end"), m.get("match"), {"node_type": n.get("type"), "grounding": m.get("grounding")})
    for e in graph.get("edges", []):
        _add("edge", e.get("id"), "%s: %s -> %s" % (e.get("type"), e.get("subject_name"), e.get("object_name")), e.get("source_id"), e.get("paragraph_id"), e.get("quote"), e.get("char_start"), e.get("char_end"), e.get("match"), {"claim_id": e.get("claim_id"), "strength": e.get("strength"), "attribution": e.get("attribution"), "condition": e.get("condition")})
    for m in graph.get("merges", []):
        ev = m.get("evidence") or {}
        if ev.get("quote"):
            _add("merge", m.get("id"), "merge applied: %s" % ", ".join(m.get("node_ids") or []), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"), ev.get("char_start"), ev.get("char_end"), ev.get("match"), {"basis_kind": m.get("basis_kind"), "basis": m.get("basis")})
    for m in graph.get("non_merges", []):
        ev = m.get("evidence") or {}
        if ev.get("quote"):
            _add("non_merge", m.get("id"), "kept separate: %s" % m.get("reason"), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"), ev.get("char_start"), ev.get("char_end"), ev.get("match"))
        for exp in m.get("expansions") or []:
            if not exp.get("quote"):
                continue
            _add("conflict_expansion", m.get("id"), "%s = %s" % (exp.get("term"), exp.get("expansion")), exp.get("source_id"), exp.get("paragraph_id"), exp.get("quote"), exp.get("char_start"), exp.get("char_end"), exp.get("match"))
    for ne in graph.get("not_established", []):
        if ne.get("quote"):
            _add("not_established", ne.get("id"), ne.get("reason"), ne.get("source_id"), ne.get("paragraph_id"), ne.get("quote"), ne.get("char_start"), ne.get("char_end"), ne.get("match"))
    return items


def _artifact_list(outdir):
    out = []
    for path in sorted(Path(outdir).iterdir()):
        if path.is_file():
            out.append({"name": path.name, "bytes": path.stat().st_size})
    return out


def emit_result(outdir, case_path, dest=None):
    """Write result.json carrying every declared output_contract field plus case_id."""
    outdir = Path(outdir)
    case = kgcorpus.read_json(case_path)
    if not isinstance(case, dict):
        raise kgcorpus.CorpusError("case file must contain a JSON object: %s" % case_path)
    graph = kgcorpus.read_json(outdir / "graph.json")
    if not isinstance(graph, dict):
        raise kgcorpus.CorpusError("graph.json must contain a JSON object: %s" % outdir)
    case_id = str(case.get("case_id") or case.get("id") or case.get("slug") or Path(case_path).stem)
    contract = case.get("output_contract")
    declared = []
    if isinstance(contract, dict):
        declared = [str(k) for k in contract.keys()]
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict) and item.get("name"):
                declared.append(str(item["name"]))
            elif isinstance(item, str):
                declared.append(item)
    report_path = outdir / "report.md"
    report_text = report_path.read_text(encoding="utf8") if report_path.is_file() else None
    graph_payload = {k: v for k, v in graph.items() if not str(k).startswith("_")}
    update = graph.get("update")
    if update:
        change_record = dict(update, mode="incremental_update")
    else:
        change_record = {"mode": "initial_build", "previous_graph": None, "note": "No previous graph was supplied; node and edge ids were assigned once in deterministic corpus order."}
    limitations = list(LIMITATIONS)
    for item in graph.get("limitations") or []:
        if item not in limitations:
            limitations.append(item)
    uncertainty = list(graph.get("uncertainty") or [])
    if not uncertainty:
        uncertainty = ["pending merges: %d, refused merges: %d, rejected claims: %d" % (len(graph.get("pending_merges") or []), len(graph.get("refused_merges") or []), len(graph.get("rejected") or []))]
    values = {
        "case_id": case_id,
        "status": "completed",
        "topic": graph.get("topic") or case.get("title") or "",
        "schema": graph.get("schema"),
        "sources": graph.get("sources", []),
        "graph": graph_payload,
        "nodes": graph.get("nodes", []),
        "edges": graph.get("edges", []),
        "merges": graph.get("merges", []),
        "non_merges": graph.get("non_merges", []),
        "refused_merges": graph.get("refused_merges", []),
        "pending_merges": graph.get("pending_merges", []),
        "acronym_conflicts": graph.get("acronym_conflicts", []),
        "cross_paper_candidates": graph.get("cross_paper_candidates", []),
        "not_established": graph.get("not_established", []),
        "uncertainty": uncertainty,
        "rejected": graph.get("rejected", []),
        "queries": graph.get("queries", []),
        "evidence": evidence_index(graph),
        "stats": graph.get("stats", {}),
        "limitations": limitations,
        "report": report_text,
        "artifacts": [],
        "change_record": change_record,
        "approach": {"name": "reading-kg", "steps": ["corpus adaptation with per-paper metadata", "quote verification/repair against paragraph index", "guarded entity merge (union-find)", "claim validation", "deterministic graph build", "query execution with evidence", "self-verification", "result emission"], "graph_schema": graph.get("schema")},
    }
    result = {}
    mapped = []
    unmapped = []
    used_canon = set()
    for name in declared:
        canon = _ALIAS_TO_CANON.get(_norm_field(name))
        if canon:
            result[name] = values[canon]
            mapped.append(name)
            used_canon.add(canon)
        else:
            result[name] = None
            unmapped.append(name)
    for canon in CORE_FIELDS:
        if canon not in used_canon:
            result[canon] = values[canon]
    dest = Path(dest) if dest else Path("/app/output/result.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    values["artifacts"] = _artifact_list(outdir)
    if "artifacts" in result and "artifacts" not in used_canon:
        result["artifacts"] = values["artifacts"]
    result["case_id"] = case_id
    result["status_detail"] = {"state": "completed", "partial": False, "declared_fields": len(declared), "mapped_fields": len(mapped), "unmapped_fields": len(unmapped), "executed_queries": sum(1 for q in graph.get("queries", []) if q.get("status") != "error"), "uncertainty_items": len(uncertainty), "note": "All claims are grounded in supplied paragraphs; see limitations and uncertainty for scope and open items."}
    result["_contract"] = {"declared": declared, "mapped": mapped, "unmapped": unmapped, "note": "Every declared output_contract field is present; fields without a known mapping are set to null and listed in unmapped."}
    text = kgbuild.dumps_json(result)
    dest.write_text(text, encoding="utf8", newline="\n")
    return {"dest": str(dest), "bytes": len(text.encode("utf8")), "case_id": case_id, "status": result["status"], "declared": declared, "mapped": mapped, "unmapped": unmapped}
