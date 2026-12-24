"""Derivation support: formula dependency graph and derivation-step validation.

Deterministic, offline helpers that connect formulas into a reasoning chain and
check declared derivation steps against the extracted formulas and symbol table.
"""
from __future__ import annotations

from eq_core import TOOL, VERSION, EqError, canon, diag, norm_space, sha256_text
from eq_eval import CONSTANTS, _keys_in

STEP_TEXT_FIELDS = ("assumptions", "approximations", "boundary_conditions")
LATEX_GREEK = {"\\alpha": "α", "\\beta": "β", "\\gamma": "γ", "\\delta": "δ", "\\epsilon": "ε",
               "\\varepsilon": "ε", "\\zeta": "ζ", "\\eta": "η", "\\theta": "θ", "\\iota": "ι",
               "\\kappa": "κ", "\\lambda": "λ", "\\mu": "μ", "\\nu": "ν", "\\xi": "ξ", "\\pi": "π",
               "\\rho": "ρ", "\\sigma": "σ", "\\tau": "τ", "\\upsilon": "υ", "\\phi": "φ",
               "\\varphi": "φ", "\\chi": "χ", "\\psi": "ψ", "\\omega": "ω", "\\Gamma": "Γ",
               "\\Delta": "Δ", "\\Theta": "Θ", "\\Lambda": "Λ", "\\Xi": "Ξ", "\\Pi": "Π",
               "\\Sigma": "Σ", "\\Phi": "Φ", "\\Psi": "Ψ", "\\Omega": "Ω", "\\Omega": "Ω"}


def _norm_symbol(sym):
    s = str(sym).strip()
    if s in LATEX_GREEK:
        return LATEX_GREEK[s]
    for prefix in ("\\mathrm{", "\\text{", "\\operatorname{", "\\mathit{"):
        if s.startswith(prefix) and s.endswith("}"):
            return s[len(prefix):-1].strip()
    if len(s) > 2 and s.startswith("{") and s.endswith("}"):
        return s[1:-1].strip()
    return s


def _formula_aliases(node, position):
    sid = node["source_id"]
    label = (node.get("label") or "").strip()
    keys = {sid, f"formula-{position:04d}", f"formula-{position}"}
    core = label.strip("()[]{}. ").strip()
    if core:
        keys.update({label, core, f"({core})", f"eq-{core}", f"eq{core}", f"eq-{core.lower()}"})
        try:
            keys.add(f"eq-{int(core):04d}")
            keys.add(f"eq-{int(core)}")
        except ValueError:
            pass
    return {k.lower() for k in keys if k}


def _lhs_symbol(ast):
    if isinstance(ast, dict) and ast.get("k") == "rel" and ast.get("op") == "=":
        left = ast.get("a")
        if isinstance(left, dict) and left.get("k") == "sym":
            return left.get("key")
    return None


def _symbol_keys(symbols_doc):
    keys = set()
    if not isinstance(symbols_doc, dict):
        return keys
    table = symbols_doc.get("symbols")
    if isinstance(table, list):
        for entry in table:
            if isinstance(entry, dict) and isinstance(entry.get("symbol"), str):
                keys.add(entry["symbol"].strip())
    elif isinstance(table, dict):
        for key in table:
            if isinstance(key, str):
                keys.add(key.strip())
    return keys


def _as_text_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, list):
        return [str(v).strip() for v in value if isinstance(v, (str, int, float)) and str(v).strip()]
    return []


def build_dependency_graph(formulas):
    if not isinstance(formulas, dict) or not isinstance(formulas.get("equations"), list):
        raise EqError("E_BAD_FORMULAS", "formulas document must come from extract (missing equations list)")
    nodes = []
    seen = set()
    for eq in formulas["equations"]:
        if not isinstance(eq, dict):
            continue
        sid = eq.get("source_id")
        if not isinstance(sid, str) or not sid or sid in seen:
            continue
        seen.add(sid)
        ast = eq.get("ast")
        defines = _lhs_symbol(ast)
        uses_all = _keys_in(ast) if isinstance(ast, dict) else set()
        uses = sorted(u for u in uses_all if u != defines and u not in CONSTANTS)
        nodes.append({"source_id": sid, "label": eq.get("label") or "", "defines": defines,
                      "uses": uses, "depends_on": []})
    by_def = {}
    for idx, node in enumerate(nodes):
        if node["defines"] and node["defines"] not in by_def:
            by_def[node["defines"]] = idx
    edge_count = 0
    for idx, node in enumerate(nodes):
        for sym in node["uses"]:
            dep_idx = by_def.get(sym)
            if dep_idx is not None and dep_idx != idx:
                node["depends_on"].append({"source_id": nodes[dep_idx]["source_id"], "via_symbol": sym})
                edge_count += 1
    index_of = {n["source_id"]: i for i, n in enumerate(nodes)}
    indeg = [0] * len(nodes)
    children = [[] for _ in nodes]
    for idx, node in enumerate(nodes):
        for dep in node["depends_on"]:
            d_idx = index_of[dep["source_id"]]
            children[d_idx].append(idx)
            indeg[idx] += 1
    ready = sorted(i for i in range(len(nodes)) if indeg[i] == 0)
    order = []
    while ready:
        cur = ready.pop(0)
        order.append(nodes[cur]["source_id"])
        for nxt in sorted(children[cur]):
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
        ready.sort()
    cycles = []
    if len(order) < len(nodes):
        remaining = {nodes[i]["source_id"] for i in range(len(nodes)) if indeg[i] > 0}
        graph = {n["source_id"]: sorted(d["source_id"] for d in n["depends_on"] if d["source_id"] in remaining)
                 for n in nodes if n["source_id"] in remaining}
        start = sorted(remaining)[0]
        path = []
        seen_pos = {}
        cur = start
        for _ in range(len(nodes) + 1):
            if cur in seen_pos:
                cycles.append(path[seen_pos[cur]:] + [cur])
                break
            seen_pos[cur] = len(path)
            path.append(cur)
            nxts = graph.get(cur, [])
            if not nxts:
                break
            cur = nxts[0]
    return {"nodes": nodes, "order": order, "cycles": cycles, "acyclic": len(order) == len(nodes),
            "edge_count": edge_count,
            "defines_map": {sym: nodes[i]["source_id"] for sym, i in sorted(by_def.items())}}


def check_steps(steps_doc, formulas, symbols_doc=None):
    if isinstance(steps_doc, list):
        raw_steps = steps_doc
    elif isinstance(steps_doc, dict) and isinstance(steps_doc.get("steps"), list):
        raw_steps = steps_doc["steps"]
    else:
        raise EqError("E_BAD_STEPS", "derivation steps document must be a list or an object with a 'steps' list")
    graph = build_dependency_graph(formulas)
    by_source = {n["source_id"]: n for n in graph["nodes"]}
    known_symbols = _symbol_keys(symbols_doc)
    known_norm = {_norm_symbol(k) for k in known_symbols}
    findings = []
    steps = []
    seen_ids = set()

    def add(code, severity, step_id, message, **extra):
        rec = {"code": code, "severity": severity, "step_id": step_id, "message": message}
        rec.update(extra)
        findings.append(rec)

    alias_map = {}
    for pos, node in enumerate(graph["nodes"], 1):
        for key in _formula_aliases(node, pos):
            alias_map.setdefault(key, node["source_id"])
    for idx, raw in enumerate(raw_steps):
        if not isinstance(raw, dict):
            add("E_STEP_BAD", "error", f"step-{idx + 1:02d}", "each derivation step must be an object")
            continue
        step_id = str(raw.get("id") or f"step-{idx + 1:02d}")
        if step_id in seen_ids:
            add("W_DUPLICATE_STEP", "warning", step_id, f"duplicate step id {step_id!r}")
        seen_ids.add(step_id)
        claim = norm_space(str(raw.get("claim") or ""))
        if not claim:
            add("E_MISSING_CLAIM", "error", step_id, "step has no claim text")
        uses = _as_text_list(raw.get("uses_formulas"))
        if not uses:
            add("W_NO_FORMULA_LINK", "warning", step_id, "step does not cite any formula via uses_formulas")
        resolved = []
        for fid in uses:
            if fid in by_source:
                resolved.append(fid)
                continue
            canon_id = alias_map.get(fid.strip().lower())
            if canon_id is not None:
                resolved.append(canon_id)
            else:
                add("E_UNKNOWN_FORMULA", "error", step_id,
                    f"uses_formulas cites unknown formula {fid!r}", source_id=fid)
        uses = resolved
        declared_symbols = _as_text_list(raw.get("symbols"))
        if symbols_doc is not None:
            for sym in declared_symbols:
                if sym not in known_symbols and _norm_symbol(sym) not in known_norm:
                    add("W_STEP_SYMBOL_UNKNOWN", "warning", step_id,
                        f"symbol {sym!r} is not in the symbol table", symbol=sym)
        formulas_allowed = set()
        for fid in uses:
            node = by_source.get(fid)
            if node is not None:
                if node.get("defines"):
                    formulas_allowed.add(node["defines"])
                formulas_allowed.update(node.get("uses") or [])
        allowed_norm = {_norm_symbol(x) for x in formulas_allowed}
        if declared_symbols and uses and formulas_allowed:
            for sym in declared_symbols:
                if sym not in formulas_allowed and _norm_symbol(sym) not in allowed_norm:
                    add("W_STEP_SYMBOL_UNUSED", "warning", step_id,
                        f"symbol {sym!r} is not used by the linked formulas", symbol=sym)
        justification = norm_space(str(raw.get("justification") or ""))
        if not justification:
            add("W_NO_JUSTIFICATION", "warning", step_id, "step has no justification (how the claim follows)")
        locator = norm_space(str(raw.get("locator") or ""))
        if not locator:
            add("W_NO_LOCATOR", "warning", step_id, "step has no locator (where in the paper this step appears)")
        if raw.get("approximate") is True and not _as_text_list(raw.get("assumptions")):
            add("W_APPROX_NO_ASSUMPTION", "warning", step_id,
                "step is marked approximate but lists no assumptions")
        rec = {"id": step_id, "claim": claim, "uses_formulas": uses, "symbols": declared_symbols,
               "justification": justification, "locator": locator,
               "approximate": bool(raw.get("approximate"))}
        for field in STEP_TEXT_FIELDS:
            rec[field] = _as_text_list(raw.get(field))
        steps.append(rec)
    counts = {"error": sum(1 for f in findings if f["severity"] == "error"),
              "warning": sum(1 for f in findings if f["severity"] == "warning")}
    if counts["error"]:
        status = "errors"
    elif counts["warning"]:
        status = "warnings"
    else:
        status = "consistent"
    out = {"count": len(steps), "steps": steps, "findings": findings, "counts": counts, "status": status}
    out["digest"] = sha256_text(canon({"steps": steps, "findings": findings}))
    return out


def run_derive(formulas, symbols_doc=None, steps_doc=None):
    graph = build_dependency_graph(formulas)
    if steps_doc is None:
        steps = {"count": 0, "steps": [], "findings": [], "counts": {"error": 0, "warning": 0},
                 "status": "not_provided"}
    else:
        steps = check_steps(steps_doc, formulas, symbols_doc)
    counts = {"formula_count": len(graph["nodes"]), "edge_count": graph["edge_count"],
              "cycle_count": len(graph["cycles"]), "step_count": steps["count"],
              "step_warnings": steps["counts"]["warning"], "step_errors": steps["counts"]["error"]}
    status = "graph_only" if steps_doc is None else steps["status"]
    payload = {"graph": graph, "steps": steps}
    return {"tool": TOOL, "version": VERSION, "status": status, "counts": counts,
            "graph": graph, "steps": steps, "digest": sha256_text(canon(payload))}
