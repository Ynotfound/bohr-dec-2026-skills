"""reading-kg graph builder: validate claims, bind evidence, merge safely, export."""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path

from kgcorpus import clean_text, corpus_digest, identity_name
from kgbind import CorpusView, bind_evidence, name_grounding
from kgquery import run_queries

GRAPH_SCHEMA = "reading-kg/1"
DEFAULT_ENTITY_TYPES = ["researcher", "material", "method", "task", "metric", "conclusion", "dataset", "other"]
DEFAULT_RELATION_TYPES = ["USES", "PREPARED_BY", "APPLIES_TO", "HAS_METRIC", "OUTPERFORMS", "COMPARES_WITH", "SUPPORTS", "CONTRADICTS", "DEFINES", "PART_OF", "CITES", "REPORTS"]
CUE_WORDS = {
    "USES": ["use", "employ", "appl", "adopt", "follow"],
    "PREPARED_BY": ["prepared", "synthes", "fabricat", "anneal", "protocol", "followed", "deposit"],
    "APPLIES_TO": ["oxidiz", "cataly", "applied", "target", "reaction", "convert", "degrad", "reduc"],
    "HAS_METRIC": ["tafel", "slope", "current density", "efficiency", "yield", "activity", "reported", "reached", "measured", "overpotential", "retention", "selectivity"],
    "OUTPERFORMS": ["outperform", "better than", "superior", "lower tafel", "higher than", "exceed", "improved", "faster than", "lower than"],
    "COMPARES_WITH": ["compar", "in contrast", "versus", "vs.", "relative to", "benchmark", "unlike", "than"],
    "SUPPORTS": ["support", "consistent", "agree", "confirm", "corroborat"],
    "CONTRADICTS": ["contradict", "conflict", "disagree", "inconsistent", "refut", "unlike"],
    "DEFINES": ["defined as", "refers to", "denotes", "called", "known as", "abbreviated"],
    "PART_OF": ["part of", "component", "consists of", "compris", "composed of"],
    "CITES": ["et al", "reported by", "previous", "earlier work", "prior"],
    "REPORTS": ["report", "show", "achiev", "obtain", "reach", "found", "observ"],
}
HEDGE_WORDS = ["may", "might", "could", "suggest", "possibly", "likely", "appear", "remains unclear", "not known", "unclear", "uncertain", "probably", "presumably", "seems"]
MERGE_BASIS_ALLOWED = ("definition_in_text", "cross_reference", "metadata_identifier", "same_paper_context")
ATTRIBUTION_MAP = {"author": "author", "other": "reported_other", "reported": "reported_other", "reported_other": "reported_other", "review": "reported_other", "citation": "reported_other", "cited": "reported_other"}
FORBIDDEN_ATTRIBUTIONS = {"inferred", "inference", "cooccurrence", "co-occurrence", "guess", "speculative", "assumed", "related"}
ALLOWED_STRENGTH = {"direct", "hedged", "reported"}


class _DSU:
    """Disjoint-set union that keeps the smallest index as root (deterministic)."""

    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return ra
        if ra > rb:
            ra, rb = rb, ra
        self.parent[rb] = ra
        return ra


def _num_suffix(ident, prefix):
    if isinstance(ident, str) and ident.startswith(prefix) and ident[len(prefix):].isdigit():
        return int(ident[len(prefix):])
    return 0


def _is_acronym(name):
    s = clean_text(name)
    return bool(s) and s.upper() == s and not any(ch.islower() for ch in s) and len(s) <= 12


def compile_query_specs(raw_queries, key_to_node, claim_to_edge):
    specs = []
    for index, raw in enumerate(raw_queries or [], 1):
        q = dict(raw) if isinstance(raw, dict) else {"ask": str(raw)}
        qid = clean_text(q.get("id") or ("Q%d" % index))
        params = dict(q.get("params") or {}) if isinstance(q.get("params"), dict) else {}
        for key in ("node", "from", "to"):
            if isinstance(params.get(key), str) and params[key] in key_to_node:
                params[key] = key_to_node[params[key]]
        if isinstance(params.get("edge"), str) and params["edge"] in claim_to_edge:
            params["edge"] = claim_to_edge[params["edge"]]
        specs.append({"id": qid, "ask": clean_text(q.get("ask") or ""), "type": clean_text(q.get("type") or ""), "params": params})
    return specs


def _clean_private(obj):
    if isinstance(obj, dict):
        return {k: _clean_private(v) for k, v in obj.items() if not str(k).startswith("_")}
    if isinstance(obj, list):
        return [_clean_private(v) for v in obj]
    return obj


_EVID_ALIASES = {
    "source_id": ("src", "paper_id", "paper"),
    "paragraph_id": ("para_id", "paragraph", "pid"),
    "quote": ("evidence_quote", "text", "excerpt"),
}
_NODE_ALIASES = dict(_EVID_ALIASES)
_NODE_ALIASES.update({"name": ("entity", "label", "surface"), "type": ("entity_type", "node_type")})
_REL_ALIASES = dict(_EVID_ALIASES)
_REL_ALIASES.update({
    "type": ("relation", "rel", "relation_type", "predicate"),
    "source": ("subject", "from", "head"),
    "target": ("object", "to", "tail"),
    "condition": ("conditions", "context"),
})
_MERGE_ALIASES = dict(_EVID_ALIASES)
_MERGE_ALIASES.update({"members": ("keys", "nodes", "member_keys"), "basis_kind": ("basis_type",), "reason": ("basis",)})
_ABSENCE_ALIASES = dict(_EVID_ALIASES)
_ABSENCE_ALIASES.update({"a": ("x", "subject", "from"), "b": ("y", "object", "to")})
_CONFLICT_ALIASES = {"reason": ("description", "basis", "why"), "topic": ("about", "subject_topic"), "kind": ("conflict_kind", "type")}


def _normalize_entry(raw, aliases):
    # Fill canonical claim fields from common aliases; canonical values always win.
    if not isinstance(raw, dict) or not aliases:
        return raw
    out = dict(raw)
    for canon, names in aliases.items():
        cur = out.get(canon)
        if isinstance(cur, str):
            cur = cur.strip()
        if cur not in (None, "", []):
            continue
        for name in names:
            val = raw.get(name)
            if isinstance(val, str) and val.strip():
                out[canon] = val.strip()
                break
    return out


def _split_aliases(value):
    if value in (None, ""):
        return []
    if isinstance(value, str):
        return [clean_text(p) for p in re.split(r"[;,]", value) if clean_text(p)]
    if isinstance(value, list):
        return [clean_text(v) for v in value if isinstance(v, str) and clean_text(v)]
    return []


def _alias_grounded(view, alias, source_id):
    ident = identity_name(alias)
    if not ident:
        return False
    for para in view.by_source.get(source_id, []):
        if ident in identity_name(para["text"]):
            return True
    return False


def build_graph(corpus, claims, previous=None):
    """Validate a claims draft against the corpus and assemble a verified graph dict."""
    if not isinstance(claims, dict):
        raise ValueError("claims must be a JSON object")
    raw_nodes = claims.get("nodes")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise ValueError("claims.nodes must be a non-empty list")
    view = CorpusView(corpus)
    para_order = {(p["source_id"], p["paragraph_id"]): p["order"] for p in corpus["paragraphs"]}
    source_order = {rec["source_id"]: i for i, rec in enumerate(corpus["sources"])}
    entity_types = [clean_text(t).lower() for t in (claims.get("entity_types") or DEFAULT_ENTITY_TYPES) if clean_text(t)]
    if not entity_types:
        entity_types = list(DEFAULT_ENTITY_TYPES)
    relation_types = [clean_text(t).upper() for t in (claims.get("relation_types") or DEFAULT_RELATION_TYPES) if clean_text(t)]
    if not relation_types:
        relation_types = list(DEFAULT_RELATION_TYPES)
    rejected = []
    mentions = []
    key_to_midx = {}
    for i, raw in enumerate(raw_nodes):
        cid = clean_text(raw.get("key") or raw.get("id") or "") if isinstance(raw, dict) else ""
        label = cid or ("node[%d]" % i)
        if not isinstance(raw, dict):
            rejected.append({"claim": "node", "id": label, "reason": "invalid_node_entry", "diagnostics": ["node claim must be an object"]})
            continue
        raw = _normalize_entry(raw, _NODE_ALIASES)
        if not cid:
            rejected.append({"claim": "node", "id": label, "reason": "missing_key", "diagnostics": ["node claim needs a unique key"]})
            continue
        if cid in key_to_midx:
            rejected.append({"claim": "node", "id": cid, "reason": "duplicate_key", "diagnostics": ["node key already used"]})
            continue
        name = clean_text(raw.get("name") or "")
        if not name:
            rejected.append({"claim": "node", "id": cid, "reason": "missing_name", "diagnostics": ["node claim needs a non-empty name"]})
            continue
        ntype = clean_text(raw.get("type") or "").lower()
        if ntype not in entity_types:
            rejected.append({"claim": "node", "id": cid, "reason": "unknown_entity_type", "diagnostics": ["type %r not in entity_types %s" % (raw.get("type"), entity_types)]})
            continue
        bound, ok, _loc = bind_evidence(view, raw)
        submitted = {"name": name, "type": ntype, "source_id": clean_text(raw.get("source_id")), "paragraph_id": clean_text(raw.get("paragraph_id")), "quote": clean_text(raw.get("quote"))[:160]}
        if not ok:
            entry = {"claim": "node", "id": cid, "reason": "evidence_unverified", "diagnostics": bound["diagnostics"], "submitted": submitted}
            for k in ("suggested_source", "suggested_paragraph", "suggested_quote", "fuzzy_suggestion", "candidates"):
                if k in bound:
                    entry[k] = bound[k]
            rejected.append(entry)
            continue
        grounding = name_grounding(view, name, bound["source_id"], bound["paragraph_id"], bound["quote"])
        flags = []
        if grounding == "missing":
            flags.append("name_not_in_paragraph")
        if bound["diagnostics"] and bound["status"] == "repaired":
            flags.append("location_repaired")
        m = {
            "claim_key": cid,
            "name": name,
            "type": ntype,
            "identity": identity_name(name),
            "source_id": bound["source_id"],
            "paragraph_id": bound["paragraph_id"],
            "quote": bound["quote"],
            "char_start": bound["char_start"],
            "char_end": bound["char_end"],
            "match": bound["match"],
            "grounding": grounding,
            "preferred": bool(raw.get("preferred")),
            "declared_aliases": _split_aliases(raw.get("aliases")),
            "notes": clean_text(raw.get("notes") or ""),
            "flags": flags,
            "order": para_order.get((bound["source_id"], bound["paragraph_id"]), 10 ** 6),
            "seq": i,
        }
        if bound.get("repaired_from"):
            m["repaired_from"] = bound["repaired_from"]
        mentions.append(m)
        key_to_midx[cid] = len(mentions) - 1

    dsu = _DSU(len(mentions))
    auto_buckets = {}
    for idx, m in enumerate(mentions):
        auto_buckets.setdefault((m["source_id"], m["type"], m["identity"]), []).append(idx)
    auto_groups = []
    for bucket_key in sorted(auto_buckets):
        idxs = auto_buckets[bucket_key]
        if len(idxs) > 1:
            for j in idxs[1:]:
                dsu.union(idxs[0], j)
            auto_groups.append(idxs)

    merges, refused_merges, pending_merges, non_merges = [], [], [], []
    blocked_pairs = {}
    for i, raw in enumerate(claims.get("merges") or []):
        mid = clean_text(raw.get("id") or ("M%d" % (i + 1))) if isinstance(raw, dict) else ("M%d" % (i + 1))
        if not isinstance(raw, dict):
            refused_merges.append({"id": mid, "members": [], "reason": "invalid_merge_entry", "diagnostics": ["merge claim must be an object"]})
            continue
        raw = _normalize_entry(raw, _MERGE_ALIASES)
        decision = clean_text(raw.get("decision") or "merge").lower()
        member_keys = [clean_text(k) for k in (raw.get("members") or []) if isinstance(k, str) and clean_text(k)]
        basis_kind = clean_text(raw.get("basis_kind") or "other").lower()
        basis = clean_text(raw.get("basis") or raw.get("reason") or "")
        qualified = bool(raw.get("qualified"))
        member_idxs = []
        unknown = []
        for k in member_keys:
            if k in key_to_midx:
                if key_to_midx[k] not in member_idxs:
                    member_idxs.append(key_to_midx[k])
            else:
                unknown.append(k)
        rec = {"id": mid, "members": member_keys, "basis_kind": basis_kind, "basis": basis, "qualified": qualified}
        if decision in ("keep_separate", "separate", "do_not_merge", "non_merge"):
            ev = None
            if raw.get("quote") or raw.get("paragraph_id"):
                bound, ok, _loc = bind_evidence(view, raw)
                ev = {k: bound[k] for k in ("source_id", "paragraph_id", "quote", "char_start", "char_end", "match", "status", "diagnostics")}
                rec["evidence_status"] = bound["status"]
                if not ok:
                    for k in ("suggested_source", "suggested_paragraph", "suggested_quote", "suggested_match", "fuzzy_suggestion"):
                        if k in bound:
                            ev[k] = bound[k]
                    ev["claimed_quote"] = ev["quote"]
                    ev["quote"] = ""
                    ev["char_start"] = None
                    ev["char_end"] = None
                    ev["note"] = "claimed keep_separate quote could not be verified in the cited paragraph; it is kept only as claimed_quote and excluded from evidence"
            rec.update({"kind": "keep_separate", "decision": "keep_separate", "reason": basis or "kept separate", "evidence": ev, "_member_idxs": member_idxs})
            non_merges.append(rec)
            for a in range(len(member_idxs)):
                for b in range(a + 1, len(member_idxs)):
                    blocked_pairs[tuple(sorted((member_idxs[a], member_idxs[b])))] = mid
            continue
        if decision in ("ambiguous", "uncertain", "pending"):
            rec.update({"decision": decision, "reason": basis or "unresolved merge decision", "_member_idxs": member_idxs})
            pending_merges.append(rec)
            continue
        if decision != "merge":
            refused_merges.append(dict(rec, reason="unknown_decision", diagnostics=["decision %r is not merge/keep_separate/ambiguous" % decision]))
            continue
        if unknown:
            refused_merges.append(dict(rec, reason="unknown_member", diagnostics=["members not found among accepted nodes: %s" % ", ".join(unknown)]))
            continue
        idxs = sorted(member_idxs)
        if len(idxs) < 2:
            refused_merges.append(dict(rec, reason="too_few_members", diagnostics=["merge needs at least two accepted nodes"]))
            continue
        types = sorted({mentions[j]["type"] for j in idxs})
        if len(types) > 1:
            refused_merges.append(dict(rec, reason="type_mismatch", diagnostics=["cannot merge entities of different types: %s" % types]))
            continue
        if basis_kind not in MERGE_BASIS_ALLOWED:
            refused_merges.append(dict(rec, reason="merge_basis_not_evidence", diagnostics=["basis_kind %r is not allowed; use one of %s" % (basis_kind, list(MERGE_BASIS_ALLOWED))]))
            continue
        if not basis:
            refused_merges.append(dict(rec, reason="missing_basis", diagnostics=["merge needs a written basis"]))
            continue
        evidence = None
        if basis_kind == "metadata_identifier":
            dois = sorted({(view.sources.get(mentions[j]["source_id"], {}).get("doi") or "").lower() for j in idxs})
            if len(dois) != 1 or not dois[0]:
                refused_merges.append(dict(rec, reason="metadata_identifier_not_shared", diagnostics=["member papers do not share one DOI: %s" % dois]))
                continue
            evidence = {"basis": "shared DOI %s" % dois[0], "origin": "corpus-manifest"}
        else:
            bound, ok, _loc = bind_evidence(view, raw)
            if not ok:
                entry = dict(rec, reason="merge_evidence_unverified", diagnostics=bound["diagnostics"])
                for k in ("suggested_source", "suggested_paragraph", "suggested_quote", "fuzzy_suggestion"):
                    if k in bound:
                        entry[k] = bound[k]
                refused_merges.append(entry)
                continue
            quote_ident = identity_name(bound["quote"])
            member_names = [identity_name(mentions[j]["name"]) for j in idxs]
            if not any(nm and nm in quote_ident for nm in member_names):
                refused_merges.append(dict(rec, reason="merge_evidence_mismatch", diagnostics=["evidence quote does not mention any member name"], evidence={"source_id": bound["source_id"], "paragraph_id": bound["paragraph_id"], "quote": bound["quote"]}))
                continue
            evidence = {k: bound[k] for k in ("source_id", "paragraph_id", "quote", "char_start", "char_end", "match", "status")}
            if bound.get("repaired_from"):
                evidence["repaired_from"] = bound["repaired_from"]
        if not qualified:
            pending_merges.append(dict(rec, reason="awaiting_qualification", evidence=evidence, _member_idxs=idxs))
            continue
        blocked = None
        current_roots = {j: dsu.find(j) for j in idxs}
        for a_pos in range(len(idxs)):
            for b_pos in range(a_pos + 1, len(idxs)):
                ra, rb = current_roots[idxs[a_pos]], current_roots[idxs[b_pos]]
                if ra == rb:
                    continue
                for pair, mid_ref in blocked_pairs.items():
                    pa, pb = dsu.find(pair[0]), dsu.find(pair[1])
                    if {pa, pb} == {ra, rb}:
                        blocked = (pair, mid_ref)
                        break
                if blocked:
                    break
            if blocked:
                break
        if blocked:
            refused_merges.append(dict(rec, reason="conflicts_with_keep_separate", diagnostics=["pair already marked keep_separate by %s" % blocked[1]], evidence=evidence))
            continue
        root = idxs[0]
        for j in idxs[1:]:
            root = dsu.union(root, j)
        merges.append(dict(rec, decision="merge", status="applied", evidence=evidence, _member_idxs=idxs))

    for ac in corpus.get("acronym_conflicts") or []:
        expansions = {identity_name(e["expansion"]) for e in ac.get("expansions", [])}
        acr_ident = ac["acronym"].lower()
        involved = [idx for idx, m in enumerate(mentions) if m["identity"] == acr_ident or m["identity"] in expansions]
        non_merges.append({
            "id": "AUTO-ACR-%s" % ac["acronym"],
            "kind": "acronym_conflict",
            "automatic": True,
            "acronym": ac["acronym"],
            "reason": ac["reason"],
            "expansions": ac.get("expansions", []),
            "sources": ac.get("sources", []),
            "_member_idxs": involved,
        })


    groups = {}
    for idx in range(len(mentions)):
        groups.setdefault(dsu.find(idx), []).append(idx)

    def _canonical_key(j):
        m = mentions[j]
        return (0 if m["preferred"] else 1, 1 if _is_acronym(m["name"]) else 0, -len(m["name"]), m["order"], m["seq"])

    node_groups = []
    for root in sorted(groups):
        idxs = sorted(groups[root], key=lambda j: (mentions[j]["order"], mentions[j]["char_start"], mentions[j]["seq"]))
        canonical = mentions[min(idxs, key=_canonical_key)]["name"]
        names_seen = []
        for j in idxs:
            if mentions[j]["name"] not in names_seen:
                names_seen.append(mentions[j]["name"])
        srcs = sorted({mentions[j]["source_id"] for j in idxs}, key=lambda s: (source_order.get(s, 10 ** 6), s))
        member_keys = sorted({"%s|%s|%s" % (mentions[j]["source_id"], mentions[j]["type"], mentions[j]["identity"]) for j in idxs})
        aliases = [n for n in names_seen if n != canonical]
        dropped_aliases = []
        for j in idxs:
            for alias in mentions[j].get("declared_aliases") or []:
                if alias == canonical or alias in names_seen or alias in aliases or alias in dropped_aliases:
                    continue
                if _alias_grounded(view, alias, mentions[j]["source_id"]):
                    aliases.append(alias)
                else:
                    dropped_aliases.append(alias)
        node_groups.append({
            "root": root, "mentions": idxs, "name": canonical, "aliases": aliases, "dropped_aliases": dropped_aliases,
            "type": mentions[idxs[0]]["type"], "sources": srcs, "member_keys": member_keys,
            "first_order": min(mentions[j]["order"] for j in idxs), "identity": identity_name(canonical), "id": None,
        })

    prev_nodes, prev_edges = [], []
    prev_max_node = 0
    prev_max_edge = 0
    if isinstance(previous, dict):
        for n in previous.get("nodes") or []:
            if isinstance(n, dict) and isinstance(n.get("id"), str):
                prev_nodes.append(n)
                prev_max_node = max(prev_max_node, _num_suffix(n["id"], "N"))
        for e in previous.get("edges") or []:
            if isinstance(e, dict) and isinstance(e.get("id"), str):
                prev_edges.append(e)
                prev_max_edge = max(prev_max_edge, _num_suffix(e["id"], "E"))
    update = None
    next_node = prev_max_node + 1
    used_prev = set()
    retired = {}
    prev_by_member = {}
    for n in prev_nodes:
        for mk in n.get("member_keys") or []:
            prev_by_member.setdefault(mk, []).append(n["id"])
    if prev_nodes:
        update = {
            "previous_nodes": len(prev_nodes), "previous_edges": len(prev_edges),
            "nodes_added": [], "nodes_retired": {}, "nodes_dropped": [],
            "edges_added": [], "edges_dropped": [],
            "id_policy": "existing N###/E### ids are preserved; new items take the next free numbers; retired ids are never reused",
        }
    ordered_groups = sorted(node_groups, key=lambda g: (g["first_order"], g["identity"], g["type"]))
    for g in ordered_groups:
        matches = []
        for mk in g["member_keys"]:
            for nid in prev_by_member.get(mk, []):
                if nid not in matches and nid not in used_prev:
                    matches.append(nid)
        matches.sort(key=lambda x: _num_suffix(x, "N"))
        if matches:
            g["id"] = matches[0]
            used_prev.add(matches[0])
            for other in matches[1:]:
                retired[other] = matches[0]
                used_prev.add(other)
                if update is not None:
                    update["nodes_retired"][other] = matches[0]
        else:
            g["id"] = "N%03d" % next_node
            next_node += 1
            if update is not None:
                update["nodes_added"].append(g["id"])
    if update is not None:
        for old in sorted((n["id"] for n in prev_nodes), key=lambda x: _num_suffix(x, "N")):
            if old not in used_prev:
                old_name = next((n.get("name") for n in prev_nodes if n["id"] == old), "")
                update["nodes_dropped"].append({"id": old, "name": old_name})

    idx_to_node = {}
    key_to_node = {}
    for g in node_groups:
        for j in g["mentions"]:
            idx_to_node[j] = g["id"]
            key_to_node[mentions[j]["claim_key"]] = g["id"]

    nodes_out = []
    for g in sorted(node_groups, key=lambda x: _num_suffix(x["id"], "N")):
        ms = []
        for j in g["mentions"]:
            m = mentions[j]
            entry = {"claim_key": m["claim_key"], "name_as_written": m["name"], "source_id": m["source_id"], "paragraph_id": m["paragraph_id"], "quote": m["quote"], "char_start": m["char_start"], "char_end": m["char_end"], "match": m["match"], "grounding": m["grounding"]}
            if m.get("repaired_from"):
                entry["repaired_from"] = m["repaired_from"]
            if m["flags"]:
                entry["flags"] = list(m["flags"])
            if m.get("notes"):
                entry["notes"] = m["notes"]
            ms.append(entry)
        node_entry = {"id": g["id"], "name": g["name"], "type": g["type"], "aliases": g["aliases"], "sources": g["sources"], "member_keys": g["member_keys"], "mentions": ms, "degree": 0}
        if g.get("dropped_aliases"):
            node_entry["dropped_aliases"] = list(g["dropped_aliases"])
        nodes_out.append(node_entry)
    nodes_by_id = {n["id"]: n for n in nodes_out}
    node_id_by_ident = {}
    for g in node_groups:
        node_id_by_ident.setdefault(g["identity"], []).append(g["id"])
    for g in node_groups:
        for alias in g["aliases"]:
            ident = identity_name(alias)
            if g["id"] not in node_id_by_ident.setdefault(ident, []):
                node_id_by_ident[ident].append(g["id"])

    def _finish_merge(rec, default_kind=None):
        idxs = rec.pop("_member_idxs", [])
        out = dict(rec)
        node_ids = []
        for j in idxs:
            nid = idx_to_node.get(j)
            if nid and nid not in node_ids:
                node_ids.append(nid)
        if idxs:
            out["node_ids"] = node_ids
        if default_kind and "kind" not in out:
            out["kind"] = default_kind
        return out

    merges_out = [_finish_merge(r, "merge") for r in merges]
    auto_counter = 0
    for group in auto_groups:
        idxs = sorted(group)
        nid = idx_to_node[idxs[0]]
        auto_counter += 1
        merges_out.append({
            "id": "AUTO-%s-%02d" % (nid, auto_counter), "automatic": True, "kind": "same_surface_same_paper", "decision": "merge", "status": "applied",
            "members": [mentions[j]["claim_key"] for j in idxs],
            "basis_kind": "same_paper_context", "basis": "identical name, type and paper; mentions aggregated", "qualified": True,
            "node_ids": [nid], "evidence": None,
        })
    refused_out = [_finish_merge(r, "merge") for r in refused_merges]
    pending_out = [_finish_merge(r, "merge") for r in pending_merges]
    non_merges_out = []
    for r in non_merges:
        item = _finish_merge(r)
        if item.get("kind") == "acronym_conflict" and len(item.get("node_ids") or []) == 1:
            item["resolved_by_merge"] = True
        non_merges_out.append(item)

    rejected_rel = []
    claim_to_edge = {}
    edge_candidates = []
    seen_relation_ids = set()
    for i, raw in enumerate(claims.get("relations") or []):
        rid = clean_text(raw.get("id") or "") if isinstance(raw, dict) else ""
        label = rid or ("r[%d]" % i)
        if not isinstance(raw, dict):
            rejected_rel.append({"claim": "relation", "id": label, "reason": "invalid_relation_entry", "diagnostics": ["relation claim must be an object"]})
            continue
        raw = _normalize_entry(raw, _REL_ALIASES)
        if rid and rid in seen_relation_ids:
            rejected_rel.append({"claim": "relation", "id": rid, "reason": "duplicate_key", "diagnostics": ["relation id already used"]})
            continue
        if rid:
            seen_relation_ids.add(rid)
        rtype_raw = clean_text(raw.get("type") or "")
        rtype = rtype_raw.upper()
        s_ref_raw = raw.get("source") if raw.get("source") is not None else raw.get("subject")
        t_ref_raw = raw.get("target") if raw.get("target") is not None else raw.get("object")
        submitted = {"type": rtype_raw, "source": clean_text(s_ref_raw), "target": clean_text(t_ref_raw), "source_id": clean_text(raw.get("source_id")), "paragraph_id": clean_text(raw.get("paragraph_id")), "quote": clean_text(raw.get("quote"))[:160]}
        if rtype not in relation_types:
            rejected_rel.append({"claim": "relation", "id": label, "reason": "unknown_relation_type", "diagnostics": ["type %r not in relation_types %s" % (rtype_raw, relation_types)], "submitted": submitted})
            continue

        def _resolve_endpoint(ref):
            r = clean_text(ref)
            if r in key_to_node:
                return r
            ident = identity_name(r)
            cands = [m["claim_key"] for m in mentions if m["identity"] == ident]
            if len(cands) == 1:
                return cands[0]
            return None

        s_key = _resolve_endpoint(s_ref_raw)
        t_key = _resolve_endpoint(t_ref_raw)
        missing_ends = [clean_text(x) for x, k in ((s_ref_raw, s_key), (t_ref_raw, t_key)) if k is None]
        if missing_ends:
            rejected_rel.append({"claim": "relation", "id": label, "reason": "dangling_ref", "diagnostics": ["endpoint not found among accepted nodes: %s" % ", ".join(missing_ends)], "submitted": submitted})
            continue
        subj = key_to_node[s_key]
        obj = key_to_node[t_key]
        if subj == obj:
            rejected_rel.append({"claim": "relation", "id": label, "reason": "self_loop_after_merge", "diagnostics": ["subject and object collapse to node %s" % subj], "submitted": submitted})
            continue
        attr_raw = clean_text(raw.get("attribution") or "author").lower()
        if attr_raw in FORBIDDEN_ATTRIBUTIONS or attr_raw not in ATTRIBUTION_MAP:
            rejected_rel.append({"claim": "relation", "id": label, "reason": "unsupported_attribution", "diagnostics": ["attribution %r is not allowed; only author or reported/other statements are accepted" % (raw.get("attribution"),)], "submitted": submitted})
            continue
        attribution = ATTRIBUTION_MAP[attr_raw]
        bound, ok, _loc = bind_evidence(view, raw)
        if not ok:
            entry = {"claim": "relation", "id": label, "reason": "evidence_unverified", "diagnostics": bound["diagnostics"], "submitted": submitted}
            for k in ("suggested_source", "suggested_paragraph", "suggested_quote", "fuzzy_suggestion", "candidates"):
                if k in bound:
                    entry[k] = bound[k]
            rejected_rel.append(entry)
            continue
        flags = []
        if bound["status"] == "repaired":
            flags.append("location_repaired")
        quote_low = bound["quote"].lower()
        cues = CUE_WORDS.get(rtype, [])
        direction_check = clean_text(raw.get("direction_check") or "")
        if cues and not any(c in quote_low for c in cues) and not direction_check:
            flags.append("cue_not_found")
        strength_raw = clean_text(raw.get("strength") or "").lower()
        if attribution == "reported_other":
            strength = "reported"
        elif strength_raw in ("direct", "hedged"):
            strength = strength_raw
        else:
            strength = "hedged" if any(h in quote_low for h in HEDGE_WORDS) else "direct"
        condition = clean_text(raw.get("condition") or "")
        cond_ev = None
        if isinstance(raw.get("condition_evidence"), dict):
            cb, cok, _cloc = bind_evidence(view, _normalize_entry(raw["condition_evidence"], _EVID_ALIASES))
            cond_ev = {"source_id": cb["source_id"], "paragraph_id": cb["paragraph_id"], "quote": cb["quote"], "char_start": cb["char_start"], "char_end": cb["char_end"], "match": cb["match"], "status": cb["status"]}
            if cb.get("repaired_from"):
                cond_ev["repaired_from"] = cb["repaired_from"]
            if not cok:
                flags.append("condition_evidence_unverified")
                cond_ev["diagnostics"] = cb.get("diagnostics", [])
                for k in ("suggested_source", "suggested_paragraph", "suggested_quote", "suggested_match", "fuzzy_suggestion"):
                    if k in cb:
                        cond_ev[k] = cb[k]
                cond_ev["claimed_quote"] = cond_ev["quote"]
                cond_ev["quote"] = ""
                cond_ev["char_start"] = None
                cond_ev["char_end"] = None
                cond_ev["note"] = "claimed condition evidence quote could not be verified in the cited paragraph; it is kept only as claimed_quote and excluded from evidence"
        elif condition and identity_name(condition) not in identity_name(bound["quote"]):
            flags.append("condition_without_evidence_location")
        cand = {
            "claim_key": rid or label, "type": rtype, "subject": subj, "object": obj,
            "source_id": bound["source_id"], "paragraph_id": bound["paragraph_id"], "quote": bound["quote"],
            "char_start": bound["char_start"], "char_end": bound["char_end"], "match": bound["match"],
            "attribution": attribution, "strength": strength, "condition": condition or None,
            "condition_evidence": cond_ev, "direction_check": direction_check or None,
            "flags": flags, "notes": clean_text(raw.get("notes") or ""),
            "order": para_order.get((bound["source_id"], bound["paragraph_id"]), 10 ** 6), "seq": i,
        }
        if bound.get("repaired_from"):
            cand["repaired_from"] = bound["repaired_from"]
        edge_candidates.append(cand)


    dedup = {}
    edge_records = []
    for c in edge_candidates:
        ident_key = (c["subject"], c["type"], c["object"], c["source_id"], c["paragraph_id"], identity_name(c["quote"]))
        if ident_key in dedup:
            existing = dedup[ident_key]
            if c["claim_key"] not in existing["claim_ids"]:
                existing["claim_ids"].append(c["claim_key"])
            if c["condition"] and not existing["condition"]:
                existing["condition"] = c["condition"]
                existing["condition_evidence"] = c["condition_evidence"]
            if c["notes"] and not existing["notes"]:
                existing["notes"] = c["notes"]
            continue
        rec = dict(c)
        rec["claim_ids"] = [c["claim_key"]]
        dedup[ident_key] = rec
        edge_records.append(rec)

    prev_edge_key = {}
    for e in prev_edges:
        s = retired.get(e.get("subject"), e.get("subject"))
        o = retired.get(e.get("object"), e.get("object"))
        key = (s, e.get("type"), o, e.get("source_id"), e.get("paragraph_id"), identity_name(e.get("quote") or ""))
        prev_edge_key.setdefault(key, []).append(e["id"])
    used_prev_edges = set()
    ordered_edges = sorted(edge_records, key=lambda x: (_num_suffix(x["subject"], "N"), x["type"], _num_suffix(x["object"], "N"), x["order"], x["char_start"] if x["char_start"] is not None else 0, x["seq"]))
    next_edge = prev_max_edge + 1
    edges_out = []
    for rec in ordered_edges:
        key = (rec["subject"], rec["type"], rec["object"], rec["source_id"], rec["paragraph_id"], identity_name(rec["quote"]))
        prev_matches = [eid for eid in prev_edge_key.get(key, []) if eid not in used_prev_edges]
        prev_matches.sort(key=lambda x: _num_suffix(x, "E"))
        if prev_matches:
            eid = prev_matches[0]
            used_prev_edges.add(eid)
        else:
            eid = "E%03d" % next_edge
            next_edge += 1
            if update is not None:
                update["edges_added"].append(eid)
        subj_node = nodes_by_id[rec["subject"]]
        obj_node = nodes_by_id[rec["object"]]
        edge_obj = {
            "id": eid, "type": rec["type"], "subject": rec["subject"], "object": rec["object"],
            "subject_name": subj_node["name"], "object_name": obj_node["name"],
            "source_id": rec["source_id"], "paragraph_id": rec["paragraph_id"], "quote": rec["quote"],
            "char_start": rec["char_start"], "char_end": rec["char_end"], "match": rec["match"],
            "claim_id": rec["claim_key"], "claim_ids": rec["claim_ids"],
            "attribution": rec["attribution"], "strength": rec["strength"],
            "condition": rec["condition"], "condition_evidence": rec["condition_evidence"],
            "direction_check": rec["direction_check"], "flags": rec["flags"], "notes": rec["notes"],
        }
        if rec.get("repaired_from"):
            edge_obj["repaired_from"] = rec["repaired_from"]
        edges_out.append(edge_obj)
        for ck in [rec["claim_key"]] + rec["claim_ids"]:
            claim_to_edge[ck] = eid
    edges_out.sort(key=lambda e: _num_suffix(e["id"], "E"))
    rejected.extend(rejected_rel)
    if update is not None:
        prev_edge_ids = {e["id"] for e in prev_edges}
        for old in sorted(prev_edge_ids - used_prev_edges, key=lambda x: _num_suffix(x, "E")):
            old_type = next((e.get("type") for e in prev_edges if e["id"] == old), "")
            update["edges_dropped"].append({"id": old, "type": old_type})
        update["nodes_kept"] = len(used_prev) - len(retired)
        update["edges_kept"] = len(used_prev_edges)

    not_established_out = []
    for i, raw in enumerate(claims.get("not_established") or []):
        if not isinstance(raw, dict):
            continue
        raw = _normalize_entry(raw, _ABSENCE_ALIASES)
        ne_id = clean_text(raw.get("id") or ("NE%d" % (i + 1)))

        def _resolve_ref_any(ref):
            r = clean_text(ref)
            if r in key_to_node:
                return key_to_node[r], False
            cands = node_id_by_ident.get(identity_name(r), [])
            if len(cands) == 1:
                return cands[0], False
            return r, True

        a, a_unresolved = _resolve_ref_any(raw.get("a"))
        b, b_unresolved = _resolve_ref_any(raw.get("b"))
        if raw.get("quote") or raw.get("paragraph_id"):
            bound, ok, _loc = bind_evidence(view, raw)
        else:
            bound, ok = None, False
        item = {
            "id": ne_id,
            "a": a, "a_name": nodes_by_id[a]["name"] if a in nodes_by_id else clean_text(raw.get("a")),
            "b": b, "b_name": nodes_by_id[b]["name"] if b in nodes_by_id else clean_text(raw.get("b")),
            "reason": clean_text(raw.get("reason") or "relation not established by the cited text"),
            "source_id": bound["source_id"] if bound else clean_text(raw.get("source_id")),
            "paragraph_id": bound["paragraph_id"] if bound else clean_text(raw.get("paragraph_id")),
            "quote": bound["quote"] if bound else clean_text(raw.get("quote")),
            "char_start": bound["char_start"] if bound else None,
            "char_end": bound["char_end"] if bound else None,
            "evidence_status": bound["status"] if bound else "missing",
            "flags": [],
        }
        if a_unresolved:
            item["flags"].append("subject_ref_unresolved")
        if b_unresolved:
            item["flags"].append("object_ref_unresolved")
        if bound and not ok:
            item["flags"].append("evidence_unverified")
            item["diagnostics"] = bound.get("diagnostics", [])
            for key in ("suggested_source", "suggested_paragraph", "suggested_quote", "suggested_match", "fuzzy_suggestion"):
                if key in bound:
                    item[key] = bound[key]
            item["claimed_quote"] = item["quote"]
            item["quote"] = ""
            item["char_start"] = None
            item["char_end"] = None
            item["note"] = "claimed quote could not be verified in the cited paragraph; it is kept only as claimed_quote and excluded from evidence"
        not_established_out.append(item)

    conflict_out = []
    for i, raw in enumerate(claims.get("conflicts") or []):
        if not isinstance(raw, dict):
            continue
        raw = _normalize_entry(raw, _CONFLICT_ALIASES)
        cf_id = clean_text(raw.get("id") or ("CF%d" % (i + 1)))
        stmts_raw = raw.get("statements")
        if stmts_raw is None and isinstance(raw.get("evidence"), list):
            stmts_raw = raw.get("evidence")
        if stmts_raw is None and isinstance(raw.get("evidence"), dict):
            stmts_raw = [raw.get("evidence")]
        if isinstance(stmts_raw, dict):
            stmts_raw = [stmts_raw]
        if not isinstance(stmts_raw, list) or not stmts_raw:
            stmts_raw = [raw] if (raw.get("quote") or raw.get("paragraph_id")) else []
        statements = []
        for st_raw in stmts_raw:
            if not isinstance(st_raw, dict):
                continue
            st_raw = _normalize_entry(st_raw, _EVID_ALIASES)
            bound, ok, _loc = bind_evidence(view, st_raw)
            item = {
                "index": len(statements) + 1,
                "source_id": bound["source_id"],
                "paragraph_id": bound["paragraph_id"],
                "quote": bound["quote"],
                "char_start": bound["char_start"],
                "char_end": bound["char_end"],
                "match": bound["match"],
                "status": bound["status"],
            }
            if bound.get("repaired_from"):
                item["repaired_from"] = bound["repaired_from"]
            if not ok:
                item["diagnostics"] = bound.get("diagnostics", [])
                for key in ("suggested_source", "suggested_paragraph", "suggested_quote", "suggested_match", "fuzzy_suggestion"):
                    if key in bound:
                        item[key] = bound[key]
                item["claimed_quote"] = item["quote"]
                item["quote"] = ""
                item["char_start"] = None
                item["char_end"] = None
                item["note"] = "claimed conflict statement quote could not be verified in the cited paragraph; it is kept only as claimed_quote and excluded from evidence"
            statements.append(item)

        def _resolve_conflict_ref(ref):
            r = clean_text(ref) if isinstance(ref, str) else ""
            if not r:
                return "", False
            if r in key_to_node:
                return key_to_node[r], False
            cands = node_id_by_ident.get(identity_name(r), [])
            if len(cands) == 1:
                return cands[0], False
            return r, True

        ca_raw = raw.get("a")
        cb_raw = raw.get("b")
        ca, ca_unresolved = _resolve_conflict_ref(ca_raw)
        cb, cb_unresolved = _resolve_conflict_ref(cb_raw)
        verified_sources = sorted({st["source_id"] for st in statements if st.get("quote")}, key=lambda sid: (source_order.get(sid, 10 ** 6), sid))
        if len(verified_sources) == 1:
            scope = "same_source"
        elif len(verified_sources) > 1:
            scope = "cross_source"
        else:
            scope = "unknown"
        flags = []
        if not statements:
            flags.append("statements_missing")
        if any(st["status"] == "unverified" for st in statements):
            flags.append("statement_unverified")
        if isinstance(ca_raw, str) and ca_raw.strip() and ca_unresolved:
            flags.append("subject_ref_unresolved")
        if isinstance(cb_raw, str) and cb_raw.strip() and cb_unresolved:
            flags.append("object_ref_unresolved")
        conflict_out.append({
            "id": cf_id,
            "kind": clean_text(raw.get("kind") or "source_conflict"),
            "topic": clean_text(raw.get("topic") or ""),
            "a": ca, "a_name": nodes_by_id[ca]["name"] if ca in nodes_by_id else clean_text(ca_raw),
            "b": cb, "b_name": nodes_by_id[cb]["name"] if cb in nodes_by_id else clean_text(cb_raw),
            "reason": clean_text(raw.get("reason") or "conflicting statements kept unreconciled"),
            "decision": "kept_unresolved",
            "scope": scope,
            "statements": statements,
            "sources": verified_sources,
            "flags": flags,
            "notes": clean_text(raw.get("notes") or ""),
        })

    cross_candidates = []
    for ident in sorted(node_id_by_ident):
        ids = sorted(set(node_id_by_ident[ident]), key=lambda x: _num_suffix(x, "N"))
        if len(ids) < 2:
            continue
        cross = False
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                sx = set(nodes_by_id[ids[x]]["sources"])
                sy = set(nodes_by_id[ids[y]]["sources"])
                if not (sx & sy) or sx != sy:
                    cross = True
        if not cross:
            continue
        display = ident
        for cand_name in [nodes_by_id[i]["name"] for i in ids] + [a for i in ids for a in nodes_by_id[i]["aliases"]]:
            if identity_name(cand_name) == ident:
                display = cand_name
                break
        cross_candidates.append({
            "name": display, "identity": ident, "node_ids": ids,
            "sources": sorted({s for i in ids for s in nodes_by_id[i]["sources"]}, key=lambda s: (source_order.get(s, 10 ** 6), s)),
            "status": "not_merged_by_default",
            "reason": "same surface form appears on separate nodes; this alone is not identity evidence. Add a qualified merge claim with definition/cross-reference evidence if it is truly the same object, otherwise keep them apart.",
        })

    query_specs = compile_query_specs(claims.get("queries") or [], key_to_node, claim_to_edge)
    graph = {
        "schema": GRAPH_SCHEMA,
        "topic": clean_text(claims.get("topic") or ""),
        "corpus_digest": corpus.get("stats", {}).get("digest", corpus_digest(corpus)),
        "entity_types": entity_types,
        "relation_types": relation_types,
        "sources": [dict(s) for s in corpus["sources"]],
        "nodes": nodes_out,
        "edges": edges_out,
        "merges": merges_out,
        "non_merges": non_merges_out,
        "refused_merges": refused_out,
        "pending_merges": pending_out,
        "acronym_conflicts": corpus.get("acronym_conflicts") or [],
        "cross_paper_candidates": cross_candidates,
        "not_established": not_established_out,
        "source_conflicts": conflict_out,
        "rejected": rejected,
    }
    degree = {}
    for e in edges_out:
        degree[e["subject"]] = degree.get(e["subject"], 0) + 1
        degree[e["object"]] = degree.get(e["object"], 0) + 1
    for n in nodes_out:
        n["degree"] = degree.get(n["id"], 0)
    graph["uncertainty"] = {
        "pending_merges": [p.get("id") for p in pending_out],
        "not_established": [n["id"] for n in not_established_out],
        "source_conflicts": [c["id"] for c in conflict_out],
        "cross_paper_candidates": [c["identity"] for c in cross_candidates],
        "refused_merges": [r.get("id") for r in refused_out],
        "rejected_claims": len(rejected),
        "flags": sorted({f for n in nodes_out for m in n["mentions"] for f in m.get("flags", [])} | {f for e in edges_out for f in e.get("flags", [])} | {f for c in conflict_out for f in c.get("flags", [])}),
    }
    query_results = run_queries(graph, query_specs)
    graph["queries"] = query_results
    graph["stats"] = {
        "sources": len(graph["sources"]),
        "paragraphs": len(corpus["paragraphs"]),
        "node_claims": len(raw_nodes),
        "relation_claims": len(claims.get("relations") or []),
        "nodes": len(nodes_out),
        "mentions": sum(len(n["mentions"]) for n in nodes_out),
        "edges": len(edges_out),
        "merges_applied": len(merges_out),
        "non_merges": len(non_merges_out),
        "refused_merges": len(refused_out),
        "pending_merges": len(pending_out),
        "rejected_claims": len(rejected),
        "cross_paper_candidates": len(cross_candidates),
        "source_conflicts": len(conflict_out),
        "queries": len(query_results),
        "queries_by_status": {s: sum(1 for q in query_results if q["status"] == s) for s in sorted({q["status"] for q in query_results})},
    }
    if update is not None:
        graph["update"] = update
    return _clean_private(graph)


def _md(value):
    return clean_text(value).replace("|", "\\|")


def _join(values, sep="; "):
    return sep.join(str(v) for v in (values or []) if str(v))


def dumps_json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def write_outputs(graph, outdir):
    """Write graph.json, queries.json, nodes.csv, edges.csv and report.md."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    files = {}

    def _write(name, text):
        path = outdir / name
        path.write_text(text, encoding="utf8", newline="\n")
        files[name] = len(text.encode("utf8"))

    _write("graph.json", dumps_json(graph))
    _write("queries.json", dumps_json({"schema": "reading-kg-queries/1", "queries": graph.get("queries", [])}))
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["id", "name", "type", "aliases", "sources", "mention_count", "degree", "first_source", "first_paragraph", "flags"])
    for n in graph.get("nodes", []):
        first = n["mentions"][0] if n.get("mentions") else {}
        flags = sorted({f for m in n.get("mentions", []) for f in m.get("flags", [])})
        writer.writerow([n["id"], n["name"], n["type"], _join(n.get("aliases"), "; "), _join(n.get("sources"), "; "), len(n.get("mentions", [])), n.get("degree", 0), first.get("source_id", ""), first.get("paragraph_id", ""), _join(flags, "; ")])
    _write("nodes.csv", buf.getvalue())
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["id", "type", "subject", "object", "subject_name", "object_name", "source_id", "paragraph_id", "quote", "char_start", "char_end", "match", "attribution", "strength", "condition", "flags", "claim_ids"])
    for e in graph.get("edges", []):
        writer.writerow([e["id"], e["type"], e["subject"], e["object"], e.get("subject_name", ""), e.get("object_name", ""), e.get("source_id", ""), e.get("paragraph_id", ""), e.get("quote", ""), e.get("char_start", ""), e.get("char_end", ""), e.get("match", ""), e.get("attribution", ""), e.get("strength", ""), e.get("condition") or "", _join(e.get("flags"), "; "), _join(e.get("claim_ids"), "; ")])
    _write("edges.csv", buf.getvalue())
    _write("report.md", render_report(graph))
    return files


def render_report(graph):
    lines = []
    stats = graph.get("stats", {})
    lines.append("# reading-kg report%s" % (": " + _md(graph.get("topic")) if graph.get("topic") else ""))
    lines.append("")
    lines.append("Evidence locations use paragraph ids of the supplied materials, not PDF page numbers. Quotes are verbatim spans of the cited paragraph.")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    lines.append("| source_id | role | doi | title | authors | license | hash_match |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- |")
    for s in graph.get("sources", []):
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (_md(s.get("source_id")), _md(s.get("role")), _md(s.get("doi")), _md(s.get("title")), _md(_join(s.get("authors"), "; ")), _md(s.get("license")), s.get("hash_match")))
    lines.append("")
    lines.append("## Counts")
    lines.append("")
    for key in ("sources", "paragraphs", "node_claims", "relation_claims", "nodes", "mentions", "edges", "merges_applied", "non_merges", "refused_merges", "pending_merges", "rejected_claims", "cross_paper_candidates", "source_conflicts", "queries"):
        if key in stats:
            lines.append("- %s: %s" % (key, stats[key]))
    lines.append("")
    lines.append("## Nodes")
    lines.append("")
    lines.append("| id | name | type | aliases | sources | mentions |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for n in graph.get("nodes", []):
        mentions = "<br>".join("%s/%s \"%s\" (%s)" % (_md(m.get("source_id")), _md(m.get("paragraph_id")), _md(m.get("quote")), _md(m.get("match"))) for m in n.get("mentions", []))
        lines.append("| %s | %s | %s | %s | %s | %s |" % (n["id"], _md(n["name"]), _md(n["type"]), _md(_join(n.get("aliases"), "; ")), _md(_join(n.get("sources"), "; ")), mentions))
    for n in graph.get("nodes", []):
        if n.get("dropped_aliases"):
            lines.append("- %s dropped alias(es) not found in their cited paper: %s" % (n.get("id"), _md(_join(n.get("dropped_aliases"), ", "))))
    lines.append("")
    lines.append("## Edges")
    lines.append("")
    lines.append("| id | type | subject | object | paper/paragraph | strength | attribution | condition | quote |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for e in graph.get("edges", []):
        lines.append("| %s | %s | %s | %s | %s/%s | %s | %s | %s | %s |" % (e["id"], _md(e.get("type")), _md(e.get("subject_name")), _md(e.get("object_name")), _md(e.get("source_id")), _md(e.get("paragraph_id")), _md(e.get("strength")), _md(e.get("attribution")), _md(e.get("condition") or ""), _md(e.get("quote"))))
    lines.append("")
    lines.append("## Applied merges")
    lines.append("")
    for m in graph.get("merges", []):
        ev = m.get("evidence") or {}
        loc = "%s/%s" % (ev.get("source_id"), ev.get("paragraph_id")) if ev.get("paragraph_id") else (ev.get("basis") or "automatic")
        lines.append("- %s%s: %s -> %s | basis_kind=%s | %s | evidence=%s" % (m.get("id"), " (auto)" if m.get("automatic") else "", _md(_join(m.get("members"), ", ")), _md(_join(m.get("node_ids"), ", ")), _md(m.get("basis_kind")), _md(m.get("basis")), _md(loc)))
        if ev.get("quote"):
            lines.append("  - quote: \"%s\"" % _md(ev.get("quote")))
    lines.append("")
    lines.append("## Kept separate / conflicts")
    lines.append("")
    for m in graph.get("non_merges", []):
        lines.append("- %s%s: nodes=%s | %s | %s" % (m.get("id"), " (auto)" if m.get("automatic") else "", _md(_join(m.get("node_ids"), ", ")), _md(m.get("reason")), _md(m.get("basis_kind") or m.get("kind"))))
        ev = m.get("evidence") or {}
        if ev.get("quote"):
            lines.append("  - evidence: %s/%s \"%s\"" % (_md(ev.get("source_id")), _md(ev.get("paragraph_id")), _md(ev.get("quote"))))
        for exp in m.get("expansions") or []:
            lines.append("  - expansion: %s (%s/%s) \"%s\"" % (_md(exp.get("expansion")), _md(exp.get("source_id")), _md(exp.get("paragraph_id")), _md(exp.get("quote"))))
    lines.append("")
    lines.append("## Source conflicts (kept unresolved)")
    lines.append("")
    for c in graph.get("source_conflicts", []):
        lines.append("- %s [%s] scope=%s: %s -- %s | decision=%s" % (c.get("id"), _md(c.get("kind")), _md(c.get("scope")), _md(c.get("a_name")), _md(c.get("b_name")), _md(c.get("decision"))))
        lines.append("  - topic: %s | reason: %s" % (_md(c.get("topic")), _md(c.get("reason"))))
        for st in c.get("statements", []):
            if st.get("quote"):
                lines.append("  - statement %s: %s/%s \"%s\"" % (st.get("index"), _md(st.get("source_id")), _md(st.get("paragraph_id")), _md(st.get("quote"))))
            else:
                lines.append("  - statement %s: unverified claimed_quote \"%s\"" % (st.get("index"), _md(st.get("claimed_quote"))))
    if not graph.get("source_conflicts"):
        lines.append("- none")
    lines.append("")
    lines.append("## Refused merges")
    lines.append("")
    for m in graph.get("refused_merges", []):
        lines.append("- %s: members=%s | reason=%s | %s" % (m.get("id"), _md(_join(m.get("members"), ", ")), _md(m.get("reason")), _md(_join(m.get("diagnostics"), "; "))))
    lines.append("")
    lines.append("## Pending merges")
    lines.append("")
    for m in graph.get("pending_merges", []):
        lines.append("- %s: members=%s | reason=%s" % (m.get("id"), _md(_join(m.get("members"), ", ")), _md(m.get("reason"))))
    lines.append("")
    lines.append("## Cross-paper candidates (not merged by default)")
    lines.append("")
    for c in graph.get("cross_paper_candidates", []):
        lines.append("- \"%s\": nodes=%s sources=%s | %s" % (_md(c.get("name")), _md(_join(c.get("node_ids"), ", ")), _md(_join(c.get("sources"), ", ")), _md(c.get("reason"))))
    lines.append("")
    lines.append("## Open questions (not established)")
    lines.append("")
    for n in graph.get("not_established", []):
        lines.append("- %s: %s -- %s | %s | %s/%s | evidence=%s" % (n.get("id"), _md(n.get("a_name")), _md(n.get("b_name")), _md(n.get("reason")), _md(n.get("source_id")), _md(n.get("paragraph_id")), _md(n.get("evidence_status"))))
        if n.get("quote"):
            lines.append("  - quote: \"%s\"" % _md(n.get("quote")))
    lines.append("")
    lines.append("## Rejected claims")
    lines.append("")
    for r in graph.get("rejected", []):
        lines.append("- %s %s: %s | %s" % (r.get("claim"), _md(r.get("id")), _md(r.get("reason")), _md(_join(r.get("diagnostics"), "; "))))
    lines.append("")
    lines.append("## Queries")
    lines.append("")
    for q in graph.get("queries", []):
        lines.append("### %s [%s] %s" % (q.get("id"), q.get("type"), _md(q.get("ask"))))
        lines.append("")
        lines.append("- status: %s" % q.get("status"))
        if q.get("params"):
            lines.append("- params: %s" % _md(json.dumps(q.get("params"), ensure_ascii=False, sort_keys=True)))
        res = q.get("result") or {}
        if q.get("type") == "neighbors":
            lines.append("- node: %s (%s)" % (res.get("node"), _md(res.get("node_name"))))
            for row in res.get("edges", []):
                lines.append("  - %s %s %s | %s | %s/%s | strength=%s attribution=%s" % (row.get("edge"), row.get("direction"), _md(row.get("neighbor_name")), row.get("type"), row.get("source_id"), row.get("paragraph_id"), row.get("strength"), row.get("attribution")))
                lines.append("    - quote: \"%s\"" % _md(row.get("quote")))
        elif q.get("type") == "search":
            for row in res.get("nodes", []):
                lines.append("  - node %s %s (%s)" % (row.get("node"), _md(row.get("name")), _md(_join(row.get("sources"), ", "))))
            for row in res.get("edges", []):
                lines.append("  - edge %s %s: %s -> %s (%s/%s)" % (row.get("edge"), row.get("type"), _md(row.get("subject_name")), _md(row.get("object_name")), row.get("source_id"), row.get("paragraph_id")))
                lines.append("    - quote: \"%s\"" % _md(row.get("quote")))
        elif q.get("type") == "cross_paper":
            for cand in res.get("matched_nodes", []):
                lines.append("  - node %s %s | type=%s | cross_paper=%s | works=%s" % (cand.get("node"), _md(cand.get("name")), cand.get("type"), cand.get("cross_paper"), _md(_join(cand.get("distinct_works"), "; "))))
                for src in cand.get("sources", []):
                    lines.append("    - %s doi=%s title=%s mentions=%d" % (src.get("source_id"), _md(src.get("doi")), _md(src.get("title")), len(src.get("mentions", []))))
        elif q.get("type") == "undetermined":
            for item in res.get("not_established", []):
                lines.append("  - not_established %s: %s -- %s (%s/%s)" % (item.get("id"), _md(item.get("a_name")), _md(item.get("b_name")), item.get("source_id"), item.get("paragraph_id")))
                lines.append("    - reason: %s" % _md(item.get("reason")))
                if item.get("quote"):
                    lines.append("    - quote: \"%s\"" % _md(item.get("quote")))
            for item in res.get("pending_merges", []):
                lines.append("  - pending_merge %s" % item.get("id"))
            for item in res.get("cross_paper_candidates", []):
                lines.append("  - cross_paper_candidate %s -> %s" % (_md(item.get("name")), _md(_join(item.get("node_ids"), ", "))))
        elif q.get("type") == "evidence":
            rec = res.get("record") or {}
            if res.get("kind") == "edge":
                lines.append("  - edge %s %s: %s -> %s | %s | %s/%s" % (rec.get("id"), rec.get("type"), rec.get("subject"), rec.get("object"), rec.get("strength"), rec.get("source_id"), rec.get("paragraph_id")))
                lines.append("    - quote: \"%s\"" % _md(rec.get("quote")))
            else:
                lines.append("  - node %s %s" % (rec.get("id"), _md(rec.get("name"))))
        else:
            for key in sorted(res):
                lines.append("  - %s: %s" % (key, _md(json.dumps(res[key], ensure_ascii=False)[:300])))
        if q.get("undetermined"):
            lines.append("- undetermined items: %d" % len(q.get("undetermined")))
        for note in q.get("notes", []):
            lines.append("- note: %s" % _md(note))
        lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append("- Evidence locations are paragraph ids of the supplied materials, not PDF page numbers.")
    lines.append("- Inline formulas and subscripts may be linearized in the supplied text; quotes are verbatim spans of the cited paragraph.")
    lines.append("- No images, supplementary files or raw clinical/experimental data are inferred; unreported items stay in the open-question and uncertainty lists.")
    lines.append("- Cross-paper merges are applied only with explicit evidence (definition, cross-reference, shared DOI or same-paper context); same generic terms stay separate.")
    lines.append("")
    return "\n".join(lines)
