"""Heuristic normalizer: raw case JSON -> spec dict, plus spec merge and validation."""
from __future__ import annotations

import copy
import json
import re
from decimal import Decimal, InvalidOperation

import opt_io
from opt_io import D, InputError, extract_contract_value, symbol_map
from opt_expr import SafeExpr, EvalError

PARAM_KEYS = ("parameters", "params", "decision_variables", "variables", "factors", "inputs", "knobs")
CONSTRAINT_KEYS = ("constraints", "limits", "restrictions", "rules", "feasibility_constraints")
PLAN_KEYS = ("candidate_plans", "candidate_plan", "plans", "candidates", "proposed_plans", "plan_versions", "versions")
RESPONSE_KEYS = ("response", "responses", "objective", "objectives", "targets", "metrics", "readouts")
RESOURCE_KEYS = ("resource", "resources", "resource_contract", "price_contract", "pricing", "cost_contract", "contract", "procurement")
HISTORY_KEYS = ("history", "historical_data", "observations", "measurements", "experiment_history", "records", "runs", "trials", "prior_runs")
SEARCH_KEYS = ("search", "search_strategy", "experimental_budget", "run_plan", "budget_plan")
EVIDENCE_KEYS = ("evidence", "sources", "references", "citations", "source_notes", "materials")
RISK_KEYS = ("risks", "risk_register", "hazards", "safety_notes")
CONFIRM_KEYS = ("confirmations", "confirmation_items", "approvals", "required_confirmations")
EXCEPTION_KEYS = ("exceptions", "exception_handling", "failure_modes", "contingencies", "error_handling")
SCOPE_KEYS = ("input", "inputs", "case", "task", "problem", "scenario", "data", "specification", "payload", "content", "materials", "source_materials")
PRICE_KEYS = ("unit_price", "price", "rate", "unit_cost", "cost_per_unit", "cost_per_hour", "price_per_unit", "fee")
QTY_KEYS = ("quantity", "qty", "amount", "usage", "consumption", "quantity_expr", "formula", "expression", "count", "multiplier", "per_run")
BOUND_HINTS = ("max", "maximum", "upper", "at_most", "cap", "min", "minimum", "lower", "at_least", "range", "bound", "limit")
SUPPORTED_KINDS = ("expr", "bound", "implies", "not_both", "linear", "max_cost", "max_time", "allowed", "forbidden")


def _ci(d, *keys, default=None):
    if not isinstance(d, dict):
        return default
    low = {str(k).lower(): v for k, v in d.items()}
    for k in keys:
        if k in low and low[k] is not None:
            return low[k]
    return default


def _numeric_like(v):
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float, Decimal)):
        return True
    if isinstance(v, str):
        s = v.strip().replace("\u2212", "-")
        try:
            d = Decimal(s)
            return d.is_finite()
        except InvalidOperation:
            return False
    return False


def _num_or_str(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float, Decimal)):
        return v
    if isinstance(v, str):
        s = v.strip().replace("\u2212", "-")
        if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", s):
            s = s.replace(",", "")
        try:
            d = Decimal(s)
            if d.is_finite():
                if d == d.to_integral_value() and "." not in s and "e" not in s.lower():
                    return int(d)
                return float(d)
        except InvalidOperation:
            return v.strip()
    return v


def _num_str(v):
    x = _num_or_str(v)
    if isinstance(x, float) and x == int(x) and abs(x) < 1e15:
        return str(int(x))
    return str(x)


def _search_scopes(raw):
    scopes = [raw]
    queue = [(raw, 0)]
    while queue:
        obj, depth = queue.pop(0)
        if depth >= 2:
            continue
        for k, v in obj.items():
            if str(k).lower() in SCOPE_KEYS:
                if isinstance(v, dict):
                    scopes.append(v)
                    queue.append((v, depth + 1))
                elif isinstance(v, list) and all(isinstance(x, dict) for x in v) and v:
                    scopes.append({"_list": v})
    return scopes


def _pick(raw, keys):
    target = {k.lower() for k in keys}
    for sc in _search_scopes(raw):
        for k, v in sc.items():
            if str(k).lower() in target and v not in (None, "", [], {}):
                return k, v
    return None, None


def _lookup_ci(d, name):
    if not isinstance(d, dict):
        return None
    if name in d:
        return d[name]
    low = {str(k).lower(): v for k, v in d.items()}
    if str(name).lower() in low:
        return low[str(name).lower()]
    nk = re.sub(r"[^a-z0-9]+", "", str(name).lower())
    for k, v in d.items():
        if re.sub(r"[^a-z0-9]+", "", str(k).lower()) == nk:
            return v
    return None


def empty_spec():
    return {
        "case_id": None, "title": "", "objective_text": "",
        "parameters": [], "constraints": [],
        "resource": {"currency": "", "budget": None, "total_budget": None, "time_budget_hours": None, "time_expr": None, "booking": None, "terms": []},
        "response": {"name": "response", "unit": "", "direction": "maximize", "expression": None, "tolerance": None, "uncertainty": None, "measurement": "", "source": ""},
        "responses_extra": [], "history": [], "candidate_plans": [], "search": {},
        "evidence": [], "risks": [], "confirmations": [], "exceptions": [],
        "contract_fields": [], "unsupported_constraints": [], "notes": [], "source_file": "",
    }


def _parse_param(item, idx, notes):
    if isinstance(item, str):
        return {"name": item.strip(), "unit": "", "source": ""}
    if not isinstance(item, dict):
        return None
    name = _ci(item, "name", "parameter", "param", "variable", "factor", "key", "label", "symbol", "id")
    if not isinstance(name, str) or not name.strip():
        return None
    name = name.strip()
    unit = _ci(item, "unit", "units", "uom", "measurement_unit")
    unit = unit.strip() if isinstance(unit, str) else ""
    sym = _ci(item, "symbol", "short_name", "code")
    symbol = sym.strip() if isinstance(sym, str) and sym.strip().isidentifier() else None
    force_cat = str(_ci(item, "type", "dtype", "kind") or "").lower() in ("categorical", "category", "enum", "discrete_str", "string")
    values = _ci(item, "values", "levels", "allowed", "domain", "options", "candidates", "grid", "choices", "allowed_values", "discrete_values", "list")
    if isinstance(values, dict):
        values = _ci(values, "values", "levels", "allowed", "options") or list(values.keys())
    if isinstance(values, str):
        if "," in values or ";" in values:
            values = [x.strip() for x in re.split(r"[,;]", values) if x.strip()]
        else:
            values = [values.strip()]
    bounds = _ci(item, "bounds", "range", "limits", "allowed_range")
    lo = _ci(item, "min", "minimum", "low", "lower", "lower_bound", "min_value", "lo")
    hi = _ci(item, "max", "maximum", "high", "upper", "upper_bound", "max_value", "hi")
    if isinstance(bounds, dict):
        lo = lo if lo is not None else _ci(bounds, "min", "minimum", "low", "lower", "lo")
        hi = hi if hi is not None else _ci(bounds, "max", "maximum", "high", "upper", "hi")
    elif isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        lo = lo if lo is not None else bounds[0]
        hi = hi if hi is not None else bounds[1]
    step = _ci(item, "step", "step_size", "increment", "resolution", "granularity", "spacing")
    fixed = _ci(item, "fixed", "fixed_value", "frozen", "constant")
    default = _ci(item, "default", "nominal", "baseline")
    role = str(_ci(item, "role", "category", "class") or "decision").lower()
    source = _ci(item, "source", "basis", "reference", "origin", "provenance", "note", "description", "rationale", "justification", "clause")
    if not isinstance(source, str):
        source = json.dumps(source, ensure_ascii=False) if source is not None else ""
    p = {"name": name, "symbol": symbol, "unit": unit, "role": role, "source": source.strip() if source else ""}
    if force_cat:
        p["type"] = "categorical"
    if values is not None:
        if not isinstance(values, (list, tuple)):
            values = [values]
        vals = []
        for v in values:
            if isinstance(v, dict):
                v = _ci(v, "value", "level", "name", "label")
            vals.append(v)
        if force_cat:
            p["values"] = [str(v) for v in vals]
        else:
            parsed = [_num_or_str(v) for v in vals]
            if all(isinstance(x, (int, float, Decimal)) for x in parsed):
                p["values"] = parsed
            else:
                p["values"] = [str(v) for v in vals]
    if lo is not None:
        p["min"] = _num_or_str(lo)
    if hi is not None:
        p["max"] = _num_or_str(hi)
    if step is not None:
        p["step"] = _num_or_str(step)
    if fixed is not None:
        p["fixed"] = _num_or_str(fixed)
    if default is not None:
        p["default"] = _num_or_str(default)
    if "values" not in p and "fixed" not in p and p.get("min") is None and p.get("max") is None:
        notes.append({"level": "warning", "path": f"parameters[{idx}]", "note": f"parameter '{name}' has no values, bounds or fixed value; fill it in a spec override"})
    return p


OPS = {"==": "==", "=": "==", "eq": "==", "equals": "==", "!=": "!=", "<>": "!=", "ne": "!=", "not_equals": "!=",
       "<=": "<=", "le": "<=", "=<": "<=", "at_most": "<=", "<": "<", "lt": "<",
       ">=": ">=", "ge": ">=", "=>": ">=", "at_least": ">=", ">": ">", "gt": ">", "in": "in", "not_in": "not in", "not in": "not in"}


def _norm_op(op, default="<="):
    if op is None:
        return default
    s = str(op).strip().lower().replace(" ", "")
    if s == "notin":
        s = "not in"
    return OPS.get(s, default)


def _parse_cond(c):
    if isinstance(c, str):
        return {"expr": c}
    if not isinstance(c, dict):
        return None
    for k in ("expr", "formula", "expression"):
        e = _ci(c, k)
        if isinstance(e, str) and e.strip():
            return {"expr": e.strip()}
    p = _ci(c, "param", "parameter", "variable", "name", "key", "factor")
    if isinstance(p, str) and p.strip():
        val = _ci(c, "value", "equals", "threshold", "limit", "level", "at")
        op = _ci(c, "op", "operator", "relation", "comparison", "cmp")
        if op is None and _ci(c, "equals") is not None:
            op = "=="
        if val is None and _ci(c, "min") is not None:
            op = _norm_op(op or ">=")
            val = _ci(c, "min")
        if val is None and _ci(c, "max") is not None:
            op = _norm_op(op or "<=")
            val = _ci(c, "max")
        if val is not None:
            return {"param": p.strip(), "op": _norm_op(op, "=="), "value": _num_or_str(val)}
    return None


def _parse_constraint(item, idx, notes):
    if isinstance(item, str):
        s = item.strip()
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*(<=|>=|<|>|==|!=)\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", s)
        if m:
            op = _norm_op(m.group(2))
            val = _num_or_str(m.group(3))
            if op in ("<=", "<"):
                return {"id": f"C{idx}", "kind": "bound", "param": m.group(1), "max": val, "strict": op == "<", "severity": "hard", "source": s}
            if op in (">=", ">"):
                return {"id": f"C{idx}", "kind": "bound", "param": m.group(1), "min": val, "strict": op == ">", "severity": "hard", "source": s}
            if op == "==":
                return {"id": f"C{idx}", "kind": "allowed", "param": m.group(1), "values": [val], "severity": "hard", "source": s}
        return {"id": f"C{idx}", "kind": "expr", "expr": s, "severity": "hard", "source": ""}
    if not isinstance(item, dict):
        return None
    cid = _ci(item, "id", "constraint_id", "name", "key", "code", "label")
    cid = str(cid).strip() if cid not in (None, "") else f"C{idx}"
    hint = str(_ci(item, "kind", "type", "category", "constraint_type", "class") or "").lower().strip()
    sev_raw = str(_ci(item, "severity", "level", "priority", "importance", "status") or "").lower()
    is_soft = bool(_ci(item, "optional", "soft", default=False)) or any(w in sev_raw for w in ("soft", "prefer", "warn", "optional", "nice", "低"))
    severity = "soft" if is_soft else "hard"
    src = _ci(item, "source", "basis", "reference", "origin", "clause", "section", "note", "description", "text", "rationale", "justification")
    source = src if isinstance(src, str) else (json.dumps(src, ensure_ascii=False) if src is not None else "")
    base = {"id": cid, "severity": severity, "source": source}

    def with_base(d):
        out = dict(base)
        out.update(d)
        return out

    cond = _ci(item, "if", "when", "condition")
    then = _ci(item, "then", "require", "requirement", "consequence", "constraint")
    if cond is not None and then is not None and hint in ("", "implies", "if_then", "conditional", "implication", "rule"):
        a = _parse_cond(cond)
        b = _parse_cond(then)
        if a and b:
            return with_base({"kind": "implies", "if": a, "then": b})
    a = _ci(item, "a", "left", "first")
    b = _ci(item, "b", "right", "second")
    if isinstance(a, dict) and isinstance(b, dict):
        ca = _parse_cond(a)
        cb = _parse_cond(b)
        if ca and cb:
            return with_base({"kind": "not_both", "a": ca, "b": cb})
    if hint in ("not_both", "mutex", "mutually_exclusive", "exclusive", "incompatible", "notboth"):
        pairs = _ci(item, "params", "parameters", "variables", "pair")
        if isinstance(pairs, list) and len(pairs) == 2:
            p1, p2 = pairs
            if isinstance(p1, dict) and isinstance(p2, dict):
                ca, cb = _parse_cond(p1), _parse_cond(p2)
                if ca and cb:
                    return with_base({"kind": "not_both", "a": ca, "b": cb})
            elif isinstance(p1, str) and isinstance(p2, str):
                v1 = _ci(item, "values") or _ci(item, "values_a")
                v2 = _ci(item, "values_b")
                return with_base({"kind": "not_both", "a": {"param": p1, "op": "in", "value": v1}, "b": {"param": p2, "op": "in", "value": v2}})
    for k in ("expr", "formula", "expression", "predicate", "inequality"):
        e = _ci(item, k)
        if isinstance(e, str) and e.strip():
            return with_base({"kind": "expr", "expr": e.strip()})
    bval = _ci(item, "budget", "max_cost", "cost_limit", "cost_cap")
    if bval is None and hint in ("budget", "max_cost", "cost", "cost_limit"):
        bval = _ci(item, "value", "limit", "max", "amount")
    if bval is not None and hint not in ("bound", "range"):
        return with_base({"kind": "max_cost", "value": _num_or_str(bval)})
    tval = _ci(item, "time_budget", "time_budget_hours", "max_time", "max_time_hours", "max_hours", "hours")
    if tval is not None:
        return with_base({"kind": "max_time", "value": _num_or_str(tval)})
    if hint in ("max_time", "time", "time_limit", "time_budget") and _ci(item, "value", "limit") is not None:
        return with_base({"kind": "max_time", "value": _num_or_str(_ci(item, "value", "limit"))})
    terms = _ci(item, "terms", "coefficients", "coeffs", "weights")
    rhs = _ci(item, "rhs", "right", "value", "limit", "cap")
    op = _norm_op(_ci(item, "op", "operator", "relation", "comparison"), "<=")
    lhs = _ci(item, "lhs", "left")
    if isinstance(terms, dict) and rhs is not None:
        return with_base({"kind": "linear", "terms": {str(k): _num_or_str(v) for k, v in terms.items()}, "op": op, "rhs": _num_or_str(rhs)})
    if isinstance(terms, list) and rhs is not None:
        d = {}
        for t in terms:
            if not isinstance(t, dict):
                d = None
                break
            pn = _ci(t, "param", "parameter", "name")
            if not isinstance(pn, str):
                d = None
                break
            d[pn] = _num_or_str(_ci(t, "coeff", "coefficient", "weight", "factor", default=1))
        if d:
            return with_base({"kind": "linear", "terms": d, "op": op, "rhs": _num_or_str(rhs)})
    if lhs is not None and rhs is not None:
        if isinstance(lhs, dict):
            return with_base({"kind": "linear", "terms": {str(k): _num_or_str(v) for k, v in lhs.items()}, "op": op, "rhs": _num_or_str(rhs)})
        if isinstance(lhs, str):
            return with_base({"kind": "expr", "expr": f"({lhs}) {op} ({_num_str(rhs) if not isinstance(rhs, str) else rhs})"})
    p = _ci(item, "param", "parameter", "variable", "factor")
    if isinstance(p, str) and p.strip() and (hint in BOUND_HINTS or hint in ("", "bound", "range", "constraint", "limit") or any(k in item for k in ("min", "max", "minimum", "maximum", "low", "high", "upper", "lower", "limit"))):
        lo = _ci(item, "min", "minimum", "low", "lower", "lower_bound", "lo")
        hi = _ci(item, "max", "maximum", "high", "upper", "upper_bound", "hi")
        v = _ci(item, "value", "limit", "threshold")
        if lo is None and hi is None and v is not None:
            if hint in ("min", "minimum", "lower", "at_least") or "min" in hint:
                lo = v
            elif hint in ("max", "maximum", "upper", "at_most", "cap", "ceiling") or "max" in hint:
                hi = v
            elif hint in ("bound", "range", "limit", "constraint", ""):
                op2 = _norm_op(_ci(item, "op", "operator", "relation"), "<=")
                if op2 in ("<=", "<"):
                    hi = v
                elif op2 in (">=", ">"):
                    lo = v
                elif op2 == "==":
                    return with_base({"kind": "allowed", "param": p.strip(), "values": [_num_or_str(v)]})
        if lo is not None or hi is not None:
            out = {"kind": "bound", "param": p.strip()}
            if lo is not None:
                out["min"] = _num_or_str(lo)
            if hi is not None:
                out["max"] = _num_or_str(hi)
            if _ci(item, "strict") is True:
                out["strict"] = True
            return with_base(out)
    plist = _ci(item, "params", "parameters", "variables")
    if isinstance(plist, list) and plist and all(isinstance(x, str) for x in plist):
        rhs2 = _ci(item, "rhs", "value", "limit", "max", "budget")
        if rhs2 is not None:
            w = _ci(item, "weights", "coefficients")
            terms2 = {x: (_num_or_str(w.get(x, 1)) if isinstance(w, dict) else 1) for x in plist}
            return with_base({"kind": "linear", "terms": terms2, "op": op, "rhs": _num_or_str(rhs2)})
    allowed = _ci(item, "allowed", "allowed_values", "one_of", "in")
    if isinstance(allowed, (list, tuple)) and isinstance(p, str):
        return with_base({"kind": "allowed", "param": p.strip(), "values": [_num_or_str(v) for v in allowed]})
    forbidden = _ci(item, "forbidden", "exclude", "excluded", "not_allowed")
    if forbidden is not None:
        if isinstance(p, str) and isinstance(forbidden, (list, tuple)):
            return with_base({"kind": "forbidden", "assign": {p.strip(): [_num_or_str(v) for v in forbidden]}})
        if isinstance(forbidden, dict):
            assign = {}
            for k, v in forbidden.items():
                assign[str(k)] = [_num_or_str(x) for x in (v if isinstance(v, list) else [v])]
            return with_base({"kind": "forbidden", "assign": assign})
    notes.append({"level": "warning", "path": f"constraints[{idx}]", "note": f"constraint '{cid}' could not be normalized automatically; add it via a spec override"})
    return {"id": cid, "kind": "unsupported", "raw": item, "severity": severity, "source": source}


RESOURCE_SCALAR_CLOSURE = ("budget", "cost_budget", "max_budget", "per_run_budget", "max_cost_per_run", "total_budget", "campaign_budget", "currency", "time_budget_hours", "time_budget", "time_expr", "time_formula", "booking", "instrument_booking")


def _parse_term(item, idx, notes, path):
    if not isinstance(item, dict):
        return None
    price = _ci(item, *PRICE_KEYS)
    if price is None:
        return None
    name = _ci(item, "item", "name", "resource", "label", "description", "material", "consumable") or f"item_{idx+1}"
    unit = _ci(item, "unit", "units", "uom", "per") or ""
    qty = _ci(item, *QTY_KEYS)
    if isinstance(qty, dict):
        qty = _ci(qty, "expr", "expression", "value", "formula", "quantity")
    if qty is None:
        qty = 1
        notes.append({"level": "info", "path": path, "note": f"term '{name}' has no quantity; using 1"})
    if isinstance(qty, str):
        q = qty.strip()
        nq = _num_or_str(q)
        q = nq if isinstance(nq, (int, float, Decimal)) else q
    else:
        q = _num_or_str(qty)
    source = _ci(item, "source", "basis", "reference", "origin", "note", "clause", "vendor")
    source = source if isinstance(source, str) else (json.dumps(source, ensure_ascii=False) if source is not None else "")
    tid = str(_ci(item, "id", "term_id", "key") or f"T{idx+1}")
    return {"id": tid, "item": str(name).strip(), "unit": unit.strip() if isinstance(unit, str) else str(unit),
            "unit_price": _num_or_str(price), "quantity": q, "source": source.strip() if source else ""}


def _assemble_resource(raw, scopes, res_bits, notes):
    res = {"currency": "", "budget": None, "total_budget": None, "time_budget_hours": None, "time_expr": None, "booking": None, "terms": []}

    def set_field(key, value, path):
        if value is None or value == "" or value == [] or value == {}:
            return
        if res.get(key) in (None, "", [], {}):
            res[key] = value
        elif res.get(key) != value:
            notes.append({"level": "warning", "path": path, "note": f"conflicting resource.{key}; keeping first value {res.get(key)!r} and ignoring {value!r}"})

    term_items = []
    for k, v in res_bits:
        path = f"resource[{k}]"
        if isinstance(v, list):
            for j, item in enumerate(v):
                if isinstance(item, dict):
                    term_items.append((item, f"{path}[{j}]"))
        elif isinstance(v, dict):
            cur = _ci(v, "currency", "currency_code", "unit")
            if isinstance(cur, str) and re.fullmatch(r"[A-Za-z]{3}", cur.strip()):
                set_field("currency", cur.strip().upper(), path)
            b = _ci(v, "budget", "per_run_budget", "max_cost_per_run", "cost_limit", "max_cost")
            if b is not None and not isinstance(b, (dict, list)):
                set_field("budget", _num_or_str(b), path)
            tb = _ci(v, "total_budget", "campaign_budget", "overall_budget")
            if tb is not None and not isinstance(tb, (dict, list)):
                set_field("total_budget", _num_or_str(tb), path)
            th = _ci(v, "time_budget_hours", "time_budget", "max_hours", "instrument_hours", "hours_budget", "max_time")
            if th is not None and not isinstance(th, (dict, list)):
                set_field("time_budget_hours", _num_or_str(th), path)
            te = _ci(v, "time_expr", "time_formula", "duration_expr", "run_time_expr", "duration")
            if isinstance(te, str):
                set_field("time_expr", te.strip(), path)
            bk = _ci(v, "booking", "instrument_booking", "schedule", "availability", "calendar")
            if isinstance(bk, dict):
                set_field("booking", bk, path)
            found_terms = False
            for tk in ("terms", "items", "line_items", "cost_items", "prices", "price_table", "price_list", "fees", "charges"):
                tv = v.get(tk)
                if isinstance(tv, list):
                    for j, item in enumerate(tv):
                        if isinstance(item, dict):
                            term_items.append((item, f"{path}.{tk}[{j}]"))
                            found_terms = True
                elif isinstance(tv, dict):
                    for ik, iv in tv.items():
                        if isinstance(iv, dict):
                            d = dict(iv)
                            d.setdefault("item", ik)
                            term_items.append((d, f"{path}.{tk}[{ik}]"))
                            found_terms = True
                        elif isinstance(iv, (int, float)):
                            term_items.append(({"item": ik, "unit_price": iv, "quantity": 1}, f"{path}.{tk}[{ik}]"))
                            found_terms = True
            if not found_terms and any(kk in v for kk in PRICE_KEYS):
                term_items.append((v, path))
    for sc in scopes:
        for k, v in sc.items():
            kl = str(k).lower()
            if kl not in RESOURCE_SCALAR_CLOSURE:
                continue
            if isinstance(v, (dict, list)):
                continue
            if kl in ("budget", "cost_budget", "max_budget", "per_run_budget", "max_cost_per_run"):
                set_field("budget", _num_or_str(v), f"$.{k}")
            elif kl in ("total_budget", "campaign_budget"):
                set_field("total_budget", _num_or_str(v), f"$.{k}")
            elif kl == "currency":
                set_field("currency", str(v).strip().upper(), f"$.{k}")
            elif kl in ("time_budget_hours", "time_budget"):
                set_field("time_budget_hours", _num_or_str(v), f"$.{k}")
            elif kl in ("time_expr", "time_formula"):
                set_field("time_expr", str(v).strip(), f"$.{k}")
            elif kl == "booking":
                set_field("booking", v, f"$.{k}")
    seen = set()
    for item, path in term_items:
        t = _parse_term(item, len(res["terms"]), notes, path)
        if t and t["id"] not in seen:
            seen.add(t["id"])
            res["terms"].append(t)
    if not res["terms"]:
        notes.append({"level": "warning", "path": "resource", "note": "no cost terms detected; cost model absent (total cost treated as 0)"})
    return res


def _parse_response_item(item, notes, default_name="response"):
    if isinstance(item, str):
        return {"name": default_name, "unit": "", "direction": None, "expression": item.strip(), "tolerance": None, "uncertainty": None, "measurement": "", "source": ""}
    if not isinstance(item, dict):
        return None
    name = _ci(item, "name", "metric", "response", "target", "label", "key", "id") or default_name
    unit = _ci(item, "unit", "units", "uom") or ""
    direction = _ci(item, "direction", "sense", "goal", "optimize", "mode", "objective")
    d = None
    if isinstance(direction, str):
        dl = direction.lower()
        if any(w in dl for w in ("min", "最小", "降低", "减少", "lower")):
            d = "minimize"
        elif any(w in dl for w in ("max", "最大", "提高", "提升", "增加", "higher")):
            d = "maximize"
    expr = _ci(item, "expression", "formula", "model", "response_formula", "function", "equation")
    if expr is not None and not isinstance(expr, str):
        expr = None
    tol = _ci(item, "tolerance", "acceptable_fluctuation", "acceptable_variation", "fluctuation", "tolerance_pct_points", "noise", "noise_sd", "sd_limit")
    if isinstance(tol, dict):
        tol = _ci(tol, "value", "max", "limit")
    unc = _ci(item, "uncertainty", "prediction_sd", "se", "standard_error")
    meas = _ci(item, "measurement", "measurement_method", "method", "assay", "readout", "protocol", "procedure")
    if isinstance(meas, (dict, list)):
        meas = json.dumps(meas, ensure_ascii=False)
    src = _ci(item, "source", "basis", "reference", "origin", "note", "description")
    if not isinstance(src, str):
        src = json.dumps(src, ensure_ascii=False) if src is not None else ""
    out = {"name": str(name).strip(), "unit": unit.strip() if isinstance(unit, str) else str(unit), "direction": d,
           "expression": expr.strip() if isinstance(expr, str) and expr.strip() else None,
           "tolerance": _num_or_str(tol) if tol is not None else None,
           "uncertainty": _num_or_str(unc) if unc is not None else None,
           "measurement": meas if isinstance(meas, str) else "", "source": src.strip() if src else ""}
    lim = None
    for k in ("max", "maximum", "upper", "limit_max"):
        v = _ci(item, k)
        if v is not None:
            lim = {"op": "<=", "value": _num_or_str(v)}
            break
    if lim is None:
        for k in ("min", "minimum", "lower", "limit_min"):
            v = _ci(item, k)
            if v is not None:
                lim = {"op": ">=", "value": _num_or_str(v)}
                break
    if lim is not None:
        out["limit"] = lim
    return out


def _parse_history(val, spec_params, resp_name, notes):
    raw_items = []
    if isinstance(val, list):
        raw_items = val
    elif isinstance(val, dict):
        for k in ("records", "rows", "observations", "history", "data", "items"):
            if isinstance(val.get(k), list):
                raw_items = val[k]
                break
        if not raw_items and isinstance(val.get("columns"), list) and isinstance(val.get("rows"), list):
            cols = [str(c) for c in val["columns"]]
            raw_items = [dict(zip(cols, r)) for r in val["rows"] if isinstance(r, list)]
    pnames = [p["name"] for p in spec_params]
    out = []
    for i, rec in enumerate(raw_items):
        if not isinstance(rec, dict):
            continue
        params = {}
        nested = _ci(rec, "params", "parameters", "inputs", "x", "settings", "conditions", "factors")
        if isinstance(nested, dict):
            for pn in pnames:
                v = _lookup_ci(nested, pn)
                if v is not None:
                    params[pn] = _num_or_str(v)
        for pn in pnames:
            if pn not in params:
                v = _lookup_ci(rec, pn)
                if v is not None:
                    params[pn] = _num_or_str(v)
        unit = _ci(rec, "unit", "units", "response_unit", "y_unit")
        y = None
        nested_resp = _ci(rec, "responses", "outputs")
        if isinstance(nested_resp, dict):
            y = _lookup_ci(nested_resp, resp_name)
            if y is None:
                y = next((v for v in nested_resp.values() if isinstance(v, (int, float))), None)
        if y is None:
            y = _lookup_ci(rec, resp_name)
        for k in ("response", "value", "y", "result", "output", "measurement", "measured", "readout"):
            if y is None:
                y = _ci(rec, k)
        if isinstance(y, dict):
            y = _ci(y, "value", "mean", "measured", "result")
        sd = _ci(rec, "sd", "std", "stderr", "uncertainty", "error", "sigma", "response_sd")
        if isinstance(sd, dict):
            sd = _ci(sd, "value", "sd")
        source = _ci(rec, "source", "id", "run_id", "record_id", "label", "ref", "batch")
        rec_params = {k: params.get(k) for k in pnames}
        out.append({"row": i, "id": str(source) if source is not None else f"H{i+1}",
                    "params": rec_params, "response": _num_or_str(y) if y is not None else None,
                    "sd": _num_or_str(sd) if sd is not None else None,
                    "unit": unit if isinstance(unit, str) else "",
                    "source": source if isinstance(source, str) else ""})
    return out


def _parse_plans(val, spec_params, notes):
    pnames = [p["name"] for p in spec_params]
    entries = []
    if isinstance(val, list):
        entries = [(None, v) for v in val]
    elif isinstance(val, dict):
        inner = None
        for k in ("plans", "candidates", "versions", "items", "list"):
            if isinstance(val.get(k), (list, dict)):
                inner = val[k]
                break
        if inner is None:
            inner = val
        if isinstance(inner, list):
            entries = [(None, v) for v in inner]
        else:
            entries = [(k, v) for k, v in inner.items()]
    out = []
    used_ids = set()
    for i, (key, item) in enumerate(entries):
        if not isinstance(item, dict):
            continue
        pid = _ci(item, "id", "plan_id", "name", "label", "key") or key or f"v{i+1}"
        pid = str(pid)
        if pid in used_ids:
            k = 2
            while f"{pid}_{k}" in used_ids:
                k += 1
            pid = f"{pid}_{k}"
        used_ids.add(pid)
        ver = _ci(item, "version", "rev", "revision", "label")
        nested = _ci(item, "params", "parameters", "values", "settings", "x", "conditions")
        params = {}
        if isinstance(nested, dict):
            for pn in pnames:
                v = _lookup_ci(nested, pn)
                if v is not None:
                    params[pn] = _num_or_str(v)
        for pn in pnames:
            if pn not in params:
                v = _lookup_ci(item, pn)
                if v is not None:
                    params[pn] = _num_or_str(v)
        note = _ci(item, "notes", "note", "rationale", "description", "comment", "summary")
        source = _ci(item, "source", "basis", "reference", "origin", "provenance")
        out.append({"id": pid, "version": str(ver) if ver is not None else str(key if key is not None else pid),
                    "params": params, "notes": note if isinstance(note, str) else (json.dumps(note, ensure_ascii=False) if note is not None else ""),
                    "source": source if isinstance(source, str) else (json.dumps(source, ensure_ascii=False) if source is not None else "")})
    return out


def _parse_search(raw, res, notes):
    s = {}
    _, val = _pick(raw, SEARCH_KEYS)
    if isinstance(val, dict):
        mapping = {
            "run_budget": ("run_budget", "evaluation_budget", "n_runs", "runs", "max_experiments", "experiment_budget", "budget_runs"),
            "batch_size": ("batch_size", "batch", "points_per_round", "per_round"),
            "max_rounds": ("max_rounds", "rounds", "n_rounds", "iterations"),
            "improvement_tolerance": ("improvement_tolerance", "min_improvement", "resolution", "delta"),
            "total_budget": ("total_budget", "campaign_budget", "budget"),
        }
        for outk, keys in mapping.items():
            v = _ci(val, *keys)
            if v is not None:
                s[outk] = _num_or_str(v)
    booking = res.get("booking") if isinstance(res, dict) else None
    if "run_budget" not in s and isinstance(booking, dict):
        v = _ci(booking, "max_runs", "run_budget", "max_experiments", "runs")
        if v is not None:
            s["run_budget"] = _num_or_str(v)
    if "total_budget" not in s and isinstance(res, dict) and res.get("total_budget") is not None:
        s["total_budget"] = res["total_budget"]
    return s


def _parse_evidence(val, raw):
    out = []
    items = val if isinstance(val, list) else ([val] if val not in (None, "", {}, []) else [])
    for rec in items:
        if isinstance(rec, str) and rec.strip():
            out.append({"item": rec.strip(), "source": ""})
        elif isinstance(rec, dict):
            text = _ci(rec, "claim", "item", "text", "description", "note", "title", "material", "name", "content", "summary")
            src = _ci(rec, "source", "reference", "locator", "location", "path", "file", "citation", "origin", "url", "doi", "page", "section")
            if src is not None and not isinstance(src, str):
                src = json.dumps(src, ensure_ascii=False)
            if text is None:
                text = json.dumps(rec, ensure_ascii=False)
            elif not isinstance(text, str):
                text = json.dumps(text, ensure_ascii=False)
            out.append({"item": text, "source": src or ""})
    if isinstance(raw, dict):
        for k in ("source", "citation", "reference", "background", "context", "abstract", "summary"):
            v = raw.get(k)
            if isinstance(v, str) and v.strip():
                out.append({"item": v.strip()[:2000], "source": k})
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, str) and x.strip():
                        out.append({"item": x.strip()[:2000], "source": k})
    seen = set()
    uniq = []
    for e in out:
        key = (e["item"], e["source"])
        if key not in seen:
            seen.add(key)
            uniq.append(e)
    return uniq


def _parse_risks(val):
    out = []
    items = val if isinstance(val, list) else ([val] if val not in (None, "", {}, []) else [])
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append({"id": f"RK{len(out)+1}", "text": it.strip(), "severity": "", "mitigation": "", "source": ""})
        elif isinstance(it, dict):
            text = _ci(it, "text", "description", "risk", "item", "name", "hazard")
            rid = _ci(it, "id", "key", "code") or f"RK{len(out)+1}"
            sev = _ci(it, "severity", "level", "likelihood", "priority") or ""
            mit = _ci(it, "mitigation", "control", "action", "mitigation_action", "response") or ""
            src = _ci(it, "source", "basis", "reference") or ""
            out.append({"id": str(rid), "text": text if isinstance(text, str) else json.dumps(text, ensure_ascii=False),
                        "severity": str(sev), "mitigation": mit if isinstance(mit, str) else json.dumps(mit, ensure_ascii=False), "source": str(src)})
    return out


def _parse_confirmations(val):
    out = []
    items = val if isinstance(val, list) else ([val] if val not in (None, "", {}, []) else [])
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append({"category": "expert", "item": it.strip(), "owner": "", "status": "pending_confirmation"})
        elif isinstance(it, dict):
            text = _ci(it, "item", "text", "description", "name", "requirement", "action") or json.dumps(it, ensure_ascii=False)
            cat = str(_ci(it, "category", "type", "kind") or "").lower()
            owner = _ci(it, "owner", "role", "responsible") or ""
            if not cat:
                low = str(text).lower()
                if any(w in low for w in ("safety", "ppe", "hazard", "安全")):
                    cat = "safety"
                elif any(w in low for w in ("ethic", "irb", "consent", "伦理")):
                    cat = "ethics"
                elif any(w in low for w in ("equipment", "instrument", "booking", "设备")):
                    cat = "equipment"
                else:
                    cat = "expert"
            out.append({"category": cat, "item": text if isinstance(text, str) else str(text), "owner": str(owner), "status": "pending_confirmation"})
    return out


def _parse_exceptions(val):
    out = []
    items = val if isinstance(val, list) else ([val] if val not in (None, "", {}, []) else [])
    for it in items:
        if isinstance(it, str) and it.strip():
            out.append({"condition": it.strip(), "action": "", "trigger": ""})
        elif isinstance(it, dict):
            cond = _ci(it, "condition", "case", "scenario", "trigger", "if") or ""
            act = _ci(it, "action", "response", "handling", "then", "decision") or ""
            out.append({"condition": str(cond), "action": act if isinstance(act, str) else json.dumps(act, ensure_ascii=False), "trigger": str(_ci(it, "trigger", "signal", "detect") or "")})
    return out


def _param_kind(p):
    if p.get("type") == "categorical":
        return "categorical"
    vals = p.get("values")
    if isinstance(vals, list) and vals and any(not _numeric_like(v) for v in vals):
        return "categorical"
    if vals is None and p.get("fixed") is not None and not _numeric_like(p.get("fixed")):
        return "categorical"
    return "numeric"


def normalize_case(raw, source_name=""):
    spec = empty_spec()
    notes = spec["notes"]
    spec["source_file"] = source_name
    if isinstance(raw, list):
        if raw and isinstance(raw[0], dict):
            notes.append({"level": "info", "path": "$", "note": "top-level JSON list; using the first element as the case object"})
            raw = raw[0]
        else:
            raise InputError("case JSON must be an object, got a list")
    if not isinstance(raw, dict):
        raise InputError("case JSON must be an object")
    scopes = _search_scopes(raw)
    cid = None
    for sc in scopes:
        v = _ci(sc, "case_id", "caseId", "id", "case")
        if isinstance(v, (str, int, float)) and str(v).strip():
            cid = str(v).strip()
            break
    spec["case_id"] = cid
    title = _ci(raw, "title", "name", "title_zh")
    spec["title"] = title.strip() if isinstance(title, str) else ""
    texts = []
    for k in ("objective", "objective_text", "goal", "aim", "research_question", "question", "task", "description", "summary", "background", "scenario"):
        for sc in scopes[:3]:
            v = sc.get(k)
            if isinstance(v, str) and v.strip() and v.strip() not in texts:
                texts.append(v.strip())
    spec["objective_text"] = " ".join(texts)[:4000]
    _, pval = _pick(raw, PARAM_KEYS)
    if isinstance(pval, dict):
        items = []
        for k, v in pval.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("name", k)
                items.append(d)
            elif isinstance(v, (list, tuple)):
                items.append({"name": k, "values": list(v)})
        pval = items
    if isinstance(pval, list):
        for i, item in enumerate(pval):
            p = _parse_param(item, i, notes)
            if p:
                spec["parameters"].append(p)
    else:
        notes.append({"level": "warning", "path": "$", "note": "no parameter list detected; supply parameters in a spec override"})
    _, rval = _pick(raw, RESPONSE_KEYS)
    resp_items = []
    if isinstance(rval, list):
        for it in rval:
            r = _parse_response_item(it, notes)
            if r:
                resp_items.append(r)
    elif isinstance(rval, dict):
        if any(k in rval for k in ("name", "expression", "formula", "unit", "direction", "measurement", "tolerance", "metric", "response")):
            r = _parse_response_item(rval, notes)
            if r:
                resp_items.append(r)
        else:
            for k, v in rval.items():
                if isinstance(v, dict):
                    r = _parse_response_item(v, notes, default_name=str(k))
                    if r:
                        r["name"] = str(_ci(v, "name", "metric", "response") or k)
                        resp_items.append(r)
                elif isinstance(v, str) and v.strip():
                    resp_items.append({"name": str(k), "unit": "", "direction": None, "expression": v.strip(), "tolerance": None, "uncertainty": None, "measurement": "", "source": ""})
    elif isinstance(rval, str) and rval.strip():
        r = _parse_response_item(rval, notes)
        if r:
            resp_items.append(r)
    if resp_items:
        spec["response"] = resp_items[0]
        spec["responses_extra"] = resp_items[1:]
    if spec["response"].get("direction") is None:
        txt = spec["objective_text"].lower()
        has_min = any(w in txt for w in ("minimiz", "minimis", "最小", "降低", "减少", "reduce", "lower"))
        has_max = any(w in txt for w in ("maximiz", "maximis", "最大", "提高", "提升", "增加"))
        if has_min and not has_max:
            spec["response"]["direction"] = "minimize"
            notes.append({"level": "info", "path": "response.direction", "note": "direction inferred as minimize from objective text"})
        else:
            spec["response"]["direction"] = "maximize"
            if has_max:
                notes.append({"level": "info", "path": "response.direction", "note": "direction inferred as maximize from objective text"})
    _, hval = _pick(raw, HISTORY_KEYS)
    spec["history"] = _parse_history(hval, spec["parameters"], spec["response"]["name"], notes)
    _, cval = _pick(raw, CONSTRAINT_KEYS)
    if isinstance(cval, list):
        for i, item in enumerate(cval):
            c = _parse_constraint(item, i + 1, notes)
            if c:
                spec["constraints"].append(c)
    elif isinstance(cval, dict):
        for i, (k, v) in enumerate(cval.items()):
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("id", k)
                c = _parse_constraint(d, i + 1, notes)
            else:
                c = _parse_constraint(v, i + 1, notes)
            if c:
                spec["constraints"].append(c)
    res_bits = []
    res_key_set = {x.lower() for x in RESOURCE_KEYS}
    for sc in scopes:
        for k, v in sc.items():
            if str(k).lower() in res_key_set:
                res_bits.append((k, v))
    spec["resource"] = _assemble_resource(raw, scopes, res_bits, notes)
    _, plval = _pick(raw, PLAN_KEYS)
    spec["candidate_plans"] = _parse_plans(plval, spec["parameters"], notes)
    spec["search"] = _parse_search(raw, spec["resource"], notes)
    _, eval_ = _pick(raw, EVIDENCE_KEYS)
    spec["evidence"] = _parse_evidence(eval_, raw)
    _, rk = _pick(raw, RISK_KEYS)
    spec["risks"] = _parse_risks(rk)
    _, cf = _pick(raw, CONFIRM_KEYS)
    spec["confirmations"] = _parse_confirmations(cf)
    _, ex = _pick(raw, EXCEPTION_KEYS)
    spec["exceptions"] = _parse_exceptions(ex)
    contract = None
    for sc in scopes:
        for k in ("output_contract", "output_fields", "required_fields", "result_contract", "outputs"):
            if k in sc and sc[k] not in (None, "", [], {}):
                contract = sc[k]
                break
        if contract is not None:
            break
    spec["contract_fields"] = extract_contract_value(contract)
    spec["unsupported_constraints"] = [c["id"] for c in spec["constraints"] if c.get("kind") == "unsupported"]
    if spec["unsupported_constraints"]:
        notes.append({"level": "warning", "path": "constraints", "note": "unsupported constraints: " + ", ".join(spec["unsupported_constraints"]) + "; encode them manually in a spec override"})
    for extra_key in ("controls", "assumptions"):
        ev = raw.get(extra_key)
        if ev not in (None, "", [], {}):
            spec[extra_key] = copy.deepcopy(ev)
    return spec


def merge_spec(auto, override):
    if not override:
        return auto
    if not isinstance(override, dict):
        raise InputError("spec override must be a JSON object")
    if override.get("auto_detect") is False:
        spec = empty_spec()
        spec["source_file"] = auto.get("source_file", "")
    else:
        spec = copy.deepcopy(auto)
    for key, val in override.items():
        if key in ("auto_detect", "notes"):
            continue
        if key == "extra_constraints" and isinstance(val, list):
            spec["constraints"] = list(spec.get("constraints") or []) + list(val)
        elif isinstance(val, dict) and isinstance(spec.get(key), dict):
            merged = copy.deepcopy(spec[key])
            merged.update(val)
            spec[key] = merged
        elif val is not None:
            spec[key] = copy.deepcopy(val)
    spec.setdefault("notes", [])
    return spec


def _validate_cond(cond, pmeta, allowed_expr, placeholders, label):
    if not isinstance(cond, dict):
        raise InputError(f"{label}: condition must be an object")
    if "expr" in cond:
        e = SafeExpr(cond["expr"], placeholders)
        unknown = e.names - allowed_expr
        if unknown:
            raise InputError(f"{label}: unknown variable(s) {sorted(unknown)}")
        return
    p = cond.get("param")
    if p not in pmeta:
        raise InputError(f"{label}: unknown parameter {p!r}")
    op = cond.get("op", "==")
    if op not in ("==", "!=", "<", "<=", ">", ">=", "in", "not in"):
        raise InputError(f"{label}: unsupported operator {op!r}")
    if pmeta[p] != "numeric" and op not in ("==", "!=", "in", "not in"):
        raise InputError(f"{label}: ordering operator {op!r} needs a numeric parameter")
    val = cond.get("value")
    if op in ("in", "not in"):
        if not isinstance(val, list) or not val:
            raise InputError(f"{label}: operator {op} needs a non-empty value list")
        if pmeta[p] == "numeric":
            for v in val:
                D(v, f"{label} value")
    else:
        if val is None:
            raise InputError(f"{label}: missing comparison value")
        if pmeta[p] == "numeric":
            D(val, f"{label} value")


def _validate_constraint(c, pmeta, allowed_expr, placeholders):
    kind = c.get("kind")
    if kind == "expr":
        e = SafeExpr(c.get("expr", ""), placeholders)
        unknown = e.names - allowed_expr
        if unknown:
            raise InputError(f"unknown variable(s) {sorted(unknown)} in expression")
    elif kind == "bound":
        p = c.get("param")
        if p not in pmeta:
            raise InputError(f"unknown parameter {p!r}")
        if pmeta[p] != "numeric":
            raise InputError(f"bound constraint needs a numeric parameter, got {p!r}")
        if c.get("min") is None and c.get("max") is None:
            raise InputError("bound needs min or max")
        lo = D(c["min"]) if c.get("min") is not None else None
        hi = D(c["max"]) if c.get("max") is not None else None
        if lo is not None and hi is not None and lo > hi:
            raise InputError(f"min {lo} > max {hi}")
    elif kind == "implies":
        _validate_cond(c.get("if"), pmeta, allowed_expr, placeholders, "if")
        _validate_cond(c.get("then"), pmeta, allowed_expr, placeholders, "then")
    elif kind == "not_both":
        _validate_cond(c.get("a"), pmeta, allowed_expr, placeholders, "a")
        _validate_cond(c.get("b"), pmeta, allowed_expr, placeholders, "b")
    elif kind == "linear":
        terms = c.get("terms")
        if not isinstance(terms, dict) or not terms:
            raise InputError("linear needs a non-empty terms object")
        for k, v in terms.items():
            if k not in pmeta:
                raise InputError(f"unknown parameter {k!r}")
            if pmeta[k] != "numeric":
                raise InputError(f"linear term on non-numeric parameter {k!r}")
            D(v, f"coefficient of {k}")
        if c.get("rhs") is None:
            raise InputError("linear needs rhs")
        D(c["rhs"], "rhs")
        if c.get("op") not in ("<=", "<", ">=", ">", "==", "!="):
            raise InputError(f"unsupported operator {c.get('op')!r}")
    elif kind in ("max_cost", "max_time"):
        if c.get("value") is None:
            raise InputError("missing value")
        if D(c["value"]) < 0:
            raise InputError("value must be >= 0")
    elif kind == "allowed":
        p = c.get("param")
        if p not in pmeta:
            raise InputError(f"unknown parameter {p!r}")
        if not isinstance(c.get("values"), list) or not c["values"]:
            raise InputError("allowed needs a non-empty values list")
        if pmeta[p] == "numeric":
            for v in c["values"]:
                D(v, "allowed value")
    elif kind == "forbidden":
        assign = c.get("assign")
        if not isinstance(assign, dict) or not assign:
            raise InputError("forbidden needs a non-empty assign object")
        for k, vs in assign.items():
            if k not in pmeta:
                raise InputError(f"unknown parameter {k!r}")
            if not isinstance(vs, list) or not vs:
                raise InputError(f"forbidden values for {k} must be a non-empty list")
            if pmeta[k] == "numeric":
                for v in vs:
                    D(v, f"forbidden value for {k}")


def validate_spec(spec):
    errs = []
    params = spec.get("parameters")
    if not isinstance(params, list) or not params:
        return ["no parameters defined: provide at least one decision parameter with values, fixed, or min/max"]
    syms = symbol_map(spec)
    pmeta = {}
    for i, p in enumerate(params):
        name = p.get("name")
        if not isinstance(name, str) or not name.strip():
            errs.append(f"parameter #{i+1} has no name")
            continue
        if not isinstance(p, dict):
            errs.append(f"parameter {name}: entry must be an object")
            continue
        if name in pmeta:
            errs.append(f"duplicate parameter name: {name}")
        kind = _param_kind(p)
        pmeta[name] = kind
        if not isinstance(p.get("unit", ""), str):
            errs.append(f"parameter {name}: unit must be a string")
        try:
            vals = p.get("values")
            if vals is not None:
                if not isinstance(vals, list) or not vals:
                    errs.append(f"parameter {name}: values must be a non-empty list")
                elif kind == "numeric":
                    for v in vals:
                        D(v, f"{name} value")
            if p.get("min") is not None:
                D(p["min"], f"{name} min")
            if p.get("max") is not None:
                D(p["max"], f"{name} max")
            if p.get("min") is not None and p.get("max") is not None and D(p["min"]) > D(p["max"]):
                errs.append(f"parameter {name}: min > max")
            if p.get("step") is not None:
                st = D(p["step"], f"{name} step")
                if st <= 0:
                    errs.append(f"parameter {name}: step must be positive")
            if vals is None and p.get("fixed") is None and (p.get("min") is None or p.get("max") is None):
                errs.append(f"parameter {name}: needs values, fixed, or both min and max")
        except InputError as exc:
            errs.append(f"parameter {name}: {exc}")
    if errs:
        return errs
    placeholders = {p["name"]: syms[p["name"]] for p in params}
    base_names = set(syms.values()) | {"cost", "total_cost", "total_time", "time_hours", "response"}
    extra_names = set()
    for j, rx in enumerate(spec.get("responses_extra") or []):
        rname = rx.get("name") or f"response_{j+1}"
        if rx.get("expression"):
            _validate_names_expr(errs, f"extra response {rname}", rx["expression"], placeholders, set(syms.values()))
        extra_names.add(opt_io.extra_symbol(rname, base_names | extra_names))
    allowed_expr = base_names | extra_names
    ids = set()
    for i, c in enumerate(spec.get("constraints") or []):
        cid = str(c.get("id") or f"C{i+1}")
        if cid in ids:
            errs.append(f"duplicate constraint id: {cid}")
        ids.add(cid)
        kind = c.get("kind")
        if kind == "unsupported":
            continue
        if kind not in SUPPORTED_KINDS:
            errs.append(f"constraint {cid}: unknown kind {kind!r}")
            continue
        try:
            _validate_constraint(c, pmeta, allowed_expr, placeholders)
        except InputError as exc:
            errs.append(f"constraint {cid}: {exc}")
    res = spec.get("resource") or {}
    try:
        if res.get("budget") is not None and D(res["budget"], "budget") < 0:
            errs.append("resource.budget must be >= 0")
        if res.get("total_budget") is not None and D(res["total_budget"], "total_budget") < 0:
            errs.append("resource.total_budget must be >= 0")
        if res.get("time_budget_hours") is not None and D(res["time_budget_hours"], "time_budget_hours") <= 0:
            errs.append("resource.time_budget_hours must be > 0")
        if isinstance(res.get("time_expr"), str):
            _validate_names_expr(errs, "resource.time_expr", res["time_expr"], placeholders, set(syms.values()))
        tids = set()
        for j, t in enumerate(res.get("terms") or []):
            tid = str(t.get("id") or f"T{j+1}")
            if tid in tids:
                errs.append(f"duplicate resource term id: {tid}")
            tids.add(tid)
            if D(t.get("unit_price"), f"term {tid} unit_price") < 0:
                errs.append(f"term {tid}: unit_price must be >= 0")
            q = t.get("quantity", 1)
            if isinstance(q, str):
                _validate_names_expr(errs, f"term {tid} quantity", q, placeholders, set(syms.values()))
            elif D(q, f"term {tid} quantity") < 0:
                errs.append(f"term {tid}: quantity must be >= 0")
    except InputError as exc:
        errs.append(f"resource: {exc}")
    resp = spec.get("response") or {}
    if resp.get("direction") not in ("maximize", "minimize"):
        errs.append(f"response.direction must be maximize or minimize, got {resp.get('direction')!r}")
    if resp.get("expression"):
        _validate_names_expr(errs, "response.expression", resp["expression"], placeholders, set(syms.values()))
    for key in ("tolerance", "uncertainty"):
        if resp.get(key) is not None:
            try:
                v = D(resp[key], f"response.{key}")
                if v < 0 or (key == "tolerance" and v == 0):
                    errs.append(f"response.{key} must be {'> 0' if key == 'tolerance' else '>= 0'}")
            except InputError as exc:
                errs.append(f"response.{key}: {exc}")
    for j, rx in enumerate(spec.get("responses_extra") or []):
        lim = rx.get("limit")
        if isinstance(lim, dict) and lim.get("value") is not None:
            try:
                D(lim["value"], f"extra response {rx.get('name')} limit")
            except InputError as exc:
                errs.append(str(exc))
    for j, rec in enumerate(spec.get("history") or []):
        if not isinstance(rec, dict):
            errs.append(f"history row {j+1}: must be an object")
            continue
        if rec.get("response") is not None:
            try:
                D(rec["response"], f"history row {j+1} response")
            except InputError as exc:
                spec.setdefault("notes", []).append({"level": "warning", "path": f"history[{j}]", "note": str(exc) + "; the row will be excluded from surrogate fitting"})
    search = spec.get("search") or {}
    for k in ("run_budget", "batch_size", "max_rounds", "total_budget"):
        if search.get(k) is not None:
            try:
                if D(search[k], f"search.{k}") <= 0:
                    errs.append(f"search.{k} must be > 0")
            except InputError as exc:
                errs.append(str(exc))
    return errs


def _validate_names_expr(errs, label, expr_text, placeholders, allowed_names):
    try:
        e = SafeExpr(expr_text, placeholders)
    except EvalError as exc:
        errs.append(f"{label}: {exc}")
        return
    unknown = e.names - allowed_names
    if unknown:
        errs.append(f"{label}: unknown variable(s) {sorted(unknown)}; allowed: {sorted(allowed_names)}")
