"""Heuristic normalizer: raw case JSON -> spec dict, plus spec merge and validation."""
from __future__ import annotations

import copy
import json
import re
from decimal import Decimal, InvalidOperation

import opt_io
from opt_io import D, InputError, extract_contract_value, symbol_map
from opt_expr import SafeExpr, EvalError

PARAM_KEYS = ("parameters", "params", "decision_variables", "variables", "factors", "inputs", "knobs", "parameter_domains", "parameter_domain", "decision_params", "optimization_parameters", "variable_domains", "parameter_table", "bounded_parameters", "decision_parameter_domains")
CONSTRAINT_KEYS = ("constraints", "limits", "restrictions", "rules", "feasibility_constraints", "constraint_list", "constraint_items", "constraint_set", "feasibility_rules")
HARD_CONSTRAINT_KEYS = ("hard_constraints", "hard_rules", "mandatory_constraints", "hard_limits", "hard_requirements", "mandatory_rules")
SOFT_CONSTRAINT_KEYS = ("soft_constraints", "soft_rules", "preference_constraints", "preferences", "soft_limits", "optional_constraints")
PLAN_KEYS = ("candidate_plans", "candidate_plan", "plans", "candidates", "proposed_plans", "plan_versions", "versions", "candidate_plan_versions", "candidate_versions", "plan_candidates", "plan_proposals", "candidate_designs", "versioned_plans", "design_candidates")
RESPONSE_KEYS = ("response", "responses", "objective", "objectives", "targets", "metrics", "readouts", "response_definition", "response_model", "response_spec", "response_formula", "objective_function", "objective_spec", "primary_response", "target_response", "response_variable", "response_metric", "response_metrics", "objective_metric", "performance_metric", "primary_metric")
RESOURCE_KEYS = ("resource", "resources", "resource_contract", "price_contract", "pricing", "cost_contract", "contract", "procurement", "booking_contract", "budget_contract", "resource_pricing", "pricing_contract", "cost_model", "price_items", "pricing_items", "cost_terms")
HISTORY_KEYS = ("history", "historical_data", "observations", "measurements", "experiment_history", "records", "runs", "trials", "prior_runs", "history_rows", "experimental_records", "run_history", "previous_runs", "past_runs")
SEARCH_KEYS = ("search", "search_strategy", "experimental_budget", "run_plan", "budget_plan", "search_budget", "search_settings", "staged_search", "search_protocol", "adaptive_plan", "stop_criteria", "stopping_rules")
EVIDENCE_KEYS = ("evidence", "sources", "references", "citations", "source_notes", "materials", "source_materials", "literature", "data_sources", "background_sources")
RISK_KEYS = ("risks", "risk_register", "hazards", "safety_notes", "risk_list", "risk_assessment")
CONFIRM_KEYS = ("confirmations", "confirmation_items", "approvals", "required_confirmations", "pending_confirmations", "manual_confirmations", "required_approvals", "expert_confirmations")
EXCEPTION_KEYS = ("exceptions", "exception_handling", "failure_modes", "contingencies", "error_handling", "failure_handling", "contingency_plans", "degradation_plan")
SCOPE_KEYS = ("input", "inputs", "case", "task", "problem", "scenario", "data", "specification", "payload", "content", "materials", "source_materials", "case_data", "case_input", "experiment", "experiment_case", "optimization_problem", "problem_spec", "task_spec", "bounded_parameter_optimization", "bounded_parameter_optimisation", "bounded_optimization", "optimization_case", "case_spec", "case_json", "challenge_case", "instance", "problem_data", "input_data", "domain")
PRICE_KEYS = ("unit_price", "price", "rate", "unit_cost", "cost_per_unit", "cost_per_hour", "price_per_unit", "fee", "unit_rate", "rate_per_unit", "price_per_hour", "per_unit_price", "cost_per_run")
QTY_KEYS = ("quantity", "qty", "amount", "usage", "consumption", "quantity_expr", "formula", "expression", "count", "multiplier", "per_run")
BOUND_HINTS = ("max", "maximum", "upper", "at_most", "cap", "min", "minimum", "lower", "at_least", "range", "bound", "limit")
SUPPORTED_KINDS = ("expr", "bound", "implies", "not_both", "linear", "max_cost", "max_time", "allowed", "forbidden")
CONTRACT_KEYS = ("output_contract", "output_fields", "required_fields", "result_contract", "outputs", "output_requirements", "required_output_fields", "required_outputs", "deliverable_fields", "output_schema", "output_field_list")
VALIDATION_KEYS = ("validation", "validation_requirements", "required_validation", "validation_checks", "verification", "verification_requirements", "required_checks", "validation_plan", "required_validations", "validation_tasks")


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
        "case_id": None, "title": "", "objective_text": "", "hypothesis_text": "",
        "parameters": [], "constraints": [],
        "resource": {"currency": "", "budget": None, "total_budget": None, "time_budget_hours": None, "time_expr": None, "booking": None, "terms": []},
        "response": {"name": "response", "unit": "", "direction": "maximize", "expression": None, "tolerance": None, "uncertainty": None, "measurement": "", "source": "", "limit": None, "limits": None},
        "responses_extra": [], "history": [], "candidate_plans": [], "search": {},
        "evidence": [], "risks": [], "confirmations": [], "exceptions": [],
        "contract_fields": [], "validation_requirements": [], "unsupported_constraints": [], "notes": [], "source_file": "",
    }


def _unwrap_val(v):
    if isinstance(v, dict):
        w = _ci(v, "value", "val", "level", "setting", "quantity", "amount")
        if w is not None and not isinstance(w, (dict, list)):
            return w
    return v


def _lenient_num(v):
    if isinstance(v, str):
        s0 = v.strip().replace("\u00b1", "").replace("+/-", "").replace("+-", "").strip()
        if s0 and _numeric_like(s0):
            return _num_or_str(s0)
        m = re.match(r"^([+-]?\d+(?:\.\d+)?)\s*(?:%|percent|percentage points?|[a-zA-Z\u00b0]+)$", s0)
        if m:
            return _num_or_str(m.group(1))
    return v


def _unit_num(v, unit):
    if not isinstance(v, str) or not unit:
        return v
    m = re.match(r"^\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([A-Za-z\u00b0\u2103%/][A-Za-z0-9\u00b0\u2103%/.^_-]*)\s*$", v)
    if not m:
        return v
    aliases = {"\u00b0c": "degc", "\u2103": "degc", "celsius": "degc", "degc": "degc", "deg c": "degc"}
    suf = m.group(2).strip().lower().replace(" ", "")
    u = str(unit).strip().lower().replace(" ", "")
    if aliases.get(suf, suf) == aliases.get(u, u):
        return _num_or_str(m.group(1))
    return v


_MATH_PREFIX = re.compile(r"(?<![A-Za-z0-9_])(?:math|numpy|np)\.(?=[A-Za-z_][A-Za-z0-9_]*\s*\()")
_LN_CALL = re.compile(r"(?<![A-Za-z0-9_])ln\s*\(")


def _clean_expr(e, strip_assignment=True):
    if not isinstance(e, str):
        return None
    s0 = e.strip()
    if not s0:
        return None
    for a, b in (("\u2264", "<="), ("\u2265", ">="), ("\u00d7", "*"), ("\u2212", "-"), ("\u00f7", "/"), ("\u2260", "!=")):
        if a in s0:
            s0 = s0.replace(a, b)
    s0 = _MATH_PREFIX.sub("", s0)
    s0 = _LN_CALL.sub("log(", s0)
    if strip_assignment:
        m = re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*(?:\([^)]*\))?\s*=\s*([^=].*)$", s0)
        if m:
            s0 = m.group(1).strip()
    if "^" in s0:
        s0 = s0.replace("^", "**")
    return s0 or None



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
    force_cat = str(_ci(item, "type", "dtype", "kind", "value_type") or "").lower() in ("categorical", "category", "enum", "discrete_str", "string")
    dom_min = dom_max = dom_step = None
    dom_values = None
    domain = _ci(item, "domain", "value_domain", "allowed_domain")
    if isinstance(domain, dict):
        inner = _ci(domain, "values", "levels", "allowed", "options", "choices", "grid", "listed", "items", "enum", "labels")
        if inner is not None:
            dom_values = inner
        else:
            dom_min = _ci(domain, "min", "minimum", "low", "lower", "lo", "lower_bound", "min_value", "start")
            dom_max = _ci(domain, "max", "maximum", "high", "upper", "hi", "upper_bound", "max_value", "end")
            dom_step = _ci(domain, "step", "step_size", "increment", "resolution", "granularity", "spacing")
    elif isinstance(domain, (list, tuple)):
        dom_values = list(domain)
    elif isinstance(domain, str) and domain.strip():
        dom_values = domain
    values = _ci(item, "values", "levels", "allowed", "options", "candidates", "grid", "choices", "allowed_values", "discrete_values", "list", "value_options", "enum", "candidate_values")
    if values is None and dom_values is not None:
        values = dom_values
    if isinstance(values, dict):
        inner = _ci(values, "values", "levels", "allowed", "options", "choices", "grid", "listed", "items", "enum", "labels")
        if inner is not None:
            values = inner
        else:
            vmin = _ci(values, "min", "minimum", "low", "lower", "lo", "lower_bound", "min_value", "start")
            vmax = _ci(values, "max", "maximum", "high", "upper", "hi", "upper_bound", "max_value", "end")
            vstep = _ci(values, "step", "step_size", "increment", "resolution", "granularity", "spacing")
            dom_min = dom_min if dom_min is not None else vmin
            dom_max = dom_max if dom_max is not None else vmax
            dom_step = dom_step if dom_step is not None else vstep
            values = None
    if isinstance(values, str):
        if "," in values or ";" in values:
            values = [x.strip() for x in re.split(r"[,;]", values) if x.strip()]
        else:
            values = [values.strip()]
    bounds = _ci(item, "bounds", "range", "limits", "allowed_range", "allowed_bounds")
    lo = _ci(item, "min", "minimum", "low", "lower", "lower_bound", "min_value", "lo")
    hi = _ci(item, "max", "maximum", "high", "upper", "upper_bound", "max_value", "hi")
    if isinstance(bounds, dict):
        lo = lo if lo is not None else _ci(bounds, "min", "minimum", "low", "lower", "lo", "start")
        hi = hi if hi is not None else _ci(bounds, "max", "maximum", "high", "upper", "hi", "end")
    elif isinstance(bounds, (list, tuple)) and len(bounds) == 2:
        lo = lo if lo is not None else bounds[0]
        hi = hi if hi is not None else bounds[1]
    step = _ci(item, "step", "step_size", "increment", "resolution", "granularity", "spacing")
    if lo is None:
        lo = dom_min
    if hi is None:
        hi = dom_max
    if step is None:
        step = dom_step
    fixed = _ci(item, "fixed", "fixed_value", "frozen", "constant")
    default = _ci(item, "default", "nominal", "baseline", "initial", "reference_value")
    role = str(_ci(item, "role", "category", "class") or "decision").lower()
    source = _ci(item, "source", "basis", "reference", "origin", "provenance", "note", "description", "definition", "rationale", "justification", "clause")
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
            v = _unwrap_val(v)
            if isinstance(v, dict):
                v = _ci(v, "value", "level", "name", "label", "val", "id")
            vals.append(v)
        if force_cat:
            p["values"] = [str(v) for v in vals]
        else:
            parsed = [_num_or_str(_unit_num(v, unit)) for v in vals]
            if all(isinstance(x, (int, float, Decimal)) for x in parsed):
                p["values"] = parsed
            else:
                p["values"] = [str(v) for v in vals]
    if lo is not None:
        p["min"] = _num_or_str(_unit_num(lo, unit))
    if hi is not None:
        p["max"] = _num_or_str(_unit_num(hi, unit))
    if step is not None:
        p["step"] = _num_or_str(_unit_num(step, unit))
    if fixed is not None:
        p["fixed"] = _num_or_str(_unit_num(fixed, unit))
    if default is not None:
        p["default"] = _num_or_str(_unit_num(default, unit))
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


def _extract_expr(text):
    s0 = text.strip()
    for a, b in (("\u2264", "<="), ("\u2265", ">="), ("\u00d7", "*"), ("\u2212", "-"), ("\u00f7", "/"), ("\u2260", "!=")):
        s0 = s0.replace(a, b)
    if not s0 or len(s0) > 300:
        return None
    try:
        s0.encode("ascii")
    except UnicodeEncodeError:
        return None
    s0 = re.sub(r"\bAND\b", "and", s0)
    s0 = re.sub(r"\bOR\b", "or", s0)
    s0 = re.sub(r"\b(?:must be|should be|has to be|is required to be|shall be)\b", " ", s0, flags=re.I)
    s0 = re.sub(r"\b(?:at most|no more than|not more than)\b", " <=", s0, flags=re.I)
    s0 = re.sub(r"\b(?:at least|no less than|not less than)\b", " >=", s0, flags=re.I)
    s0 = _MATH_PREFIX.sub("", s0)
    s0 = _LN_CALL.sub("log(", s0)
    s0 = s0.replace("^", "**")
    s0 = re.sub(r"(?<![<>!=])=(?!=)", "==", s0)
    if not re.search(r"<=|>=|==|!=|<|>|\bin\b", s0):
        return None
    s0 = re.sub(r"\s+", " ", s0).strip()
    try:
        e = SafeExpr(s0)
    except EvalError:
        return None
    if not e.names:
        return None
    return s0


def _norm_expr_text(s):
    s = s.strip()
    ex = _extract_expr(s)
    if ex:
        return ex
    return _clean_expr(s, strip_assignment=False) or s


def _parse_cond(c):
    if isinstance(c, str):
        return {"expr": _norm_expr_text(c)}
    if not isinstance(c, dict):
        return None
    for k in ("expr", "formula", "expression", "predicate", "constraint", "condition"):
        e = _ci(c, k)
        if isinstance(e, str) and e.strip():
            return {"expr": _norm_expr_text(e)}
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
        s0 = item.strip()
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\s*(<=|>=|<|>|==|!=)\s*(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)", s0)
        if m:
            op = _norm_op(m.group(2))
            val = _num_or_str(m.group(3))
            if op in ("<=", "<"):
                return {"id": f"C{idx}", "kind": "bound", "param": m.group(1), "max": val, "strict": op == "<", "severity": "hard", "source": s0}
            if op in (">=", ">"):
                return {"id": f"C{idx}", "kind": "bound", "param": m.group(1), "min": val, "strict": op == ">", "severity": "hard", "source": s0}
            if op == "==":
                return {"id": f"C{idx}", "kind": "allowed", "param": m.group(1), "values": [val], "severity": "hard", "source": s0}
        ex0 = _norm_expr_text(s0)
        return {"id": f"C{idx}", "kind": "expr", "expr": ex0, "severity": "hard", "source": ""}
    if not isinstance(item, dict):
        return None
    cid = _ci(item, "id", "constraint_id", "cid", "name", "key", "code", "constraint_code", "rule_id", "label")
    cid = str(cid).strip() if cid not in (None, "") else f"C{idx}"
    hint = str(_ci(item, "kind", "type", "category", "constraint_type", "constraint_class", "rule_type", "class") or "").lower().strip()
    sev_raw = str(_ci(item, "severity", "level", "priority", "importance", "status") or "").lower()
    hard_raw = str(_ci(item, "hard", default="")).lower()
    is_soft = (bool(_ci(item, "optional", "soft", default=False)) or any(w in sev_raw for w in ("soft", "prefer", "warn", "optional", "nice", "\u4f4e"))
               or ("soft" in hint) or hard_raw in ("false", "no", "0"))
    severity = "soft" if is_soft else "hard"
    src = _ci(item, "source", "basis", "reference", "origin", "clause", "section", "note", "description", "text", "rationale", "justification")
    source = src if isinstance(src, str) else (json.dumps(src, ensure_ascii=False) if src is not None else "")
    base = {"id": cid, "severity": severity, "source": source}

    def with_base(d):
        out = dict(base)
        out.update(d)
        return out

    cond = _ci(item, "if", "when", "condition", "if_clause", "antecedent")
    then = _ci(item, "then", "require", "requirement", "consequence", "constraint", "then_clause", "consequent")
    if cond is not None and then is not None and hint in ("", "implies", "if_then", "conditional", "implication", "rule", "condition", "conditional_rule", "logic", "constraint", "relation", "if_then_rule"):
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
    if isinstance(a, str) and isinstance(b, str) and a.strip() and b.strip() and hint in ("", "not_both", "mutex", "mutually_exclusive", "exclusive", "incompatible", "notboth", "exclusion"):
        va = _ci(item, "values", "values_a", "value_a", "a_values")
        vb = _ci(item, "values_b", "value_b", "b_values")
        if va is not None and vb is not None:
            return with_base({"kind": "not_both", "a": {"param": a.strip(), "op": "in", "value": va if isinstance(va, list) else [va]}, "b": {"param": b.strip(), "op": "in", "value": vb if isinstance(vb, list) else [vb]}})
    if hint in ("not_both", "mutex", "mutually_exclusive", "exclusive", "incompatible", "notboth", "exclusion"):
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
    for k in ("expr", "formula", "expression", "predicate", "inequality", "constraint_expr", "rule_expr", "math", "relation_expr", "constraint", "constraint_text", "constraint_expression", "definition", "logical_expression", "requirement_expr", "condition_expr"):
        e = _ci(item, k)
        if isinstance(e, str) and e.strip():
            return with_base({"kind": "expr", "expr": _norm_expr_text(e)})
    bval = _unwrap_val(_ci(item, "budget", "max_cost", "cost_limit", "cost_cap", "cost_budget", "max_budget"))
    if bval is None and hint in ("budget", "max_cost", "cost", "cost_limit", "budget_limit"):
        bval = _unwrap_val(_ci(item, "value", "limit", "max", "amount"))
    if bval is not None and hint not in ("bound", "range") and not isinstance(bval, (dict, list)):
        return with_base({"kind": "max_cost", "value": _num_or_str(bval)})
    tval = _unwrap_val(_ci(item, "time_budget", "time_budget_hours", "max_time", "max_time_hours", "max_hours", "hours", "time_limit", "time_limit_hours"))
    if tval is not None and not isinstance(tval, (dict, list)):
        return with_base({"kind": "max_time", "value": _num_or_str(tval)})
    tv0 = _unwrap_val(_ci(item, "value", "limit"))
    if hint in ("max_time", "time", "time_limit", "time_budget") and tv0 is not None and not isinstance(tv0, (dict, list)):
        return with_base({"kind": "max_time", "value": _num_or_str(tv0)})
    terms = _ci(item, "terms", "coefficients", "coeffs", "weights")
    rhs = _unwrap_val(_ci(item, "rhs", "right", "value", "limit", "cap"))
    op = _norm_op(_ci(item, "op", "operator", "relation", "comparison"), "<=")
    lhs = _ci(item, "lhs", "left")
    if isinstance(terms, dict) and rhs is not None and not isinstance(rhs, (dict, list)):
        return with_base({"kind": "linear", "terms": {str(k): _num_or_str(v) for k, v in terms.items()}, "op": op, "rhs": _num_or_str(rhs)})
    if isinstance(terms, list) and rhs is not None and not isinstance(rhs, (dict, list)):
        d = {}
        for t in terms:
            if not isinstance(t, dict):
                d = None
                break
            pn = _ci(t, "param", "parameter", "name", "variable")
            if not isinstance(pn, str):
                d = None
                break
            d[pn] = _num_or_str(_ci(t, "coeff", "coefficient", "weight", "factor", "value", default=1))
        if d:
            return with_base({"kind": "linear", "terms": d, "op": op, "rhs": _num_or_str(rhs)})
    if lhs is not None and rhs is not None and not isinstance(rhs, (dict, list)):
        if isinstance(lhs, dict):
            return with_base({"kind": "linear", "terms": {str(k): _num_or_str(v) for k, v in lhs.items()}, "op": op, "rhs": _num_or_str(rhs)})
        if isinstance(lhs, str):
            return with_base({"kind": "expr", "expr": f"({lhs}) {op} ({_num_str(rhs) if not isinstance(rhs, str) else rhs})"})
    if op in ("in", "not in", "==", "!="):
        p0i = _ci(item, "param", "parameter", "variable", "factor")
        raw_v = _ci(item, "value", "values", "allowed", "levels", "set", "choices")
        if isinstance(raw_v, (list, tuple)) and raw_v and all(not isinstance(x, (dict, list)) for x in raw_v):
            vals_i = [_num_or_str(x) for x in raw_v]
        elif op in ("in", "not in") and raw_v is not None and not isinstance(raw_v, (dict, list)):
            vals_i = [_num_or_str(raw_v)]
        else:
            vals_i = None
        if isinstance(p0i, str) and p0i.strip() and vals_i:
            if op in ("in", "=="):
                return with_base({"kind": "allowed", "param": p0i.strip(), "values": vals_i})
            return with_base({"kind": "forbidden", "assign": {p0i.strip(): vals_i}})
    p0 = _ci(item, "param", "parameter", "variable", "factor")
    if isinstance(p0, str) and p0.strip() and (hint in BOUND_HINTS or hint in ("", "bound", "range", "constraint", "limit") or any(k in item for k in ("min", "max", "minimum", "maximum", "low", "high", "upper", "lower", "limit"))):
        lo = _ci(item, "min", "minimum", "low", "lower", "lower_bound", "lo")
        hi = _ci(item, "max", "maximum", "high", "upper", "upper_bound", "hi")
        v = _unwrap_val(_ci(item, "value", "limit", "threshold"))
        lo = None if isinstance(lo, (dict, list)) else lo
        hi = None if isinstance(hi, (dict, list)) else hi
        if lo is None and hi is None and v is not None and not isinstance(v, (dict, list)):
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
                    return with_base({"kind": "allowed", "param": p0.strip(), "values": [_num_or_str(v)]})
        if lo is not None or hi is not None:
            out2 = {"kind": "bound", "param": p0.strip()}
            if lo is not None:
                out2["min"] = _num_or_str(lo)
            if hi is not None:
                out2["max"] = _num_or_str(hi)
            if _ci(item, "strict") is True:
                out2["strict"] = True
            return with_base(out2)
    plist = _ci(item, "params", "parameters", "variables")
    if isinstance(plist, list) and plist and all(isinstance(x, str) for x in plist):
        rhs2 = _unwrap_val(_ci(item, "rhs", "value", "limit", "max", "budget"))
        if rhs2 is not None and not isinstance(rhs2, (dict, list)):
            w = _ci(item, "weights", "coefficients")
            terms2 = {x: (_num_or_str(w.get(x, 1)) if isinstance(w, dict) else 1) for x in plist}
            return with_base({"kind": "linear", "terms": terms2, "op": op, "rhs": _num_or_str(rhs2)})
    allowed = _ci(item, "allowed", "allowed_values", "one_of", "in")
    if isinstance(allowed, (list, tuple)) and isinstance(p0, str):
        return with_base({"kind": "allowed", "param": p0.strip(), "values": [_num_or_str(v) for v in allowed]})
    forbidden = _ci(item, "forbidden", "exclude", "excluded", "not_allowed")
    if forbidden is not None:
        if isinstance(p0, str) and isinstance(forbidden, (list, tuple)):
            return with_base({"kind": "forbidden", "assign": {p0.strip(): [_num_or_str(v) for v in forbidden]}})
        if isinstance(forbidden, dict):
            assign = {}
            for k, v in forbidden.items():
                assign[str(k)] = [_num_or_str(x) for x in (v if isinstance(v, list) else [v])]
            return with_base({"kind": "forbidden", "assign": assign})
    if hint in ("", "expr", "expression", "inequality", "linear", "predicate", "rule", "logic", "formula", "constraint", "condition", "range", "bound", "limit", "requirement", "restriction", "hard", "hard_rule"):
        for k in ("text", "rule", "statement", "formal", "predicate_text", "description", "description_en", "note", "requirement", "definition", "constraint"):
            tv = _ci(item, k)
            if isinstance(tv, str) and tv.strip():
                ex = _extract_expr(tv)
                if ex:
                    return with_base({"kind": "expr", "expr": ex})
    notes.append({"level": "warning", "path": f"constraints[{idx}]", "note": f"constraint '{cid}' could not be normalized automatically; add it via a spec override"})
    return {"id": cid, "kind": "unsupported", "raw": item, "severity": severity, "source": source}


RESOURCE_SCALAR_CLOSURE = ("budget", "cost_budget", "max_budget", "per_run_budget", "max_cost_per_run", "budget_per_run", "total_budget", "campaign_budget", "overall_budget", "budget_total", "max_total_budget", "currency", "time_budget_hours", "time_budget", "time_expr", "time_formula", "booking", "instrument_booking", "booking_contract")


def _lenient_price(v):
    if isinstance(v, dict):
        v = _ci(v, "amount", "value", "unit_price", "price", "rate", "cost")
    if _numeric_like(v):
        return _num_or_str(v)
    if isinstance(v, str):
        s = re.sub(r"(?<=\d),(?=\d)", "", v)
        nums = re.findall(r"[-+]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", s)
        if len(nums) == 1:
            return _num_or_str(nums[0])
    return v


def _parse_term(item, idx, notes, path):
    if not isinstance(item, dict):
        return None
    price = _ci(item, *PRICE_KEYS)
    if price is None:
        return None
    price = _lenient_price(price)
    if price is None or price == "":
        return None
    name = _ci(item, "item", "name", "resource", "label", "description", "material", "consumable") or f"item_{idx+1}"
    unit = _ci(item, "unit", "units", "uom", "per", "pricing_unit") or ""
    qty = _ci(item, *QTY_KEYS)
    if isinstance(qty, dict):
        qty = _ci(qty, "expr", "expression", "value", "formula", "quantity", "amount")
    if qty is None:
        qty = 1
        notes.append({"level": "info", "path": path, "note": f"term '{name}' has no quantity; using 1"})
    if isinstance(qty, str):
        q = qty.strip()
        nq = _num_or_str(q)
        if isinstance(nq, (int, float, Decimal)):
            q = nq
        else:
            m = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)\s*[A-Za-z%/][A-Za-z0-9\u00b0%./_-]*", q)
            q = _num_or_str(m.group(1)) if m else q
    else:
        q = _num_or_str(qty)
    source = _ci(item, "source", "basis", "reference", "origin", "note", "clause", "vendor")
    source = source if isinstance(source, str) else (json.dumps(source, ensure_ascii=False) if source is not None else "")
    tid = str(_ci(item, "id", "term_id", "key") or f"T{idx+1}")
    return {"id": tid, "item": str(name).strip(), "unit": unit.strip() if isinstance(unit, str) else str(unit),
            "unit_price": _num_or_str(price), "quantity": q, "source": source.strip() if source else ""}


def _normalize_booking_dict(bk):
    out = dict(bk)
    low = {str(k).lower(): k for k in bk}
    for dst, keys in (("max_runs", ("max_runs", "max_runs_total", "total_runs", "max_experiments", "runs", "run_budget", "run_limit")),
                      ("available_hours", ("available_hours", "hours", "total_hours", "max_total_hours", "time_budget_hours", "time_budget", "max_hours", "instrument_hours")),
                      ("booked_hours", ("booked_hours",)),
                      ("instrument", ("instrument",)),
                      ("equipment", ("equipment",))):
        if any(str(k).lower() == dst for k in out):
            continue
        for sk in keys:
            if sk in low:
                vv = bk[low[sk]]
                if isinstance(vv, (dict, list)):
                    continue
                if dst in ("instrument", "equipment"):
                    out[dst] = str(vv)
                elif _numeric_like(vv):
                    out[dst] = _num_or_str(vv)
                else:
                    out[dst] = vv
                low[dst] = dst
                break
    return out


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
            b = None
            bdict = None
            for bk_key in ("budget", "per_run_budget", "max_cost_per_run", "cost_limit", "max_cost", "budget_per_run", "per_experiment_budget", "cost_budget", "max_budget"):
                bv = _ci(v, bk_key)
                if bv is None:
                    continue
                if isinstance(bv, dict):
                    if bdict is None:
                        bdict = bv
                elif not isinstance(bv, list):
                    b = bv
                    break
            if b is not None:
                set_field("budget", _num_or_str(b), path)
            elif bdict is not None:
                bb = _ci(bdict, "per_run", "per_run_budget", "per_experiment", "per_experiment_budget", "single_run", "run", "amount", "value", "cap", "limit")
                if bb is not None and not isinstance(bb, (dict, list)):
                    set_field("budget", _num_or_str(bb), path)
                bt = _ci(bdict, "total", "total_budget", "campaign", "campaign_budget", "overall", "overall_budget", "budget_total")
                if bt is not None and not isinstance(bt, (dict, list)):
                    set_field("total_budget", _num_or_str(bt), path)
            tb = _ci(v, "total_budget", "campaign_budget", "overall_budget", "budget_total", "max_total_budget")
            if tb is not None and not isinstance(tb, (dict, list)):
                set_field("total_budget", _num_or_str(tb), path)
            th = _ci(v, "time_budget_hours", "time_budget", "max_hours", "instrument_hours", "hours_budget", "max_time", "max_total_hours", "total_hours", "time_limit_hours")
            if th is not None and not isinstance(th, (dict, list)):
                set_field("time_budget_hours", _num_or_str(th), path)
            te = _ci(v, "time_expr", "time_formula", "duration_expr", "run_time_expr", "duration")
            if isinstance(te, str):
                set_field("time_expr", te.strip(), path)
            bk = _ci(v, "booking", "instrument_booking", "schedule", "availability", "calendar", "booking_contract")
            if isinstance(bk, dict):
                nb = _normalize_booking_dict(bk)
                if nb:
                    set_field("booking", nb, path)
            else:
                bkeys = {}
                for src_k, dst_k in (("max_runs", "max_runs"), ("max_runs_total", "max_runs"), ("max_experiments", "max_experiments"),
                                     ("total_runs", "max_runs"), ("available_hours", "available_hours"), ("total_hours", "available_hours"),
                                     ("max_total_hours", "available_hours"), ("time_budget_hours", "available_hours"),
                                     ("booked_hours", "booked_hours"), ("instrument", "instrument"), ("equipment", "equipment")):
                    vv = v.get(src_k)
                    if vv is None or dst_k in bkeys or isinstance(vv, (dict, list)) or not isinstance(vv, (int, float, str)):
                        continue
                    if dst_k in ("instrument", "equipment"):
                        bkeys[dst_k] = str(vv)
                    elif _numeric_like(vv):
                        bkeys[dst_k] = _num_or_str(vv)
                if bkeys:
                    set_field("booking", bkeys, path)
            if not isinstance(bk, dict):
                direct_bk = {}
                for src_k, dst_k in (("max_runs", "max_runs"), ("max_runs_total", "max_runs"), ("total_runs", "max_runs"),
                                     ("max_experiments", "max_experiments"), ("available_hours", "available_hours"),
                                     ("total_hours", "available_hours"), ("max_total_hours", "available_hours"),
                                     ("max_hours", "available_hours"), ("booked_hours", "booked_hours")):
                    vv = _ci(v, src_k)
                    if vv is None or dst_k in direct_bk or isinstance(vv, (dict, list)):
                        continue
                    if _numeric_like(vv):
                        direct_bk[dst_k] = _num_or_str(vv)
                if direct_bk:
                    set_field("booking", direct_bk, path)
            found_terms = False
            for tk in ("terms", "items", "line_items", "cost_items", "prices", "price_table", "price_list", "fees", "charges", "price_items", "resource_items", "cost_terms", "unit_prices", "price_schedule", "cost_lines", "cost_components", "pricing_items"):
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
            if kl in ("booking", "instrument_booking", "booking_contract"):
                if isinstance(v, dict):
                    set_field("booking", _normalize_booking_dict(v), f"$.{k}")
                continue
            if isinstance(v, (dict, list)):
                continue
            if kl in ("budget", "cost_budget", "max_budget", "per_run_budget", "max_cost_per_run", "budget_per_run"):
                set_field("budget", _num_or_str(v), f"$.{k}")
            elif kl in ("total_budget", "campaign_budget", "overall_budget", "budget_total", "max_total_budget"):
                set_field("total_budget", _num_or_str(v), f"$.{k}")
            elif kl == "currency":
                set_field("currency", str(v).strip().upper(), f"$.{k}")
            elif kl in ("time_budget_hours", "time_budget"):
                set_field("time_budget_hours", _num_or_str(v), f"$.{k}")
            elif kl in ("time_expr", "time_formula"):
                set_field("time_expr", str(v).strip(), f"$.{k}")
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
    name = _ci(item, "name", "metric", "response", "target", "label", "key", "id", "response_name", "variable") or default_name
    unit = _ci(item, "unit", "units", "uom", "response_unit") or ""
    if isinstance(unit, dict):
        unit = _ci(unit, "symbol", "label", "name", "unit") or ""
    if not isinstance(unit, str):
        unit = str(unit)
    direction = _ci(item, "direction", "sense", "goal", "optimize", "mode", "objective", "optimization_direction", "criterion", "polarity")
    d = None
    if isinstance(direction, str):
        dl = direction.lower()
        if any(w in dl for w in ("min", "\u6700\u5c0f", "\u964d\u4f4e", "\u51cf\u5c11", "lower")):
            d = "minimize"
        elif any(w in dl for w in ("max", "\u6700\u5927", "\u63d0\u9ad8", "\u63d0\u5347", "\u589e\u52a0", "higher")):
            d = "maximize"
    expr = _ci(item, "expression", "formula", "model", "response_formula", "function", "equation", "response_expression", "response_function", "objective_function", "predictor", "response_equation", "formula_text")
    if isinstance(expr, dict):
        expr = _ci(expr, "expression", "formula", "expr", "equation", "function", "body", "text")
    if expr is not None and not isinstance(expr, str):
        expr = None
    if isinstance(expr, str):
        expr = _clean_expr(expr)
    tol = _ci(item, "tolerance", "acceptable_fluctuation", "acceptable_variation", "fluctuation", "tolerance_pct_points", "noise", "noise_sd", "sd_limit", "acceptable_range", "acceptance_tolerance", "tolerance_value")
    if isinstance(tol, dict):
        tol = _ci(tol, "value", "max", "limit", "absolute", "abs", "band", "half_width", "tolerance")
        if isinstance(tol, dict):
            tol = _ci(tol, "value", "max", "limit")
    tol = _lenient_num(tol)
    unc = _ci(item, "uncertainty", "prediction_sd", "se", "standard_error", "prediction_uncertainty", "prediction_standard_error", "measurement_uncertainty")
    if isinstance(unc, dict):
        unc = _ci(unc, "value", "sd", "standard_error", "se", "max", "absolute")
    unc = _lenient_num(unc)
    meas = _ci(item, "measurement", "measurement_method", "method", "assay", "readout", "protocol", "procedure", "measurement_protocol", "readout_method", "instrument")
    if isinstance(meas, (dict, list)):
        meas = json.dumps(meas, ensure_ascii=False)
    src = _ci(item, "source", "basis", "reference", "origin", "note", "description")
    if not isinstance(src, str):
        src = json.dumps(src, ensure_ascii=False) if src is not None else ""
    out = {"name": str(name).strip(), "unit": unit.strip(), "direction": d,
           "expression": expr.strip() if isinstance(expr, str) and expr.strip() else None,
           "tolerance": _num_or_str(tol) if tol is not None else None,
           "uncertainty": _num_or_str(unc) if unc is not None else None,
           "measurement": meas if isinstance(meas, str) else "", "source": src.strip() if src else ""}
    lims = []
    for k in ("max", "maximum", "upper", "limit_max"):
        v = _unwrap_val(_ci(item, k))
        if v is not None and not isinstance(v, (dict, list)):
            lims.append({"op": "<=", "value": _num_or_str(v)})
            break
    for k in ("min", "minimum", "lower", "limit_min"):
        v = _unwrap_val(_ci(item, k))
        if v is not None and not isinstance(v, (dict, list)):
            lims.append({"op": ">=", "value": _num_or_str(v)})
            break
    if not lims:
        container = _ci(item, "limits", "limit", "acceptance", "acceptance_criteria", "acceptance_limits", "acceptance_range")
        if isinstance(container, dict):
            for k in ("max", "maximum", "upper"):
                v = _unwrap_val(_ci(container, k))
                if v is not None and not isinstance(v, (dict, list)):
                    lims.append({"op": "<=", "value": _num_or_str(v)})
                    break
            for k in ("min", "minimum", "lower"):
                v = _unwrap_val(_ci(container, k))
                if v is not None and not isinstance(v, (dict, list)):
                    lims.append({"op": ">=", "value": _num_or_str(v)})
                    break
    out["limit"] = lims[0] if lims else None
    if len(lims) > 1:
        out["limits"] = lims
    return out


def _parse_history(val, spec_params, resp_name, notes):
    raw_items = []
    if isinstance(val, list):
        raw_items = val
    elif isinstance(val, dict):
        for k in ("records", "rows", "observations", "history", "data", "items", "entries", "runs", "trials"):
            if isinstance(val.get(k), list):
                raw_items = val[k]
                break
        if not raw_items and isinstance(val.get("columns"), list) and isinstance(val.get("rows"), list):
            cols = [str(c) for c in val["columns"]]
            raw_items = [dict(zip(cols, r)) for r in val["rows"] if isinstance(r, list)]
    pnames = [p["name"] for p in spec_params]
    punits = {p["name"]: p.get("unit", "") for p in spec_params}
    out = []
    for i, rec in enumerate(raw_items):
        if not isinstance(rec, dict):
            continue
        params = {}
        nested = _ci(rec, "params", "parameters", "inputs", "x", "settings", "conditions", "factors", "parameter_values", "config", "configuration")
        if isinstance(nested, dict):
            for pn in pnames:
                v = _lookup_ci(nested, pn)
                if v is not None:
                    params[pn] = _num_or_str(_unit_num(_unwrap_val(v), punits.get(pn, "")))
        for pn in pnames:
            if pn not in params:
                v = _lookup_ci(rec, pn)
                if v is not None:
                    params[pn] = _num_or_str(_unit_num(_unwrap_val(v), punits.get(pn, "")))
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
        sd = _ci(rec, "sd", "std", "stderr", "uncertainty", "error", "sigma", "response_sd", "std_error")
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
    punits = {p["name"]: p.get("unit", "") for p in spec_params}
    entries = []
    if isinstance(val, list):
        entries = [(None, v) for v in val]
    elif isinstance(val, dict):
        inner = None
        for k in ("plans", "candidates", "versions", "items", "list", "candidate_plans", "plan_versions", "proposals"):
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
        pid = _ci(item, "id", "plan_id", "name", "label", "key", "version_id", "code") or key or f"v{i+1}"
        pid = str(pid)
        if pid in used_ids:
            k = 2
            while f"{pid}_{k}" in used_ids:
                k += 1
            pid = f"{pid}_{k}"
        used_ids.add(pid)
        ver = _ci(item, "version", "plan_version", "rev", "revision", "tag", "label")
        nested = _ci(item, "params", "parameters", "values", "settings", "x", "conditions", "parameter_values", "assignment", "config", "configuration", "plan_parameters", "param_values", "setpoints", "set_points", "operating_parameters", "parameter_settings", "parameter_assignment")
        params = {}
        if isinstance(nested, list):
            d2 = {}
            for e in nested:
                if isinstance(e, dict):
                    pn2 = _ci(e, "name", "param", "parameter", "key", "variable")
                    vv = _ci(e, "value", "level", "setting", "val")
                    if isinstance(pn2, str) and vv is not None:
                        d2[pn2.strip()] = vv
            nested = d2
        if isinstance(nested, dict):
            for pn in pnames:
                v = _lookup_ci(nested, pn)
                if v is not None:
                    params[pn] = _num_or_str(_unit_num(_unwrap_val(v), punits.get(pn, "")))
        for pn in pnames:
            if pn not in params:
                v = _lookup_ci(item, pn)
                if v is not None:
                    params[pn] = _num_or_str(_unit_num(_unwrap_val(v), punits.get(pn, "")))
        note = _ci(item, "notes", "note", "rationale", "description", "comment", "summary", "explanation", "justification", "review", "remarks")
        source = _ci(item, "source", "basis", "reference", "origin", "provenance")
        out.append({"id": pid, "version": str(ver) if ver is not None else str(key if key is not None else pid),
                    "params": params, "notes": note if isinstance(note, str) else (json.dumps(note, ensure_ascii=False) if note is not None else ""),
                    "source": source if isinstance(source, str) else (json.dumps(source, ensure_ascii=False) if source is not None else "")})
    return out


def _parse_search(raw, res, notes):
    s = {}
    mapping = {
        "run_budget": ("run_budget", "evaluation_budget", "n_runs", "runs", "max_experiments", "experiment_budget", "budget_runs", "max_runs", "run_limit"),
        "batch_size": ("batch_size", "batch", "points_per_round", "per_round", "batch_count"),
        "max_rounds": ("max_rounds", "rounds", "n_rounds", "iterations", "max_iterations", "round_limit"),
        "improvement_tolerance": ("improvement_tolerance", "min_improvement", "resolution", "delta", "min_gain"),
        "total_budget": ("total_budget", "campaign_budget", "budget"),
    }
    search_low = {x.lower() for x in SEARCH_KEYS}
    for sc in _search_scopes(raw):
        for k, v in sc.items():
            if str(k).lower() not in search_low or not isinstance(v, dict):
                continue
            for outk, keys in mapping.items():
                if outk in s:
                    continue
                val = _ci(v, *keys)
                if val is not None and not isinstance(val, (dict, list)):
                    num = _num_or_str(val)
                    if isinstance(num, (int, float, Decimal)):
                        s[outk] = num
    booking = res.get("booking") if isinstance(res, dict) else None
    if "run_budget" not in s and isinstance(booking, dict):
        v = _ci(booking, "max_runs", "run_budget", "max_experiments", "runs", "max_runs_total", "total_runs")
        if v is not None and not isinstance(v, (dict, list)):
            num = _num_or_str(v)
            if isinstance(num, (int, float, Decimal)):
                s["run_budget"] = num
    if "total_budget" not in s and isinstance(res, dict) and res.get("total_budget") is not None:
        s["total_budget"] = res["total_budget"]
    return s


def _parse_evidence(val, raw):
    out = []

    def add_items(v, container=None):
        items = v if isinstance(v, list) else ([v] if v not in (None, "", {}, []) else [])
        for rec in items:
            if isinstance(rec, str) and rec.strip():
                out.append({"item": rec.strip(), "source": container or ""})
            elif isinstance(rec, dict):
                text = _ci(rec, "claim", "item", "text", "description", "note", "title", "material", "name", "content", "summary", "quote", "excerpt", "statement", "value", "fact", "citation", "snippet", "finding")
                src = _ci(rec, "source", "reference", "locator", "location", "path", "file", "filename", "file_name", "document", "source_id", "citation", "origin", "url", "doi", "page", "section", "id")
                if src is not None and not isinstance(src, str):
                    src = json.dumps(src, ensure_ascii=False)
                if text is None:
                    text = json.dumps(rec, ensure_ascii=False)
                elif not isinstance(text, str):
                    text = json.dumps(text, ensure_ascii=False)
                quote = _ci(rec, "quote", "excerpt", "snippet", "finding")
                if isinstance(quote, str) and quote.strip() and quote.strip() != text.strip():
                    text = text.strip() + ": " + quote.strip()
                if not src and container:
                    src = container
                out.append({"item": text, "source": src or ""})

    if isinstance(val, dict):
        inner = None
        for k in ("items", "materials", "documents", "papers", "sources", "records", "evidence", "references", "notes", "entries", "rows", "list"):
            if isinstance(val.get(k), list):
                inner = val[k]
                break
        if inner is not None:
            add_items(inner)
        elif any(isinstance(v, (dict, list)) for v in val.values()):
            for k, v in val.items():
                if isinstance(v, (dict, list)):
                    add_items(v, container=str(k))
                elif isinstance(v, str) and v.strip():
                    out.append({"item": v.strip()[:2000], "source": str(k)})
        else:
            add_items(val)
    else:
        add_items(val)
    if isinstance(raw, dict):
        for k in ("source", "citation", "reference", "background", "context", "abstract", "summary", "source_material"):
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
            out.append({"id": str(rid), "text": text if isinstance(text, str) else ("" if text is None else json.dumps(text, ensure_ascii=False)),
                        "severity": str(sev), "mitigation": mit if isinstance(mit, str) else ("" if mit is None else json.dumps(mit, ensure_ascii=False)), "source": str(src)})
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


def _constraint_dedupe_key(c):
    kind = c.get("kind")
    if kind == "expr":
        return ("expr", re.sub(r"\s+", "", str(c.get("expr", ""))))
    if kind == "bound":
        return ("bound", c.get("param"), str(c.get("min")), str(c.get("max")), bool(c.get("strict")))
    if kind in ("max_cost", "max_time"):
        return (kind, str(c.get("value")))
    if kind == "allowed":
        return ("allowed", c.get("param"), json.dumps(c.get("values"), ensure_ascii=False, sort_keys=True, default=str))
    if kind == "forbidden":
        return ("forbidden", json.dumps(c.get("assign"), ensure_ascii=False, sort_keys=True, default=str))
    if kind == "linear":
        return ("linear", json.dumps(c.get("terms"), ensure_ascii=False, sort_keys=True, default=str), c.get("op"), str(c.get("rhs")))
    if kind == "implies":
        return ("implies", json.dumps([c.get("if"), c.get("then")], ensure_ascii=False, sort_keys=True, default=str))
    if kind == "not_both":
        return ("not_both", json.dumps([c.get("a"), c.get("b")], ensure_ascii=False, sort_keys=True, default=str))
    return ("raw", json.dumps(c.get("raw"), ensure_ascii=False, sort_keys=True, default=str))


def _constraint_items(val):
    out = []
    if isinstance(val, list):
        out.extend(val)
    elif isinstance(val, dict):
        inner = None
        for k in ("items", "list", "constraints", "rules", "entries"):
            if isinstance(val.get(k), list):
                inner = val[k]
                break
        if inner is not None:
            return _constraint_items(inner)
        for k, v in val.items():
            if isinstance(v, dict):
                d = dict(v)
                d.setdefault("id", k)
                out.append(d)
            elif isinstance(v, str):
                out.append(v)
    return out


def _collect_constraints(raw, notes):
    groups = []
    seen_vals = set()
    for keys, forced in ((CONSTRAINT_KEYS, None), (HARD_CONSTRAINT_KEYS, "hard"), (SOFT_CONSTRAINT_KEYS, "soft")):
        target = {x.lower() for x in keys}
        for sc in _search_scopes(raw):
            for k, v in sc.items():
                kl = str(k).lower()
                if kl not in target or v in (None, "", [], {}):
                    continue
                tag = (kl, id(v))
                if tag in seen_vals:
                    continue
                seen_vals.add(tag)
                groups.append((kl, v, forced))
    out = []
    by_key = {}
    used_ids = set()
    n = 0
    for key_name, val, forced in groups:
        for item in _constraint_items(val):
            n += 1
            c = _parse_constraint(item, n, notes)
            if not c:
                continue
            if forced == "soft":
                c["severity"] = "soft"
            elif forced == "hard":
                c["severity"] = "hard"
            k = _constraint_dedupe_key(c)
            prev = by_key.get(k)
            if prev is not None:
                if forced == "soft" and prev.get("severity") != "soft":
                    prev["severity"] = "soft"
                continue
            base_id = str(c.get("id") or f"C{n}")
            cid = base_id
            kk = 2
            while cid in used_ids:
                cid = f"{base_id}_{kk}"
                kk += 1
            c["id"] = cid
            used_ids.add(cid)
            by_key[k] = c
            out.append(c)
    return out


def _parse_validation(val):
    out = []

    def add_item(it, container=None):
        if isinstance(it, str) and it.strip():
            out.append({"id": f"V{len(out)+1}", "item": it.strip(), "description": "", "method": "", "owner": "", "source": container or ""})
            return
        if not isinstance(it, dict):
            return
        text = _ci(it, "item", "text", "description", "name", "requirement", "check", "validation", "rule", "title", "statement", "value", "task")
        vid = _ci(it, "id", "key", "code", "name") or f"V{len(out)+1}"
        method = _ci(it, "method", "how", "procedure", "approach", "automated_check", "verification", "criterion", "criteria", "acceptance")
        owner = _ci(it, "owner", "role", "responsible", "who")
        src = _ci(it, "source", "basis", "reference") or container or ""
        if text is None:
            text = json.dumps(it, ensure_ascii=False)
        elif not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False)
        out.append({"id": str(vid), "item": text, "description": str(_ci(it, "details", "detail", "description") or ""),
                    "method": method if isinstance(method, str) else ("" if method is None else json.dumps(method, ensure_ascii=False)),
                    "owner": owner if isinstance(owner, str) else ("" if owner is None else str(owner)),
                    "source": src if isinstance(src, str) else ("" if src is None else json.dumps(src, ensure_ascii=False))})

    if isinstance(val, list):
        for it in val:
            add_item(it)
    elif isinstance(val, dict):
        inner = None
        for k in ("checks", "items", "requirements", "validations", "tasks", "steps", "list", "records"):
            if isinstance(val.get(k), list):
                inner = val[k]
                break
        if inner is not None:
            for it in inner:
                add_item(it)
        elif any(k in val for k in ("item", "text", "description", "check", "requirement", "validation", "statement")) and not any(isinstance(v, (dict, list)) for v in val.values()):
            add_item(val)
        else:
            for k, v in val.items():
                if isinstance(v, dict):
                    d = dict(v)
                    d.setdefault("id", k)
                    add_item(d, container=k)
                elif isinstance(v, str):
                    add_item({"id": k, "item": v}, container=k)
                elif isinstance(v, list):
                    for x in v:
                        add_item(x, container=k)
    return out


def _pick_response(raw):
    keys = {x.lower() for x in RESPONSE_KEYS}
    str_cand = None
    for sc in _search_scopes(raw):
        for k, v in sc.items():
            if str(k).lower() not in keys or v in (None, "", [], {}):
                continue
            if isinstance(v, (dict, list)):
                return v
            if isinstance(v, str) and str_cand is None:
                ex = _extract_expr(v)
                if ex is None and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v.strip()):
                    ex = v.strip()
                if ex is not None:
                    str_cand = ex
    return str_cand


def _expr_names(spec):
    syms = symbol_map(spec)
    params = spec.get("parameters") or []
    reserved = {"cost", "total_cost", "total_time", "time_hours", "response"}
    symbols = set(syms.values())
    placeholders = {p["name"]: syms[p["name"]] for p in params if isinstance(p.get("name"), str) and p.get("name") in syms}
    aliases = set()
    for p in params:
        name = p.get("name")
        if isinstance(name, str) and name.isidentifier() and name not in reserved and name not in symbols and name not in aliases:
            aliases.add(name)
    base = symbols | reserved | aliases
    used = set(base)
    extra_names = set()
    for j, rx in enumerate(spec.get("responses_extra") or []):
        rname = rx.get("name") or f"response_{j+1}"
        sym = opt_io.extra_symbol(rname, used)
        used.add(sym)
        extra_names.add(sym)
        if isinstance(rname, str) and rname.isidentifier() and rname not in used:
            used.add(rname)
            extra_names.add(rname)
    response_alias = None
    rname = (spec.get("response") or {}).get("name")
    if isinstance(rname, str) and rname.isidentifier() and rname not in used:
        response_alias = rname
    constraint_names = base | extra_names | ({response_alias} if response_alias else set())
    return syms, placeholders, base, extra_names, constraint_names


def _retarget_response_constraints(spec, notes):
    syms = set(symbol_map(spec).values())
    pnames = {p.get("name") for p in spec.get("parameters") or [] if isinstance(p, dict)}
    targets = set()
    if "response" not in pnames:
        targets.add("response")
    rname = (spec.get("response") or {}).get("name")
    if isinstance(rname, str) and rname.strip() and rname.strip() not in pnames and rname.strip() not in syms:
        targets.add(rname.strip())
    _, _, _, extra_names, _ = _expr_names(spec)
    for rx in spec.get("responses_extra") or []:
        nm = rx.get("name") if isinstance(rx, dict) else None
        if isinstance(nm, str) and nm.strip() and nm.strip() not in pnames and nm.strip() not in syms:
            targets.add(nm.strip())
    for n in extra_names:
        if n not in pnames and n not in syms:
            targets.add(n)

    def lit(v):
        if isinstance(v, bool):
            return "True" if v else "False"
        if isinstance(v, str):
            if _numeric_like(v):
                return _num_str(v)
            return repr(v)
        return _num_str(v)

    def cond_expr(cond):
        if not isinstance(cond, dict) or "expr" in cond:
            return None
        p = cond.get("param")
        if p not in targets:
            return None
        op = cond.get("op", "==")
        val = cond.get("value")
        if op in ("in", "not in"):
            vals = val if isinstance(val, list) else [val]
            if op == "in":
                return " or ".join(f"{p} == {lit(v)}" for v in vals)
            return " and ".join(f"{p} != {lit(v)}" for v in vals)
        return f"{p} {op} {lit(val)}"

    changed = []
    for c in spec.get("constraints") or []:
        if not isinstance(c, dict):
            continue
        kind = c.get("kind")
        if kind == "bound" and c.get("param") in targets:
            p = c["param"]
            parts = []
            strict = bool(c.get("strict"))
            if c.get("min") is not None:
                parts.append(f"{p} {'>' if strict else '>='} {lit(c['min'])}")
            if c.get("max") is not None:
                parts.append(f"{p} {'<' if strict else '<='} {lit(c['max'])}")
            if parts:
                for k in ("param", "min", "max", "strict"):
                    c.pop(k, None)
                c["kind"] = "expr"
                c["expr"] = " and ".join(parts)
                changed.append(str(c.get("id")))
        elif kind == "allowed" and c.get("param") in targets:
            p = c["param"]
            vals = c.get("values")
            if isinstance(vals, list) and vals:
                for k in ("param", "values"):
                    c.pop(k, None)
                c["kind"] = "expr"
                c["expr"] = " or ".join(f"{p} == {lit(v)}" for v in vals)
                changed.append(str(c.get("id")))
        elif kind in ("implies", "not_both"):
            for ck in (("if", "then") if kind == "implies" else ("a", "b")):
                ex = cond_expr(c.get(ck))
                if ex:
                    c[ck] = {"expr": ex}
    if changed:
        notes.append({"level": "info", "path": "constraints", "note": "constraints on the response value were rewritten as response expressions: " + ", ".join(changed)})
    return spec


def _downgrade_bad_exprs(spec, notes):
    syms, placeholders, base_names, extra_names, constraint_names = _expr_names(spec)
    pnames = {p.get("name") for p in spec.get("parameters") or [] if isinstance(p, dict)}

    def mark(c, reason, raw0):
        c["kind"] = "unsupported"
        c["raw"] = raw0
        c["reason"] = reason
        c.pop("expr", None)
        notes.append({"level": "warning", "path": "constraints", "note": "constraint '" + str(c.get("id")) + "' could not be enforced automatically (" + reason + "); it is kept as unsupported and reported in risks and confirmations"})

    def check_cond(cond):
        if not isinstance(cond, dict):
            return "condition is not an object"
        if "expr" in cond:
            try:
                e = SafeExpr(cond.get("expr", ""), placeholders)
            except EvalError as exc:
                return str(exc)
            unknown = sorted(e.names - constraint_names)
            if unknown:
                return "unknown variable(s): " + ", ".join(unknown)
            return None
        p = cond.get("param")
        if p not in pnames:
            return "unknown parameter: " + str(p)
        return None

    for c in spec.get("constraints") or []:
        if not isinstance(c, dict):
            continue
        kind = c.get("kind")
        reason = None
        raw0 = c.get("raw")
        if kind == "expr":
            expr_text = c.get("expr", "")
            try:
                e = SafeExpr(expr_text, placeholders)
                unknown = sorted(e.names - constraint_names)
                if unknown:
                    reason = "unknown variable(s): " + ", ".join(unknown)
            except EvalError as exc:
                reason = str(exc)
            if raw0 is None:
                raw0 = expr_text
        elif kind in ("bound", "allowed"):
            if c.get("param") not in pnames:
                reason = "unknown parameter: " + str(c.get("param"))
            if raw0 is None:
                raw0 = {k: c.get(k) for k in ("param", "min", "max", "strict", "values") if c.get(k) is not None}
        elif kind == "implies":
            reason = check_cond(c.get("if")) or check_cond(c.get("then"))
            if raw0 is None:
                raw0 = {"if": c.get("if"), "then": c.get("then")}
        elif kind == "not_both":
            reason = check_cond(c.get("a")) or check_cond(c.get("b"))
            if raw0 is None:
                raw0 = {"a": c.get("a"), "b": c.get("b")}
        elif kind == "linear":
            terms = c.get("terms") if isinstance(c.get("terms"), dict) else {}
            bad = [k for k in terms if k not in pnames]
            if bad:
                reason = "unknown parameter: " + ", ".join(map(str, bad))
            if raw0 is None:
                raw0 = {"terms": terms, "op": c.get("op"), "rhs": c.get("rhs")}
        elif kind == "forbidden":
            assign = c.get("assign") if isinstance(c.get("assign"), dict) else {}
            bad = [k for k in assign if k not in pnames]
            if bad:
                reason = "unknown parameter: " + ", ".join(map(str, bad))
            if raw0 is None:
                raw0 = {"assign": assign}
        else:
            continue
        if reason:
            mark(c, reason, raw0)
    return spec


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
    hyps = []
    for k in ("hypothesis", "hypotheses", "research_hypothesis", "scientific_hypothesis", "hypothesis_text", "null_hypothesis"):
        for sc in scopes[:3]:
            v = sc.get(k)
            if isinstance(v, str) and v.strip() and v.strip() not in hyps:
                hyps.append(v.strip())
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, str) and x.strip() and x.strip() not in hyps:
                        hyps.append(x.strip())
    spec["hypothesis_text"] = " ".join(hyps)[:2000]
    _, pval = _pick(raw, PARAM_KEYS)
    if pval is None:
        _, dval = _pick(raw, ("domain", "parameter_space", "design_space", "search_space"))
        if isinstance(dval, dict):
            inner = _ci(dval, "parameters", "params", "bounded_parameters", "variables", "factors", "decision_variables", "parameter_domains", "inputs")
            if isinstance(inner, (list, tuple)):
                pval = list(inner)
            elif isinstance(inner, dict) and not any(k in inner for k in ("min", "max", "values", "fixed", "step", "domain")):
                pval = inner
            else:
                pval = dval
        elif isinstance(dval, list) and dval and all(isinstance(x, dict) for x in dval):
            pval = dval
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
    rval = _pick_response(raw)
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
    spec["constraints"] = _collect_constraints(raw, notes)
    _retarget_response_constraints(spec, notes)
    _downgrade_bad_exprs(spec, notes)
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
    contract_keys = {x.lower() for x in CONTRACT_KEYS}
    for sc in scopes:
        for k, v in sc.items():
            if str(k).lower() in contract_keys and v not in (None, "", [], {}):
                contract = v
                break
        if contract is not None:
            break
    spec["contract_fields"] = extract_contract_value(contract)
    _, vval = _pick(raw, VALIDATION_KEYS)
    spec["validation_requirements"] = _parse_validation(vval)
    spec["unsupported_constraints"] = [c["id"] for c in spec["constraints"] if c.get("kind") == "unsupported"]
    if spec["unsupported_constraints"]:
        notes.append({"level": "warning", "path": "constraints", "note": "unsupported constraints: " + ", ".join(spec["unsupported_constraints"]) + "; encode them manually in a spec override"})
    for extra_key, aliases in (("controls", ("controls", "control_arms", "control_group", "control_experiment", "control")),
                               ("assumptions", ("assumptions", "assumption", "premises", "working_assumptions"))):
        _, ev = _pick(raw, aliases)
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
    syms, placeholders, base_names, extra_names, constraint_names = _expr_names(spec)
    for j, rx in enumerate(spec.get("responses_extra") or []):
        rname = rx.get("name") or f"response_{j+1}"
        if rx.get("expression"):
            _validate_names_expr(errs, f"extra response {rname}", rx["expression"], placeholders, base_names)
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
            _validate_constraint(c, pmeta, constraint_names, placeholders)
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
            _validate_names_expr(errs, "resource.time_expr", res["time_expr"], placeholders, allowed_expr)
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
                _validate_names_expr(errs, f"term {tid} quantity", q, placeholders, allowed_expr)
            elif D(q, f"term {tid} quantity") < 0:
                errs.append(f"term {tid}: quantity must be >= 0")
    except InputError as exc:
        errs.append(f"resource: {exc}")
    resp = spec.get("response") or {}
    if resp.get("direction") not in ("maximize", "minimize"):
        errs.append(f"response.direction must be maximize or minimize, got {resp.get('direction')!r}")
    if resp.get("expression"):
        _validate_names_expr(errs, "response.expression", resp["expression"], placeholders, allowed_expr)
    for key in ("tolerance", "uncertainty"):
        if resp.get(key) is not None:
            try:
                v = D(resp[key], f"response.{key}")
                if v < 0 or (key == "tolerance" and v == 0):
                    errs.append(f"response.{key} must be {'> 0' if key == 'tolerance' else '>= 0'}")
            except InputError as exc:
                errs.append(f"response.{key}: {exc}")
    def check_limits(label, item):
        lims = []
        if isinstance(item.get("limits"), list):
            lims.extend(item["limits"])
        elif item.get("limit") is not None:
            lims.append(item["limit"])
        for lim in lims:
            if not isinstance(lim, dict) or lim.get("op") not in ("<=", "<", ">=", ">") or lim.get("value") is None:
                errs.append(f"{label}: limit must be {{'op': '<=|>=|...', 'value': number}}")
                continue
            try:
                D(lim["value"], f"{label} limit")
            except InputError as exc:
                errs.append(str(exc))
    check_limits("response", resp)
    for j, rx in enumerate(spec.get("responses_extra") or []):
        check_limits(f"extra response {rx.get('name') or f'response_{j+1}'}", rx)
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
