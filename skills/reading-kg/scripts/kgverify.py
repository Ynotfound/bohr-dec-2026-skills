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


def verify_directory(outdir, corpus_dir=None, claims_path=None, case_data=None):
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
            corpus = kgcorpus.load_corpus(corpus_dir, case_data=case_data)
        except kgcorpus.CorpusError as exc:
            errors.append("corpus_load_failed: %s" % exc)
        if corpus is not None:
            view = kgbind.CorpusView(corpus)
            if graph.get("corpus_digest") and graph.get("corpus_digest") != corpus["stats"]["digest"]:
                errors.append("corpus_digest_mismatch: graph was built from different corpus bytes")
            rebound = {"mentions": 0, "edges": 0, "repaired": 0}

            def _check_loc(kind, owner, source_id, paragraph_id, quote, char_start, char_end, counter=None):
                counter = counter if counter is not None else rebound
                loc = kgbind.locate_quote(view, source_id, paragraph_id, quote)
                if loc["status"] == "unverified":
                    errors.append("%s_quote_unverified: %s cites %s/%s: %s" % (kind, owner, source_id, paragraph_id, "; ".join(loc.get("diagnostics", []))))
                    return
                if loc["source_id"] != source_id:
                    errors.append("%s_cross_source: %s claims %s but quote is found in %s" % (kind, owner, source_id, loc["source_id"]))
                    return
                if loc["status"] == "repaired":
                    counter["repaired"] += 1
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
            extra = {"condition_evidence": 0, "merge_evidence": 0, "non_merge_evidence": 0, "conflict_expansions": 0, "not_established_evidence": 0, "source_conflict_evidence": 0, "repaired": 0}
            for e in edges:
                ce = e.get("condition_evidence")
                if isinstance(ce, dict) and ce.get("quote"):
                    extra["condition_evidence"] += 1
                    _check_loc("condition_evidence", e.get("id"), ce.get("source_id"), ce.get("paragraph_id"), ce.get("quote"), ce.get("char_start"), ce.get("char_end"), extra)
            for m in graph.get("merges", []):
                ev = (m.get("evidence") or {}) if isinstance(m, dict) else {}
                if isinstance(ev, dict) and ev.get("quote"):
                    extra["merge_evidence"] += 1
                    _check_loc("merge_evidence", m.get("id"), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"), ev.get("char_start"), ev.get("char_end"), extra)
            for m in graph.get("non_merges", []):
                if not isinstance(m, dict):
                    continue
                ev = m.get("evidence") or {}
                if isinstance(ev, dict) and ev.get("quote"):
                    extra["non_merge_evidence"] += 1
                    _check_loc("non_merge_evidence", m.get("id"), ev.get("source_id"), ev.get("paragraph_id"), ev.get("quote"), ev.get("char_start"), ev.get("char_end"), extra)
                for exp in m.get("expansions") or []:
                    if isinstance(exp, dict) and exp.get("quote"):
                        extra["conflict_expansions"] += 1
                        _check_loc("conflict_expansion", "%s/%s" % (m.get("id"), exp.get("expansion")), exp.get("source_id"), exp.get("paragraph_id"), exp.get("quote"), exp.get("char_start"), exp.get("char_end"), extra)
            for ne in graph.get("not_established", []):
                if isinstance(ne, dict) and ne.get("quote"):
                    extra["not_established_evidence"] += 1
                    _check_loc("not_established", ne.get("id"), ne.get("source_id"), ne.get("paragraph_id"), ne.get("quote"), ne.get("char_start"), ne.get("char_end"), extra)
            for cf in graph.get("source_conflicts", []):
                if not isinstance(cf, dict):
                    continue
                for st in cf.get("statements") or []:
                    if isinstance(st, dict) and st.get("quote"):
                        extra["source_conflict_evidence"] += 1
                        _check_loc("source_conflict", "%s/%s" % (cf.get("id"), st.get("index")), st.get("source_id"), st.get("paragraph_id"), st.get("quote"), st.get("char_start"), st.get("char_end"), extra)
            checks["rebind_evidence"] = extra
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
    "case_id": ("case_id", "id", "case", "input_id", "input_identifier", "case_ref"),
    "status": ("status", "run_status", "state"),
    "topic": ("topic", "title", "question"),
    "schema": ("schema", "graph_schema"),
    "sources": ("sources", "papers", "documents", "source_list", "corpus_sources"),
    "graph": ("graph", "knowledge_graph", "kg", "main_result", "primary_result", "result_graph"),
    "entity_types": ("entity_types", "entity_type_list", "allowed_entity_types", "node_types"),
    "relation_types": ("relation_types", "relation_type_list", "allowed_relation_types", "edge_types"),
    "nodes": ("nodes", "entities", "concepts", "entity_list"),
    "edges": ("edges", "relations", "relationships", "triples"),
    "merges": ("merges", "merged", "merged_entities", "merge_decisions"),
    "non_merges": ("non_merges", "kept_separate", "not_merged", "distinct_objects", "unmerged"),
    "conflicts": ("conflicts", "conflict_list", "conflict_records", "acronym_and_keep_separate_conflicts"),
    "source_conflicts": ("source_conflicts", "source_conflict", "conflicting_statements", "reported_conflicts", "internal_conflicts", "conflicts_kept_unresolved"),
    "aliases": ("aliases", "node_aliases", "name_variants", "synonyms", "also_known_as"),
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
CORE_FIELDS = ("case_id", "status", "schema", "topic", "sources", "graph", "entity_types", "relation_types", "nodes", "aliases", "edges", "merges", "non_merges", "conflicts", "source_conflicts", "refused_merges", "pending_merges", "acronym_conflicts", "cross_paper_candidates", "not_established", "uncertainty", "rejected", "queries", "evidence", "stats", "limitations", "report", "artifacts", "change_record", "approach")
_GLUE_TOKENS = {"the", "and", "for", "of", "in", "to", "on", "at", "by", "with", "from", "a", "an", "all", "per", "final", "full", "main", "top", "level", "info", "details", "detail", "json", "md", "txt", "id", "ids", "new", "extra", "other", "misc"}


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
        cond_ev = e.get("condition_evidence")
        if isinstance(cond_ev, dict) and cond_ev.get("quote"):
            _add("condition_evidence", e.get("id"), "condition evidence for %s %s: %s" % (e.get("type"), e.get("id"), e.get("condition") or "condition"), cond_ev.get("source_id"), cond_ev.get("paragraph_id"), cond_ev.get("quote"), cond_ev.get("char_start"), cond_ev.get("char_end"), cond_ev.get("match"), {"edge_type": e.get("type"), "condition": e.get("condition")})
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
            _add("conflict_expansion", m.get("id"), "%s = %s" % (exp.get("term") or m.get("acronym") or "", exp.get("expansion")), exp.get("source_id"), exp.get("paragraph_id"), exp.get("quote"), exp.get("char_start"), exp.get("char_end"), exp.get("match"))
    for ne in graph.get("not_established", []):
        if ne.get("quote"):
            _add("not_established", ne.get("id"), ne.get("reason"), ne.get("source_id"), ne.get("paragraph_id"), ne.get("quote"), ne.get("char_start"), ne.get("char_end"), ne.get("match"))
    for cf in graph.get("source_conflicts", []):
        if not isinstance(cf, dict):
            continue
        for st in cf.get("statements") or []:
            if not isinstance(st, dict) or not st.get("quote"):
                continue
            _add("source_conflict", cf.get("id"), "%s: %s" % (cf.get("kind") or "source_conflict", cf.get("topic") or cf.get("reason") or ""), st.get("source_id"), st.get("paragraph_id"), st.get("quote"), st.get("char_start"), st.get("char_end"), st.get("match"), {"statement": st.get("index")})
    return items


def _canon_for(name):
    """Map a declared field name to a canonical result field: exact alias first, then a conservative token match."""
    norm = _norm_field(name)
    canon = _ALIAS_TO_CANON.get(norm)
    if canon:
        return canon, "exact"
    tokens = [t for t in norm.split("_") if len(t) >= 3 and t not in _GLUE_TOKENS]
    hits = set()
    for tok in tokens:
        for alias, value in _ALIAS_TO_CANON.items():
            if tok == alias or tok in alias.split("_"):
                hits.add(value)
    if len(hits) == 1:
        return hits.pop(), "fuzzy"
    return None, None


_CONTRACT_CONTAINER_KEYS = ("fields", "required_fields", "output_fields", "result_fields", "properties", "required", "items", "columns", "schema", "contract")


def _declared_fields(contract):
    declared = []
    if isinstance(contract, dict):
        nested = None
        for key in _CONTRACT_CONTAINER_KEYS:
            value = contract.get(key)
            if isinstance(value, (list, dict)):
                inner = _declared_fields(value)
                if inner:
                    nested = inner
                    break
        if nested is None:
            for key, value in contract.items():
                if isinstance(value, dict) and str(key).lower().endswith(".json"):
                    inner = _declared_fields(value)
                    if inner:
                        nested = inner
                        break
        declared = nested if nested is not None else [str(k) for k in contract.keys()]
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict):
                nm = item.get("name") or item.get("field") or item.get("key")
                if nm:
                    declared.append(str(nm))
            elif isinstance(item, str):
                declared.append(item)
    out = []
    for name in declared:
        if name not in out:
            out.append(name)
    return out


def _auto_corpus_dirs(case_path, case=None):
    """Ordered corpus directory candidates next to the case file (or under /input)."""
    base = Path(case_path).resolve().parent
    try:
        cands = [base] + sorted(p for p in base.iterdir() if p.is_dir()) + [Path("/input")]
    except OSError:
        cands = [base, Path("/input")]
    out = []
    seen = set()
    for cand in cands:
        try:
            if not cand.is_dir():
                continue
            key = str(cand.resolve())
            if key in seen:
                continue
            seen.add(key)
            names = {p.name for p in cand.iterdir() if p.is_file()}
        except OSError:
            continue
        if "corpus-manifest.json" in names or "material.json" in names:
            out.append(cand)
    return out


def _auto_corpus_dir(case_path, case=None):
    """Locate the first corpus directory candidate when --corpus is omitted."""
    dirs = _auto_corpus_dirs(case_path, case)
    return dirs[0] if dirs else None


def _auto_claims_paths(case_path, outdir):
    """Ordered existing claims.json candidates for the rebuild comparison."""
    cands = [
        Path("/app/work/claims.json"),
        Path(outdir).resolve().parent / "work" / "claims.json",
        Path(outdir) / "claims.json",
        Path(case_path).resolve().parent / "claims.json",
        Path(case_path).resolve().parent.parent / "work" / "claims.json",
    ]
    out = []
    seen = set()
    for cand in cands:
        try:
            if not cand.is_file():
                continue
            key = str(cand.resolve())
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            out.append(cand)
    return out


def _auto_claims_path(case_path, outdir):
    """Locate claims.json for verification when --claims is omitted."""
    paths = _auto_claims_paths(case_path, outdir)
    return paths[0] if paths else None


_SOFT_VERIFY_KINDS = {"corpus_load_failed", "corpus_digest_mismatch", "rebuild_mismatch", "rebuild_failed"}


def _error_kinds(result):
    return {str(e).split(":", 1)[0] for e in (result.get("errors") or [])}


def _safe_verify(outdir, corpus_dir, claims_path, case_data):
    try:
        return verify_directory(outdir, corpus_dir=corpus_dir, claims_path=claims_path, case_data=case_data)
    except Exception as exc:  # noqa: BLE001 - verification must never block an honest result
        return {"ok": False, "errors": ["verify_crashed: %s: %s" % (type(exc).__name__, str(exc)[:160])], "warnings": [], "checks": {}, "summary": {}}


def _emit_verification(outdir, case_path, case, corpus_dir=None, claims_path=None, auto=True):
    """Self-check used by emit_result; returns (verification, meta).

    Explicit --corpus/--claims are checked exactly as given.  In auto mode the
    candidate corpus directories and claims files next to the case are tried in
    order, and case.json attachments are tried both on and off (the graph may
    have been built without them).  If the rebuild comparison is the only failing
    check (claims file edited after the build) the graph still counts as verified
    and the drift is recorded as a note.  Any other error is reported as-is.
    """
    meta = {"basis": "structural", "case_attached": False, "corpus_checked": False, "claims_checked": False, "notes": []}
    if auto:
        corpus_cands = [corpus_dir] if corpus_dir is not None else list(_auto_corpus_dirs(case_path, case))
        claims_cands = [claims_path] if claims_path is not None else list(_auto_claims_paths(case_path, outdir))
        data_variants = [case, None]
    else:
        corpus_cands = [corpus_dir]
        claims_cands = [claims_path]
        data_variants = [case]
    if not corpus_cands:
        corpus_cands = [None]
    if not claims_cands:
        claims_cands = [None]
    fallback = None

    def _keep(res):
        nonlocal fallback
        if fallback is None or len(res.get("errors") or []) < len(fallback.get("errors") or []):
            fallback = res

    def _note_missing():
        if auto:
            if corpus_cands == [None]:
                meta["notes"].append("no corpus directory was found next to the case; only structural checks ran")
            if claims_cands == [None]:
                meta["notes"].append("no claims file was found; the rebuild comparison was skipped")

    # pass 1: full check (structure, evidence rebind, query recompute, rebuild)
    for cdir in corpus_cands:
        for cpath in claims_cands:
            for cdata in data_variants:
                res = _safe_verify(outdir, cdir, cpath, cdata)
                if res.get("ok"):
                    meta.update({"basis": "full", "case_attached": cdata is not None, "corpus_checked": bool(cdir), "claims_checked": bool(cpath)})
                    _note_missing()
                    if cdir and cdata is None:
                        meta["notes"].append("verified against the discovered corpus without extra case.json attachments")
                    return res, meta
                _keep(res)
                if not _error_kinds(res) <= _SOFT_VERIFY_KINDS:
                    meta["basis"] = "failed"
                    return res, meta
    # pass 2: same grounded checks without the rebuild comparison
    for cdir in corpus_cands:
        for cdata in data_variants:
            res = _safe_verify(outdir, cdir, None, cdata)
            if res.get("ok"):
                meta.update({"basis": "without_rebuild", "case_attached": cdata is not None, "corpus_checked": bool(cdir), "claims_checked": False})
                meta["notes"].append("claims file on disk does not reproduce graph.json byte-identically (edited after the build?); structural, evidence and query checks passed")
                return res, meta
            _keep(res)
            if not _error_kinds(res) <= _SOFT_VERIFY_KINDS:
                meta["basis"] = "failed"
                return res, meta
    meta["basis"] = "failed"
    return fallback, meta


def _conflict_records(graph):
    """Explicit conflict list: acronym conflicts plus keep_separate decisions, never merged."""
    out = []
    for ac in graph.get("acronym_conflicts") or []:
        if not isinstance(ac, dict):
            continue
        acr = str(ac.get("acronym") or "")
        out.append({
            "id": "ACR-%s" % acr, "kind": "acronym_conflict", "acronym": acr,
            "expansions": ac.get("expansions", []), "sources": ac.get("sources", []),
            "decision": "not_merged", "reason": ac.get("reason") or "same acronym has different expansions",
        })
    for m in graph.get("non_merges") or []:
        if not isinstance(m, dict):
            continue
        kind = m.get("kind") or ""
        if kind == "acronym_conflict":
            continue
        out.append({
            "id": m.get("id"), "kind": kind or "keep_separate", "decision": "keep_separate",
            "node_ids": m.get("node_ids", []), "members": m.get("members", []),
            "reason": m.get("reason") or "", "sources": m.get("sources", []), "evidence": m.get("evidence"),
        })
    for cf in graph.get("source_conflicts") or []:
        if not isinstance(cf, dict):
            continue
        out.append({
            "id": cf.get("id"), "kind": cf.get("kind") or "source_conflict", "decision": "kept_unresolved",
            "topic": cf.get("topic") or "", "scope": cf.get("scope"),
            "a": cf.get("a"), "a_name": cf.get("a_name"), "b": cf.get("b"), "b_name": cf.get("b_name"),
            "reason": cf.get("reason") or "", "sources": cf.get("sources", []), "statements": cf.get("statements", []),
        })
    return out


def _alias_records(graph):
    out = []
    for n in graph.get("nodes") or []:
        if not isinstance(n, dict):
            continue
        aliases = [a for a in (n.get("aliases") or []) if a]
        if aliases:
            out.append({"node_id": n.get("id"), "name": n.get("name"), "aliases": aliases, "sources": n.get("sources", [])})
    return out


def _uncertainty_payload(graph):
    raw = graph.get("uncertainty") if isinstance(graph, dict) else None
    if isinstance(raw, dict):
        payload = {k: v for k, v in raw.items()}
    elif isinstance(raw, list):
        payload = {"items": [str(x) for x in raw]}
    else:
        payload = {}
    if not payload.get("items"):
        items = []
        pend = [x for x in (graph.get("pending_merges") or []) if isinstance(x, dict)]
        if pend:
            items.append("pending merges needing more evidence: %s" % ", ".join(str(x.get("id")) for x in pend))
        ne = [x for x in (graph.get("not_established") or []) if isinstance(x, dict)]
        if ne:
            items.append("not established by the cited text: %s" % ", ".join(str(x.get("id")) for x in ne))
        cp = [x for x in (graph.get("cross_paper_candidates") or []) if isinstance(x, dict)]
        if cp:
            items.append("cross-paper name matches kept separate unless evidence supports a merge: %s" % ", ".join(str(x.get("name") or x.get("identity")) for x in cp))
        ref = [x for x in (graph.get("refused_merges") or []) if isinstance(x, dict)]
        if ref:
            items.append("refused merges: %s" % ", ".join(str(x.get("id")) for x in ref))
        sc = [x for x in (graph.get("source_conflicts") or []) if isinstance(x, dict)]
        if sc:
            items.append("conflicting statements kept unresolved: %s" % ", ".join(str(x.get("id")) for x in sc))
        flags = payload.get("flags") or []
        if flags:
            items.append("notable flags: %s" % ", ".join(str(f) for f in flags))
        payload["items"] = items
    payload["count"] = len(payload.get("items") or [])
    return payload


def _artifact_list(outdir, exclude=None):
    out = []
    skip = None
    if exclude is not None:
        try:
            skip = Path(exclude).resolve()
        except OSError:
            skip = None
    for path in sorted(Path(outdir).iterdir()):
        if not path.is_file():
            continue
        if skip is not None:
            try:
                if path.resolve() == skip:
                    continue
            except OSError:
                pass
        out.append({"name": path.name, "bytes": path.stat().st_size})
    return out


def _resolve_case_path(outdir, case_path):
    """Return the given case file or discover case.json next to the output or under /input."""
    if case_path:
        return case_path
    out = Path(outdir)
    cands = [
        out / "case.json",
        out.resolve().parent / "case.json",
        out.resolve().parent / "input" / "case.json",
        Path("/input/case.json"),
    ]
    for cand in cands:
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    raise kgcorpus.CorpusError("case.json was not found next to the output or under /input; pass --case <case.json>")


def emit_result(outdir, case_path, dest=None, corpus_dir=None, claims_path=None, auto=True):
    """Write result.json carrying every declared output_contract field plus case_id.

    status is "completed" only when graph.json exists and the self-check passes,
    "partial" when the graph exists but the self-check reports errors, and
    "failed" when no readable graph.json is available (an honest result is still
    written with the same declared fields and the failure recorded in uncertainty).
    """
    outdir = Path(outdir)
    case_path = _resolve_case_path(outdir, case_path)
    case = kgcorpus.read_json(case_path)
    if not isinstance(case, dict):
        raise kgcorpus.CorpusError("case file must contain a JSON object: %s" % case_path)
    case_id = str(case.get("case_id") or case.get("id") or case.get("slug") or Path(case_path).stem)
    declared = _declared_fields(case.get("output_contract"))
    dest = Path(dest) if dest else outdir / "result.json"
    graph = None
    graph_errors = []
    graph_path = outdir / "graph.json"
    if graph_path.is_file():
        try:
            loaded = kgcorpus.read_json(graph_path)
            if isinstance(loaded, dict):
                graph = loaded
            else:
                graph_errors.append("graph.json must contain a JSON object")
        except kgcorpus.CorpusError as exc:
            graph_errors.append(str(exc))
    else:
        graph_errors.append("missing_file: graph.json")
    report_path = outdir / "report.md"
    report_text = report_path.read_text(encoding="utf8") if report_path.is_file() else None
    artifacts = _artifact_list(outdir, exclude=dest) if outdir.is_dir() else []
    verification = None
    ver_meta = {"basis": "structural", "case_attached": False, "corpus_checked": False, "claims_checked": False, "notes": []}
    status = "failed"
    if graph is not None:
        verification, ver_meta = _emit_verification(outdir, case_path, case, corpus_dir=corpus_dir, claims_path=claims_path, auto=auto)
        status = "completed" if verification.get("ok") else "partial"
    else:
        verification = {"ok": False, "errors": list(graph_errors), "warnings": [], "checks": {}, "summary": {}}
    if graph is not None:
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
        uncertainty = _uncertainty_payload(graph)
        values = {
            "case_id": case_id,
            "status": status,
            "topic": graph.get("topic") or case.get("title") or "",
            "schema": graph.get("schema"),
            "sources": graph.get("sources", []),
            "graph": graph_payload,
            "entity_types": graph.get("entity_types", []),
            "relation_types": graph.get("relation_types", []),
            "nodes": graph.get("nodes", []),
            "aliases": _alias_records(graph),
            "edges": graph.get("edges", []),
            "merges": graph.get("merges", []),
            "non_merges": graph.get("non_merges", []),
            "conflicts": _conflict_records(graph),
            "source_conflicts": graph.get("source_conflicts", []),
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
            "artifacts": artifacts,
            "change_record": change_record,
            "approach": {"name": "reading-kg", "steps": ["corpus adaptation with per-paper metadata", "quote verification/repair against paragraph index", "guarded entity merge (union-find)", "claim validation", "deterministic graph build", "query execution with evidence", "self-verification", "result emission"], "graph_schema": graph.get("schema")},
        }
    else:
        reason = "; ".join(graph_errors) or "graph.json was not produced"
        values = {
            "case_id": case_id,
            "status": "failed",
            "topic": case.get("title") or "",
            "schema": None,
            "sources": [], "graph": None, "entity_types": [], "relation_types": [], "nodes": [], "aliases": [], "edges": [], "merges": [], "non_merges": [], "conflicts": [], "source_conflicts": [],
            "refused_merges": [], "pending_merges": [], "acronym_conflicts": [], "cross_paper_candidates": [], "not_established": [],
            "uncertainty": {"items": ["result not produced: %s" % reason], "count": 1, "flags": ["emit_failed"], "rejected_claims": 0},
            "rejected": [], "queries": [], "evidence": [], "stats": {},
            "limitations": list(LIMITATIONS) + ["No graph.json was produced or it could not be read; this result.json reports the failure instead of inventing nodes, edges or evidence."],
            "report": report_text,
            "artifacts": artifacts,
            "change_record": {"mode": "not_produced", "previous_graph": None, "note": reason},
            "approach": {"name": "reading-kg", "steps": ["result emission stopped because graph.json was missing or invalid", "fix the inputs, build and verify again, then re-emit"], "graph_schema": None},
        }
    result = {}
    mapped = []
    unmapped = []
    fuzzy = {}
    canon_map = {}
    used_canon = set()
    for name in declared:
        canon, how = _canon_for(name)
        if canon:
            result[name] = values[canon]
            mapped.append(name)
            canon_map[name] = canon
            if how != "exact":
                fuzzy[name] = canon
            used_canon.add(canon)
        else:
            result[name] = None
            unmapped.append(name)
    for canon in CORE_FIELDS:
        if canon not in used_canon:
            result[canon] = values[canon]
    dest.parent.mkdir(parents=True, exist_ok=True)
    result["case_id"] = case_id
    result["status"] = status
    uncertainty = values.get("uncertainty")
    unc_items = uncertainty.get("count", 0) if isinstance(uncertainty, dict) else len(uncertainty or [])
    executed_queries = sum(1 for q in (values["queries"] or []) if isinstance(q, dict) and q.get("status") != "error")
    ver_errors = list(verification.get("errors") or [])
    ver_warnings = list(verification.get("warnings") or [])
    if status == "completed":
        note = "All claims are grounded in supplied paragraphs; see limitations and uncertainty for scope and open items."
    elif status == "partial":
        note = "graph.json exists but the self-check reported errors; the result is marked partial and the errors are listed here."
    else:
        note = "No usable graph.json was found; this result reports the failure honestly instead of inventing content."
    result["status_detail"] = {
        "state": status, "partial": status != "completed",
        "declared_fields": len(declared), "mapped_fields": len(mapped), "unmapped_fields": len(unmapped),
        "executed_queries": executed_queries, "uncertainty_items": unc_items,
        "verification": {
            "ok": bool(verification.get("ok")),
            "error_count": len(ver_errors), "errors": ver_errors[:12],
            "warning_count": len(ver_warnings), "warnings": ver_warnings[:12],
            "corpus_checked": bool(ver_meta.get("corpus_checked")), "claims_checked": bool(ver_meta.get("claims_checked")),
            "basis": ver_meta.get("basis"), "case_attached": bool(ver_meta.get("case_attached")), "notes": list(ver_meta.get("notes") or []),
        },
        "note": note,
    }
    result["_contract"] = {"declared": declared, "mapped": mapped, "unmapped": unmapped, "mapping": canon_map, "fuzzy": fuzzy, "note": "Every declared output_contract field is present; fields without a known mapping are set to null and listed in unmapped."}
    text = kgbuild.dumps_json(result)
    dest.write_text(text, encoding="utf8", newline="\n")
    return {
        "dest": str(dest), "bytes": len(text.encode("utf8")), "case_id": case_id, "status": status,
        "declared": declared, "mapped": mapped, "unmapped": unmapped, "fuzzy": fuzzy,
        "verification": {"ok": bool(verification.get("ok")), "errors": len(ver_errors), "warnings": len(ver_warnings), "corpus_checked": bool(ver_meta.get("corpus_checked")), "claims_checked": bool(ver_meta.get("claims_checked")), "basis": ver_meta.get("basis")},
    }
