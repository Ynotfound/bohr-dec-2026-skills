"""Symbol table consistency checks against extracted formulas."""
from __future__ import annotations

from eq_core import TOOL, EqError
from eq_eval import CONSTANTS
from eq_units import UnitError, parse_unit

ORIGINS = ("stated", "inferred", "common_knowledge", "unspecified")


def _finding(code, severity, symbol, message, **extra):
    out = {"code": code, "severity": severity, "symbol": symbol, "message": message}
    out.update(extra)
    return out


def _has_locator(entry):
    loc = entry.get("locator")
    if loc is None:
        return False
    if isinstance(loc, str):
        return bool(loc.strip())
    if isinstance(loc, dict):
        return any(v not in (None, "", [], {}) for v in loc.values())
    return bool(loc)


def check_symbols(formulas, table_doc):
    if not isinstance(formulas, dict) or not isinstance(formulas.get("symbols"), dict):
        raise EqError("E_BAD_FORMULAS", "formulas document must come from extract (missing symbols map)")
    if isinstance(table_doc, dict) and isinstance(table_doc.get("symbols"), dict):
        table_doc = {"symbols": [dict(v, symbol=k) if isinstance(v, dict) else {"symbol": k, "definition": ""}
                                 for k, v in sorted(table_doc["symbols"].items())]}
    if not isinstance(table_doc, dict) or not isinstance(table_doc.get("symbols"), list):
        raise EqError("E_BAD_TABLE", "symbol table must be an object with a 'symbols' list")
    used = formulas["symbols"]
    known_eq_ids = {eq.get("source_id") for eq in formulas.get("equations", []) if isinstance(eq, dict)}
    findings = []
    entries = {}
    order = []
    for idx, entry in enumerate(table_doc["symbols"]):
        if not isinstance(entry, dict):
            findings.append(_finding("E_BAD_ENTRY", "error", None, f"symbols[{idx}] must be an object"))
            continue
        sym = entry.get("symbol")
        if not isinstance(sym, str) or not sym.strip():
            findings.append(_finding("E_BAD_ENTRY", "error", None, f"symbols[{idx}] needs a non-empty 'symbol'"))
            continue
        sym = sym.strip()
        if any(ch.isspace() for ch in sym):
            findings.append(_finding("W_SYMBOL_WHITESPACE", "warning", sym, "symbol contains whitespace; use a TeX-like key such as k_B"))
        if sym in entries:
            prev = entries[sym]
            same = prev.get("definition") == entry.get("definition") and prev.get("unit") == entry.get("unit")
            findings.append(_finding(
                "W_DUPLICATE_ENTRY" if same else "E_CONFLICT_DEFINITION",
                "warning" if same else "error", sym,
                "duplicate symbol table entry" + (" with identical content" if same else " with conflicting definition or unit")))
        else:
            entries[sym] = entry
            order.append(sym)
        definition = entry.get("definition")
        if not isinstance(definition, str) or not definition.strip():
            findings.append(_finding("E_MISSING_DEFINITION", "error", sym, "symbol has no definition text"))
        unit = entry.get("unit")
        if not isinstance(unit, str) or not unit.strip():
            findings.append(_finding("W_MISSING_UNIT", "warning", sym, "unit is missing; write '1' explicitly for dimensionless quantities"))
        else:
            try:
                parse_unit(unit)
            except UnitError as exc:
                findings.append(_finding("E_BAD_UNIT", "error", sym, f"unit {unit!r} is invalid: {exc.message}"))
        rng = entry.get("range")
        if rng is None or (isinstance(rng, str) and not rng.strip()):
            findings.append(_finding("W_MISSING_RANGE", "warning", sym, "range/domain is missing"))
        origin = entry.get("origin")
        if origin not in ORIGINS:
            findings.append(_finding("E_ORIGIN_INVALID", "error", sym, f"origin {origin!r} must be one of {', '.join(ORIGINS)}"))
        else:
            has_loc = _has_locator(entry)
            if origin == "stated" and not has_loc:
                findings.append(_finding("E_STATED_NO_LOCATOR", "error", sym, "origin 'stated' requires a non-empty locator back to the source"))
            elif origin != "stated" and not has_loc:
                findings.append(_finding("W_NO_LOCATOR", "warning", sym, f"origin {origin!r} has no locator; keep it clearly non-stated"))
            if sym in CONSTANTS and origin != "common_knowledge":
                findings.append(_finding("W_CONSTANT_ORIGIN", "warning", sym, "mathematical constant should use origin 'common_knowledge'"))
        loc = entry.get("locator")
        if isinstance(loc, dict) and isinstance(loc.get("source_id"), str) and loc["source_id"].strip():
            if loc["source_id"].strip() not in known_eq_ids:
                findings.append(_finding("W_LOCATOR_SOURCE_UNKNOWN", "warning", sym,
                                         f"locator source_id {loc['source_id']!r} does not match any extracted formula"))
    undefined = []
    constants_absent = []
    for sym in sorted(used):
        if sym in entries:
            continue
        if sym in CONSTANTS:
            constants_absent.append(sym)
            continue
        undefined.append(sym)
        eqs = used[sym]["equations"]
        findings.append(_finding("E_UNDEFINED", "error", sym,
                                 f"symbol used in formulas is not defined in the table (equations: {', '.join(eqs)})", equations=eqs))
    unused = []
    for sym in sorted(entries):
        if sym not in used:
            unused.append(sym)
            findings.append(_finding("W_UNUSED", "warning", sym, "symbol table entry is not used by any extracted formula"))
    rank = {"error": 0, "warning": 1, "info": 2}
    findings.sort(key=lambda f: (rank[f["severity"]], f["code"], f["symbol"] or "", f["message"]))
    counts = {"error": sum(1 for f in findings if f["severity"] == "error"),
              "warning": sum(1 for f in findings if f["severity"] == "warning"),
              "info": sum(1 for f in findings if f["severity"] == "info")}
    if counts["error"]:
        status = "errors"
    elif counts["warning"]:
        status = "warnings"
    else:
        status = "consistent"
    return {"tool": TOOL, "table_count": len(order), "used_count": len(used),
            "defined_used": sorted(s for s in entries if s in used),
            "undefined_symbols": undefined, "constants_not_in_table": constants_absent,
            "unused_symbols": unused, "findings": findings, "counts": counts, "status": status}
