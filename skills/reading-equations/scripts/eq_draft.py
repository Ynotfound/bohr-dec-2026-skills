"""Auto-draft honest, evidence-linked work files when the user has not written them.

Drafts symbols.json, checks.json and derivation.json purely from the provided
input materials. Every drafted item keeps a locator back to the source line or
equation it came from; definitions not explicitly stated stay marked
inferred/unspecified so they are never presented as published definitions.
"""
from __future__ import annotations

import csv
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from eq_core import TOOL, VERSION, EqError, norm_space
from eq_eval import CONSTANTS, NUMERIC_RELATIONS, _keys_in
from eq_units import UnitError, parse_unit

TEXT_SUFFIXES = (".xml", ".txt", ".tex", ".md", ".html", ".htm")
DATA_SUFFIXES = (".csv", ".tsv")
XML_START = re.compile(r"^<\?xml|^<[A-Za-z][\w:.-]*(\s|>)")
FORMULA_BLOCK_RE = re.compile(
    r"<(?P<p>(?:[A-Za-z_][\w.-]*:)?(?:disp-formula|inline-formula|formula|math|alternatives|tex-math))\b"
    r"[\s\S]*?</(?P=p)>", re.I)
BLOCK_SPLIT_RE = re.compile(
    r"(?i)<\s*/?\s*(?:title|p|abstract|caption|label|td|th|list-item|term|def|para|section-title|fig|"
    r"table-wrap-footnote|li|h[1-6]|table-wrap)\b[^>]*>")
TAG_STRIP_RE = re.compile(r"<[^>]{0,4000}>")
GREEK_NAMES = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ",
    "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ",
    "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ",
    "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω"}
STOP_WORDS = {"and", "at", "for", "in", "of", "the", "which", "is", "are", "to", "with", "by", "from",
              "approximately", "approx", "respectively", "range", "values", "value", "that", "this",
              "where", "when", "per", "as", "on", "a", "an", "or", "was", "were", "be", "has", "have"}
UNIT_RE = r"[A-Za-zµμΩÅ°%][A-Za-z0-9µμΩÅ°%/*^·⁻⁰¹²³⁴⁵⁶⁷⁸⁹\-\s]{0,22}"
NUM_RE = r"[+\-−]?\d+(?:\.\d+)?(?:[eE][+\-−]?\d+)?"
BAD_CLAUSE_RE = re.compile(
    r"^(?:written|shown|plotted|listed|summari[sz]ed|described|illustrated|calculated|computed|estimated|"
    r"obtained|defined\s+(?:in|by)\s+(?:eq|equation)|given\s+(?:in|by)\s+(?:eq|equation)|used|taken|set|"
    r"denoted\s+by\s+(?:eq|equation)|proportional|reported\s+(?:in|as)|shown\s+(?:in|as))", re.I)


def _norm_value(num, exp=None):
    text = str(num).replace("−", "-").replace("–", "-").replace(" ", "")
    if exp is not None:
        text += "e" + str(exp).replace("−", "-").replace("–", "-").replace(" ", "")
    try:
        Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return text


def _clean_unit(text):
    if not isinstance(text, str):
        return None
    raw = text.replace("−", "-").strip(" .,;:")
    if not raw or not re.search(r"[A-Za-zµμΩÅ°%]", raw):
        return None
    tokens = re.split(r"\s+", raw)[:4]
    while tokens:
        first_bad = None
        for i, tok in enumerate(tokens):
            if tok.strip(".,;:").lower() in STOP_WORDS:
                first_bad = i
                break
        if first_bad is not None:
            tokens = tokens[:first_bad]
            continue
        cand = " ".join(tokens).strip(" .,;:")
        if not cand:
            return None
        try:
            parse_unit(cand)
            return cand
        except UnitError:
            tokens = tokens[:-1]
    return None


def symbol_variants(symbol):
    s = str(symbol).strip().strip("$")
    if not s:
        return []
    cands = {s}
    if "_" in s and not s.startswith("\\") and "{" not in s:
        base, _, sub = s.partition("_")
        if base and sub:
            cands.add(base + " " + sub)
    if s.startswith("\\"):
        core = s[1:]
        name = re.split(r"[_{ ]", core, 1)[0]
        mapped = GREEK_NAMES.get(name) or GREEK_NAMES.get(name.lower())
        if mapped:
            rest = core[len(name):].replace("{", "").replace("}", "")
            cands.add(mapped + rest)
    if "_{" in s or "^{" in s:
        cands.add(s.replace("_{", "_").replace("^{", "^").replace("}", ""))
    return sorted((c for c in cands if c), key=lambda x: (-len(x), x))


def _symbol_body(symbol):
    variants = symbol_variants(symbol)
    if not variants:
        return None
    return "(?:" + "|".join(re.escape(v) for v in variants) + ")"


def _looks_xml_text(text):
    return bool(XML_START.match(text.lstrip()[:512]))


def _looks_xml(path):
    try:
        with open(path, "rb") as handle:
            head = handle.read(512)
    except OSError:
        return False
    return _looks_xml_text(head.decode("utf-8-sig", "ignore"))


def _read_lenient(path, limit=1500000):
    try:
        raw = path.read_bytes()[:limit]
    except OSError:
        return ""
    return raw.decode("utf-8-sig", "replace")


def _strip_markup(segment):
    text = TAG_STRIP_RE.sub(" ", segment)
    try:
        import html as _html
        text = _html.unescape(text)
    except Exception:
        pass
    return re.sub(r"\s+", " ", text).strip()


def _plain_segments(path, rel):
    suffix = path.suffix.lower()
    text = _read_lenient(path)
    if not text.strip():
        return []
    markup = suffix in (".xml", ".html", ".htm") or (suffix == ".txt" and _looks_xml(path))
    if markup:
        body = text
        for _ in range(3):
            stripped = FORMULA_BLOCK_RE.sub(" ", body)
            if stripped == body:
                break
            body = stripped
        raw_segments = BLOCK_SPLIT_RE.split(body)
    else:
        raw_segments = re.split(r"\n\s*\n", text)
        if len(raw_segments) < 3:
            raw_segments = text.splitlines()
    out = []
    seg_no = 0
    for raw in raw_segments:
        parts = [raw[i:i + 3000] for i in range(0, len(raw), 3000)] if len(raw) > 3500 else [raw]
        for chunk in parts:
            plain = _strip_markup(chunk) if markup else re.sub(r"\s+", " ", chunk).strip()
            if len(plain) < 4:
                continue
            seg_no += 1
            out.append((rel, f"{rel}#seg-{seg_no}", plain))
    return out


def _resolve_symbol(raw, known):
    if not isinstance(raw, str):
        return None
    text = raw.strip().strip("$")
    if text in known:
        return text
    for sym in sorted(known):
        try:
            if text in symbol_variants(sym):
                return sym
        except Exception:
            continue
    return None


def _csv_rows(path, rel, known):
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return []
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    rows = [r for r in csv.reader(text.splitlines(), delimiter=delim) if any(c.strip() for c in r)]
    if len(rows) < 2:
        return []
    header = [c.strip().lower() for c in rows[0]]

    def find(keys):
        for i, name in enumerate(header):
            if any(k in name for k in keys):
                return i
        return None

    si = find(("symbol", "sym", "variable", "quantity", "parameter", "name"))
    vi = find(("value", "val", "number", "numeric"))
    ui = find(("unit",))
    if si is None or vi is None:
        return []
    out = []
    for n, row in enumerate(rows[1:], 2):
        if max(si, vi) >= len(row):
            continue
        sym = _resolve_symbol(row[si], known)
        val = _norm_value(row[vi].strip())
        if sym is None or val is None:
            continue
        unit = _clean_unit(row[ui]) if ui is not None and ui < len(row) else None
        out.append({"symbol": sym, "value": val, "unit": unit, "locator": f"{rel}#row-{n}",
                    "quote": " | ".join(c.strip() for c in row if c.strip())[:200]})
    return out


def _gather_text(formulas, input_root):
    input_root = Path(input_root)
    if input_root.is_file():
        input_root = input_root.parent
    known = sorted(formulas.get("symbols", {}).keys()) if isinstance(formulas, dict) else []
    src = formulas.get("source") if isinstance(formulas, dict) else None
    formula_files = {src.get("file")} if isinstance(src, dict) and isinstance(src.get("file"), str) else set()
    segments, rows = [], []
    if not input_root.is_dir():
        return segments, rows
    files = sorted((f for f in input_root.rglob("*") if f.is_file() and not f.is_symlink()),
                   key=lambda x: x.relative_to(input_root).as_posix())
    for path in files:
        rel = path.relative_to(input_root).as_posix()
        if rel in ("case.json", "task.md") or rel.endswith("/task.md") or rel in formula_files:
            continue
        suffix = path.suffix.lower()
        if suffix in DATA_SUFFIXES:
            rows.extend(_csv_rows(path, rel, known))
            continue
        if suffix not in TEXT_SUFFIXES:
            continue
        segments.extend(_plain_segments(path, rel))
    return segments, rows


def _contexts_for(symbol, segments, max_items=4):
    body = _symbol_body(symbol)
    if not body:
        return []
    rx = re.compile(r"(?<![A-Za-z0-9_])" + body + r"(?![A-Za-z0-9_])")
    out = []
    for rel, locator, plain in segments:
        if len(out) >= max_items:
            break
        m = rx.search(plain)
        if not m:
            continue
        start = max(0, m.start() - 120)
        end = min(len(plain), m.end() + 200)
        snippet = ("…" if start > 0 else "") + plain[start:end].strip() + ("…" if end < len(plain) else "")
        out.append({"file": rel, "locator": locator, "offset": m.start(), "snippet": snippet})
    return out


def _assignments_for(symbol, segments, rows):
    body = _symbol_body(symbol)
    if not body:
        return {"status": "missing", "found": []}
    rx = re.compile(r"(?<![A-Za-z0-9_])" + body + r"\s*(?:=|≈|≃|~|:=)\s*"
                    r"(" + NUM_RE + r")(?:\s*(?:×|x|X|\*|·)\s*10\s*(?:\^|\*\*)?\s*\(?\s*([+\-−]?\d+)\s*\)?)?"
                    r"(?:\s+(" + UNIT_RE + r"))?")
    found = []
    for rel, locator, plain in segments:
        for m in rx.finditer(plain):
            val = _norm_value(m.group(1), m.group(2))
            if val is None:
                continue
            unit = _clean_unit(m.group(3)) if m.group(3) else None
            start = max(0, m.start() - 60)
            end = min(len(plain), m.end() + 100)
            found.append({"value": val, "unit": unit, "locator": locator, "file": rel,
                          "quote": plain[start:end].strip()[:200]})
    for row in rows:
        if row.get("symbol") == symbol:
            found.append({"value": row["value"], "unit": row.get("unit"), "locator": row["locator"],
                          "file": row["locator"].split("#", 1)[0], "quote": row.get("quote", "")})
    if not found:
        return {"status": "missing", "found": []}
    by_val = {}
    for item in found:
        by_val.setdefault(Decimal(item["value"]), item)
    if len(by_val) > 1:
        return {"status": "conflict", "found": found,
                "values": sorted(str(v) for v in by_val)}
    units = sorted({item["unit"] for item in found if item.get("unit")})
    unit = units[0] if len(units) == 1 else None
    best = next((item for item in found if item.get("unit") == unit), found[0]) if unit else found[0]
    value = str(next(iter(by_val)))
    return {"status": "ok", "value": value, "unit": unit, "locator": best["locator"],
            "quote": best.get("quote", ""), "found": found, "unit_conflict": len(units) > 1}


def _unit_for(symbol, segments, assignment):
    if assignment.get("status") == "ok" and assignment.get("unit"):
        return assignment["unit"]
    body = _symbol_body(symbol)
    if not body:
        return None
    patterns = (
        r"(?<![A-Za-z0-9_])" + body + r"\s*[\(\[]\s*(?:in\s+|units?\s+of\s+)?(" + UNIT_RE + r")\s*[\)\]]",
        r"(?<![A-Za-z0-9_])" + body + r"\s+(?:is\s+)?(?:in|measured in|expressed in|given in)\s+(" + UNIT_RE + r")",
    )
    cands = set()
    for pat in patterns:
        rx = re.compile(pat)
        for rel, locator, plain in segments:
            m = rx.search(plain)
            if m:
                unit = _clean_unit(m.group(1))
                if unit:
                    cands.add(unit)
                break
    if len(cands) == 1:
        return next(iter(cands))
    return None


def _definition_from_contexts(symbol, contexts):
    body = _symbol_body(symbol)
    if not body:
        return None
    verbs = (r"(?:is defined as|is denot(?:ed|ing)|denotes|represents|stands for|refers to|"
             r"is the|is a|is an)")
    patterns = (
        re.compile(r"(?i)\b(?:where|with|here|in which)\s+" + body + r"\s+" + verbs + r"\s+([^.;\n]{4,220})"),
        re.compile(r"(?i)(?<![A-Za-z0-9_])" + body + r"\s+" + verbs + r"\s+([^.;\n]{4,220})"),
    )
    for ctx in contexts:
        snippet = ctx.get("snippet", "")
        for rx in patterns:
            m = rx.search(snippet)
            if not m:
                continue
            clause = norm_space(m.group(1)).strip(" ,;:…")
            if len(clause) < 4 or not re.match(r"[A-Za-z]", clause):
                continue
            if BAD_CLAUSE_RE.match(clause):
                continue
            return {"text": clause[:220], "file": ctx["file"], "locator": ctx["locator"],
                    "quote": snippet[:240]}
    return None


def draft_symbols(formulas, input_root):
    if not isinstance(formulas, dict) or not isinstance(formulas.get("symbols"), dict):
        raise EqError("E_BAD_FORMULAS", "formulas document must come from extract (missing symbols map)")
    segments, rows = _gather_text(formulas, input_root)
    table = []
    counts = {"stated": 0, "inferred": 0, "common_knowledge": 0, "unspecified": 0}
    for sym in sorted(formulas["symbols"]):
        rec = formulas["symbols"].get(sym) or {}
        eq_ids = [str(x) for x in (rec.get("equations") or [])]
        if sym in CONSTANTS:
            table.append({"symbol": sym, "definition": "builtin mathematical constant " + sym,
                          "unit": "1", "range": "exact mathematical constant",
                          "origin": "common_knowledge",
                          "locator": {"reference": "standard mathematics, builtin constant"}})
            counts["common_knowledge"] += 1
            continue
        contexts = _contexts_for(sym, segments)
        assignment = _assignments_for(sym, segments, rows)
        defn = _definition_from_contexts(sym, contexts)
        entry = {"symbol": sym, "range": "not stated in the provided materials", "source_ids": eq_ids}
        unit = _unit_for(sym, segments, assignment)
        if unit:
            entry["unit"] = unit
        if defn:
            entry["definition"] = defn["text"]
            entry["origin"] = "stated"
            entry["locator"] = {"file": defn["file"], "anchor": defn["locator"], "quote": defn["quote"]}
            counts["stated"] += 1
        elif contexts:
            first = contexts[0]
            entry["definition"] = ("not explicitly defined in the provided materials; nearest context: "
                                   + first["snippet"][:200])
            entry["origin"] = "inferred"
            entry["locator"] = {"file": first["file"], "anchor": first["locator"],
                                "quote": first["snippet"][:240]}
            counts["inferred"] += 1
        else:
            entry["definition"] = ("not defined in the provided materials; symbol appears in: "
                                   + (", ".join(eq_ids) if eq_ids else "parsed formulas"))
            entry["origin"] = "unspecified"
            counts["unspecified"] += 1
        if assignment.get("status") == "conflict":
            entry["value_note"] = ("multiple conflicting explicit values found in the materials; "
                                   "not used for automatic checks")
        elif assignment.get("status") == "ok":
            entry["example_value"] = {"value": assignment["value"], "locator": assignment["locator"]}
            if unit and assignment.get("unit") == unit:
                entry["unit_origin"] = "explicit value statement in the materials"
        table.append(entry)
    return {"tool": TOOL, "version": VERSION, "auto_draft": True,
            "note": ("Auto-drafted symbol table from the provided materials; entries keep origin "
                     "inferred/unspecified unless an explicit definition sentence was matched. "
                     "Verify against the source before citing as published definitions."),
            "origin_counts": counts, "symbols": table}


def draft_checks(formulas, symbols_doc, input_root):
    if not isinstance(formulas, dict) or not isinstance(formulas.get("equations"), list):
        raise EqError("E_BAD_FORMULAS", "formulas document must come from extract (missing equations list)")
    segments, rows = _gather_text(formulas, input_root)
    table_units = {}
    if isinstance(symbols_doc, dict) and isinstance(symbols_doc.get("symbols"), list):
        for item in symbols_doc["symbols"]:
            if isinstance(item, dict) and isinstance(item.get("symbol"), str) and isinstance(item.get("unit"), str):
                table_units[item["symbol"].strip()] = item["unit"]
    values = {}
    for sym in sorted(formulas.get("symbols", {})):
        if sym in CONSTANTS:
            continue
        rec = _assignments_for(sym, segments, rows)
        if rec.get("status") == "ok":
            values[sym] = rec
    checks = []
    skipped = []
    for eq in formulas["equations"]:
        if not isinstance(eq, dict) or not eq.get("eval_ready"):
            continue
        sid = eq.get("source_id")
        ast = eq.get("ast")
        if not isinstance(ast, dict):
            skipped.append({"source_id": sid, "reason": "expression has no parsed AST"})
            continue
        relation = None
        mode = None
        keys = set()
        if ast.get("k") == "rel":
            relation = ast.get("op")
            if relation not in NUMERIC_RELATIONS:
                skipped.append({"source_id": sid, "reason": "relation not numerically comparable: " + str(relation)})
                continue
            left, right = ast.get("a"), ast.get("b")
            if relation == "=" and isinstance(left, dict) and left.get("k") == "sym":
                keys = _keys_in(right) if isinstance(right, dict) else set()
            elif relation == "=":
                mode = "identity"
                if isinstance(left, dict):
                    keys |= _keys_in(left)
                if isinstance(right, dict):
                    keys |= _keys_in(right)
            else:
                if isinstance(left, dict):
                    keys |= _keys_in(left)
                if isinstance(right, dict):
                    keys |= _keys_in(right)
        else:
            keys = _keys_in(ast)
        required = sorted(k for k in keys if k not in CONSTANTS)
        missing = [k for k in required if k not in values]
        if missing:
            skipped.append({"source_id": sid, "reason": "no explicit numeric values found for: " + ", ".join(missing)})
            continue
        assignments = {}
        missing_units = []
        for key in required:
            rec = values[key]
            unit = rec.get("unit") or table_units.get(key)
            if not unit:
                missing_units.append(key)
                continue
            assignments[key] = {"value": rec["value"], "unit": unit, "evidence": rec.get("locator")}
        if missing_units:
            skipped.append({"source_id": sid, "reason": "no explicit unit found for: " + ", ".join(missing_units)})
            continue
        check = {"id": "auto-" + str(sid), "source_id": sid, "origin": "auto_draft",
                 "assignments": assignments, "tolerance": {"rel": "1e-6"}}
        if mode:
            check["mode"] = mode
        if relation and relation != "=":
            check["note"] = "auto substitution for relation " + relation
        checks.append(check)
    return {"tool": TOOL, "version": VERSION, "auto_draft": True,
            "note": ("Auto-drafted substitution checks from explicit numeric values stated in the "
                     "provided materials; values are copied with their locator and no expected value is invented."),
            "checks": checks, "skipped": skipped, "values_found": sorted(values)}


def _eq_display(eq):
    label = (eq.get("label") or "").strip() if isinstance(eq, dict) else ""
    sid = str(eq.get("source_id") or "") if isinstance(eq, dict) else ""
    if label:
        return "(" + label.strip("()") + ")" if not label.startswith("(") else label
    return sid or "formula"


def _eq_locator(formulas, eq):
    src = formulas.get("source") if isinstance(formulas.get("source"), dict) else {}
    file = src.get("file")
    sid = eq.get("source_id") or ""
    loc = f"{file}#{sid}" if file else str(sid)
    line = eq.get("line")
    if isinstance(line, int):
        loc += f" (line {line})"
    return loc


def draft_derivation(formulas, symbols_doc=None):
    from eq_derive import build_dependency_graph
    if not isinstance(formulas, dict) or not isinstance(formulas.get("equations"), list):
        raise EqError("E_BAD_FORMULAS", "formulas document must come from extract (missing equations list)")
    graph = build_dependency_graph(formulas)
    nodes = graph.get("nodes") or []
    by_source = {n["source_id"]: n for n in nodes}
    eq_by_source = {}
    for eq in formulas["equations"]:
        if isinstance(eq, dict) and isinstance(eq.get("source_id"), str) and eq["source_id"] not in eq_by_source:
            eq_by_source[eq["source_id"]] = eq
    steps = []
    for pos, node in enumerate(nodes, 1):
        sid = node["source_id"]
        eq = eq_by_source.get(sid, {})
        expr = eq.get("linear") or eq.get("latex") or ""
        expr = norm_space(str(expr))
        if len(expr) > 200:
            expr = expr[:197] + "..."
        display = _eq_display(eq) or sid
        claim = f"Source equation {display} states {expr}" if expr else f"Source equation {display} is used as stated"
        syms = sorted({s for s in ([node.get("defines")] if node.get("defines") else []) + list(node.get("uses") or [])
                       if s and s not in CONSTANTS})
        steps.append({
            "id": f"f{pos:02d}",
            "claim": claim[:300],
            "uses_formulas": [sid],
            "symbols": syms,
            "assumptions": [],
            "approximations": [],
            "boundary_conditions": [],
            "justification": ("Read directly from the source-stated equation; this auto-drafted step records "
                              "the formula as given and does not claim an algebraic derivation beyond the source."),
            "locator": _eq_locator(formulas, eq),
            "approximate": False,
        })
    dep_pos = 0
    for node in nodes:
        sid = node["source_id"]
        tgt = eq_by_source.get(sid, {})
        for dep in node.get("depends_on") or []:
            src_sid = dep.get("source_id")
            sym = dep.get("via_symbol")
            if not src_sid or src_sid not in by_source:
                continue
            dep_pos += 1
            src = by_source[src_sid]
            src_display = _eq_display(eq_by_source.get(src_sid, {})) or src_sid
            tgt_display = _eq_display(tgt) or sid
            steps.append({
                "id": f"d{dep_pos:02d}",
                "claim": (f"Equation {tgt_display} uses symbol {sym}, which equation {src_display} defines."),
                "uses_formulas": [src_sid, sid],
                "symbols": [sym] if sym else [],
                "assumptions": [],
                "approximations": [],
                "boundary_conditions": [],
                "justification": ("Structural dependency from the parsed formulas: the symbol is defined on the "
                                  "left-hand side of the source equation and appears in the target equation."),
                "locator": _eq_locator(formulas, tgt),
                "approximate": False,
            })
    return {"tool": TOOL, "version": VERSION, "auto_draft": True,
            "note": ("Auto-drafted structural derivation steps from the parsed source formulas; steps restate "
                     "source equations and their symbol dependencies and make no new algebraic claims."),
            "counts": {"equations": len(nodes), "dependencies": dep_pos},
            "steps": steps}
