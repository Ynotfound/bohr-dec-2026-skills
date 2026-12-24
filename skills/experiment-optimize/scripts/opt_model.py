"""Domain expansion, constraint checking, resource cost and response surrogates."""
from __future__ import annotations

import itertools
import math
from decimal import Decimal, InvalidOperation

import opt_io
from opt_io import D, InputError, normalize_unit, convert_unit
from opt_expr import SafeExpr, EvalError


def _dec(v):
    if isinstance(v, Decimal):
        return v
    if isinstance(v, bool):
        raise EvalError("boolean is not a number")
    if isinstance(v, (int, float)):
        return D(v)
    if isinstance(v, str):
        try:
            return D(v)
        except InputError:
            raise EvalError(f"not a number: {v!r}") from None
    raise EvalError(f"not a number: {type(v).__name__}")


def _is_numeric(v):
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, (int, float, Decimal)):
        return True
    if isinstance(v, str):
        try:
            return Decimal(v.strip().replace("\u2212", "-").replace(",", "")).is_finite()
        except InvalidOperation:
            return False
    return False


def _truth(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (Decimal, int, float)):
        return v != 0
    if isinstance(v, str):
        return bool(v)
    return False


def _compare_op(a, op, b):
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    if op == "<=":
        return a <= b
    if op == "<":
        return a < b
    if op == ">=":
        return a >= b
    if op == ">":
        return a > b
    raise InputError(f"unsupported operator {op!r}")


def _excess(a, op, b):
    if op == "<=":
        return a - b if a > b else Decimal(0)
    if op == "<":
        return a - b if a >= b else Decimal(0)
    if op == ">=":
        return b - a if a < b else Decimal(0)
    if op == ">":
        return b - a if a <= b else Decimal(0)
    if op == "==":
        return abs(a - b)
    return Decimal(0)


def expand_domain(p, notes):
    name = p["name"]
    force_cat = p.get("type") == "categorical"
    vals = p.get("values")
    if vals is not None:
        if not isinstance(vals, list) or not vals:
            raise InputError(f"parameter {name}: empty value list")
        if force_cat or any(not _is_numeric(v) for v in vals):
            return sorted(dict.fromkeys(str(v) for v in vals)), "categorical"
        nums = []
        for v in vals:
            d = D(v, f"{name} value")
            if d not in nums:
                nums.append(d)
        return sorted(nums), "numeric"
    if p.get("fixed") is not None:
        v = p["fixed"]
        if not force_cat and _is_numeric(v):
            return [D(v, f"{name} fixed")], "numeric"
        return [str(v)], "categorical"
    lo, hi, step = p.get("min"), p.get("max"), p.get("step")
    if lo is None and hi is None and p.get("default") is not None:
        notes.append({"level": "warning", "path": f"parameter {name}", "note": "no domain given; using default as single level"})
        v = p["default"]
        return ([D(v)], "numeric") if _is_numeric(v) else ([str(v)], "categorical")
    if lo is None or hi is None:
        raise InputError(f"parameter {name}: cannot build domain (need values, fixed, or min and max)")
    lo_d, hi_d = D(lo, f"{name} min"), D(hi, f"{name} max")
    if lo_d > hi_d:
        raise InputError(f"parameter {name}: min {lo_d} > max {hi_d}")
    if step is not None:
        st = D(step, f"{name} step")
        if st <= 0:
            raise InputError(f"parameter {name}: step must be positive")
        out = []
        x = lo_d
        while x <= hi_d:
            out.append(x)
            x += st
            if len(out) > 20000:
                raise InputError(f"parameter {name}: more than 20000 step levels; reduce the range or list values")
        if out and out[-1] < hi_d:
            notes.append({"level": "info", "path": f"parameter {name}", "note": f"max {hi_d} is not on the step grid; last level is {out[-1]}"})
        return out, "numeric"
    notes.append({"level": "warning", "path": f"parameter {name}", "note": f"continuous domain {lo_d}..{hi_d} without step; using 5 evenly spaced levels (assumption)"})
    if lo_d == hi_d:
        return [lo_d], "numeric"
    return [lo_d + (hi_d - lo_d) * Decimal(k) / Decimal(4) for k in range(5)], "numeric"


class Model:
    def __init__(self, spec):
        self.spec = spec
        self.notes = list(spec.get("notes") or [])
        self.warnings = []
        self.symbols = opt_io.symbol_map(spec)
        self.placeholders = {p["name"]: self.symbols[p["name"]] for p in spec["parameters"]}
        self.params = []
        for p in spec["parameters"]:
            vals, kind = expand_domain(p, self.notes)
            lo, hi = p.get("min"), p.get("max")
            dom = {"name": p["name"], "symbol": self.symbols[p["name"]], "unit": p.get("unit", ""),
                   "kind": kind, "values": vals, "source": p.get("source", ""), "role": p.get("role", "decision"),
                   "min_bound": D(lo, f"{p['name']} min") if kind == "numeric" and lo is not None else None,
                   "max_bound": D(hi, f"{p['name']} max") if kind == "numeric" and hi is not None else None,
                   "step": D(p["step"], f"{p['name']} step") if kind == "numeric" and p.get("step") is not None else None,
                   "index": {v: i for i, v in enumerate(vals)}}
            self.params.append(dom)
        self.param_by_name = {d["name"]: d for d in self.params}
        self.known_names = set(self.symbols.values()) | {"cost", "total_cost", "total_time", "time_hours", "response"}
        self.alias_names = {}
        for p in spec["parameters"]:
            nm = p.get("name")
            if isinstance(nm, str) and nm.isidentifier() and nm not in self.known_names and nm not in self.alias_names:
                self.alias_names[nm] = nm
                self.known_names.add(nm)
        self.expr_names = set(self.symbols.values()) | set(self.alias_names)
        self.extra_responses = []
        used = set(self.known_names)
        for j, rx in enumerate(spec.get("responses_extra") or []):
            rname = rx.get("name") or f"response_{j+1}"
            sym = opt_io.extra_symbol(rname, used)
            used.add(sym)
            entry = {"name": rname, "symbol": sym, "unit": rx.get("unit", ""), "expression": None,
                     "limit": rx.get("limit"), "limits": rx.get("limits"), "alias": None}
            if rx.get("expression"):
                e = SafeExpr(rx["expression"], self.placeholders)
                unknown = e.names - (self.known_names - {"response"})
                if unknown:
                    raise InputError(f"extra response {rname}: unknown variable(s) {sorted(unknown)}")
                entry["expression"] = e
            self.extra_responses.append(entry)
            self.known_names.add(sym)
            if isinstance(rname, str) and rname.isidentifier() and rname not in self.known_names:
                self.known_names.add(rname)
                used.add(rname)
                entry["alias"] = rname
        self._init_resource()
        self._init_response()
        self.response_alias = None
        rn = self.response_name
        if isinstance(rn, str) and rn.isidentifier() and rn not in self.known_names and rn not in self.alias_names:
            self.response_alias = rn
            self.known_names.add(rn)
        self._compile_constraints()

    def _init_resource(self):
        r = self.spec.get("resource") or {}
        self.currency = r.get("currency") or ""
        self.budget = D(r["budget"], "resource.budget") if r.get("budget") is not None else None
        self.total_budget = D(r["total_budget"], "resource.total_budget") if r.get("total_budget") is not None else None
        self.time_budget = D(r["time_budget_hours"], "resource.time_budget_hours") if r.get("time_budget_hours") is not None else None
        self.booking = r.get("booking") if isinstance(r.get("booking"), dict) else None
        if self.time_budget is None and self.booking:
            low_bk = {str(k).lower(): v for k, v in self.booking.items()}
            for k in ("available_hours", "hours", "time_budget_hours", "booked_hours", "total_hours", "max_total_hours", "max_hours", "instrument_hours", "time_budget"):
                if low_bk.get(k) is not None:
                    self.time_budget = D(low_bk.get(k), "booking.available_hours")
                    self.warnings.append("booking available_hours used as the instrument time budget")
                    break
        self.terms = []
        for i, t in enumerate(r.get("terms") or []):
            tid = str(t.get("id") or f"T{i+1}")
            price = D(t.get("unit_price", 0), f"term {tid} unit_price")
            if price < 0:
                raise InputError(f"term {tid}: negative unit_price")
            qraw = t.get("quantity", 1)
            if isinstance(qraw, str):
                q = SafeExpr(qraw, self.placeholders)
                unknown = q.names - self.expr_names
                if unknown:
                    raise InputError(f"term {tid}: unknown variable(s) {sorted(unknown)}")
            else:
                q = D(qraw, f"term {tid} quantity")
                if q < 0:
                    raise InputError(f"term {tid}: negative quantity")
            self.terms.append({"id": tid, "item": t.get("item", ""), "unit": t.get("unit", ""),
                               "unit_price": price, "quantity": q, "source": t.get("source", "")})
        te = r.get("time_expr")
        self.time_expr = None
        if te is not None:
            if isinstance(te, str):
                if te.strip():
                    e = SafeExpr(te, self.placeholders)
                    unknown = e.names - self.expr_names
                    if unknown:
                        raise InputError(f"resource.time_expr: unknown variable(s) {sorted(unknown)}")
                    self.time_expr = e
            else:
                self.time_expr = D(te, "resource.time_expr")

    def _has_time_model(self):
        if self.time_expr is not None:
            return True
        return any(normalize_unit(t["unit"]) == "hour" for t in self.terms)

    def _init_response(self):
        resp = dict(self.spec.get("response") or {})
        self.response_name = resp.get("name", "response")
        self.response_unit = resp.get("unit", "")
        self.direction = resp.get("direction", "maximize")
        self.tolerance = D(resp["tolerance"]) if resp.get("tolerance") is not None else None
        self.measurement = resp.get("measurement", "") or ""
        self.data_issues = []
        if resp.get("expression"):
            e = SafeExpr(resp["expression"], self.placeholders)
            unknown = e.names - self.expr_names
            if unknown:
                raise InputError(f"response expression: unknown variable(s) {sorted(unknown)}")
            unc = D(resp["uncertainty"]) if resp.get("uncertainty") is not None else None
            self.response = {"kind": "expression", "name": self.response_name, "unit": self.response_unit,
                             "expression": e, "uncertainty": unc,
                             "description": {"type": "expression", "expression": resp["expression"], "n_used": None}}
        else:
            self.response = SurrogateResponse(self, resp)
            self.response.description["n_excluded"] = len(self.spec.get("history") or []) - len(self.response.usable)

    @staticmethod
    def _limit_list(item):
        lims = []
        if isinstance(item.get("limits"), list):
            lims.extend(item["limits"])
        elif item.get("limit") is not None:
            lims.append(item["limit"])
        return [x for x in lims if isinstance(x, dict)]

    def _append_limit_expr(self, out, target, lim, source):
        op = lim.get("op")
        val = lim.get("value")
        if op not in ("<=", "<", ">=", ">") or val is None:
            return
        try:
            v = D(val, source)
        except InputError:
            return
        text = f"{target} {op} {opt_io.num_text(v)}"
        for c in out:
            if c.get("expr") == text:
                return
        out.append({"id": "R_response_limit", "kind": "expr", "expr": text, "severity": "hard", "source": source, "_auto": True})

    def _has_equivalent_constraint(self, combined, auto):
        ak = auto["kind"]
        for c in combined:
            if c.get("kind") != ak:
                continue
            if ak == "bound" and c.get("param") == auto["param"]:
                if auto.get("min") is not None and (c.get("min") is None or D(c["min"]) != auto["min"]):
                    continue
                if auto.get("max") is not None and (c.get("max") is None or D(c["max"]) != auto["max"]):
                    continue
                return True
            if ak in ("max_cost", "max_time") and c.get("value") is not None and D(c["value"]) == auto["value"]:
                return True
            if ak == "expr" and c.get("expr") is not None and auto.get("expr") is not None:
                if str(c.get("expr", "")).replace(" ", "") == str(auto.get("expr", "")).replace(" ", ""):
                    return True
        return False

    def _compile_constraints(self):
        auto = []
        for dom in self.params:
            if dom["min_bound"] is not None or dom["max_bound"] is not None:
                c = {"id": f"D_{dom['name']}", "kind": "bound", "param": dom["name"], "severity": "hard", "source": "parameter domain bounds", "_auto": True}
                if dom["min_bound"] is not None:
                    c["min"] = dom["min_bound"]
                if dom["max_bound"] is not None:
                    c["max"] = dom["max_bound"]
                auto.append(c)
        if self.budget is not None:
            auto.append({"id": "R_budget", "kind": "max_cost", "value": self.budget, "severity": "hard", "source": "resource contract budget", "_auto": True})
        if self.time_budget is not None:
            if self._has_time_model():
                auto.append({"id": "R_time", "kind": "max_time", "value": self.time_budget, "severity": "hard", "source": "resource contract time budget", "_auto": True})
            else:
                self.warnings.append("time budget given but no time model (time_expr or hour-priced terms); R_time is not enforced")
        resp_limits = []
        resp = self.spec.get("response") or {}
        for lim in self._limit_list(resp):
            self._append_limit_expr(resp_limits, self.response_alias or "response", lim, "response acceptance limit")
        for er in self.extra_responses:
            for lim in self._limit_list(er):
                self._append_limit_expr(resp_limits, er.get("alias") or er["symbol"], lim, "extra response acceptance limit")
        auto.extend(resp_limits)
        explicit = [c for c in (self.spec.get("constraints") or []) if c.get("kind") != "unsupported"]
        combined = []
        used_ids = set()
        for i, c in enumerate(explicit):
            cc = dict(c)
            cc["id"] = str(c.get("id") or f"C{i+1}")
            cc["_auto"] = False
            combined.append(cc)
            used_ids.add(cc["id"])
        for c in auto:
            if self._has_equivalent_constraint(combined, c):
                continue
            cc = dict(c)
            cid = c["id"]
            k = 2
            while cid in used_ids:
                cid = f"{c['id']}_{k}"
                k += 1
            cc["id"] = cid
            combined.append(cc)
            used_ids.add(cid)
        self.constraints = [self._compile_one(c) for c in combined]

    def _compile_cond(self, cond):
        if "expr" in cond:
            e = SafeExpr(cond["expr"], self.placeholders)
            unknown = e.names - self.known_names
            if unknown:
                raise InputError(f"unknown variable(s) {sorted(unknown)} in condition")

            def check(env, pv, cost, time):
                try:
                    v = e.evaluate(env)
                except EvalError as exc:
                    return ("error", str(exc), None)
                if _truth(v):
                    return ("pass", "", None)
                return ("violation", f"condition {cond['expr']!r} is false (value {opt_io.fmt_expr_value(v)})", None)

            return {"text": cond["expr"], "check": check}
        p = cond.get("param")
        if p not in self.param_by_name:
            raise InputError(f"unknown parameter {p!r}")
        dom = self.param_by_name[p]
        op = cond.get("op", "==")
        val = cond.get("value")
        if dom["kind"] == "numeric":
            if op in ("in", "not in"):
                vals = [D(v) for v in (val if isinstance(val, list) else [val])]
                text = f"{p} {op} {[opt_io.num_text(v) for v in vals]}"

                def check(env, pv, cost, time):
                    hit = pv[p] in vals
                    ok = hit if op == "in" else not hit
                    return ("pass", "", None) if ok else ("violation", f"{p}={opt_io.num_text(pv[p])} fails {text}", None)

                return {"text": text, "check": check}
            v = D(val)
            text = f"{p} {op} {opt_io.num_text(v)}"

            def check(env, pv, cost, time):
                if _compare_op(pv[p], op, v):
                    return ("pass", "", None)
                return ("violation", f"{p}={opt_io.num_text(pv[p])} fails {text}", None)

            return {"text": text, "check": check}
        if op in ("in", "not in"):
            vals = [str(x) for x in (val if isinstance(val, list) else [val])]
            text = f"{p} {op} {vals}"

            def check(env, pv, cost, time):
                hit = pv[p] in vals
                ok = hit if op == "in" else not hit
                return ("pass", "", None) if ok else ("violation", f"{p}={pv[p]!r} fails {text}", None)

            return {"text": text, "check": check}
        s = str(val)
        text = f"{p} {op} {s!r}"

        def check(env, pv, cost, time):
            ok = (pv[p] == s) if op == "==" else (pv[p] != s)
            if ok:
                return ("pass", "", None)
            return ("violation", f"{p}={pv[p]!r} fails {text}", None)

        return {"text": text, "check": check}

    def _compile_one(self, c):
        kind = c.get("kind")
        cid = str(c.get("id"))
        severity = c.get("severity", "hard")
        source = c.get("source", "")
        base = {"id": cid, "kind": kind, "severity": severity, "source": source, "auto": bool(c.get("_auto"))}
        if kind == "expr":
            expr_text = c["expr"]
            expr = SafeExpr(expr_text, self.placeholders)
            unknown = expr.names - self.known_names
            if unknown:
                raise InputError(f"constraint {cid}: unknown variable(s) {sorted(unknown)}")

            def check(env, pv, cost, time):
                try:
                    v = expr.evaluate(env)
                except EvalError as exc:
                    return ("error", str(exc), None)
                if _truth(v):
                    return ("pass", "", None)
                return ("violation", f"expression {expr_text!r} is false (value {opt_io.fmt_expr_value(v)})", None)

            base.update({"text": expr_text, "check": check, "relax": {"type": "expr", "expr": expr_text}})
            return base
        if kind == "bound":
            p = c["param"]
            lo = D(c["min"]) if c.get("min") is not None else None
            hi = D(c["max"]) if c.get("max") is not None else None
            strict = bool(c.get("strict"))

            def check(env, pv, cost, time):
                v = pv[p]
                if lo is not None and (v < lo or (strict and v == lo)):
                    return ("violation", f"{p}={opt_io.num_text(v)} is below minimum {opt_io.num_text(lo)}{' (strict)' if strict else ''}; shortfall {opt_io.num_text(lo - v)}", lo - v)
                if hi is not None and (v > hi or (strict and v == hi)):
                    return ("violation", f"{p}={opt_io.num_text(v)} exceeds maximum {opt_io.num_text(hi)}{' (strict)' if strict else ''} by {opt_io.num_text(v - hi)}", v - hi)
                return ("pass", "", None)

            text = f"{opt_io.num_text(lo) + ' <= ' if lo is not None else ''}{p}{' <= ' + opt_io.num_text(hi) if hi is not None else ''}"
            base.update({"text": text, "param": p, "min": lo, "max": hi, "strict": strict, "check": check,
                         "relax": {"type": "bound", "param": p, "min": lo, "max": hi, "strict": strict}})
            return base
        if kind == "implies":
            cond = self._compile_cond(c["if"])
            then = self._compile_cond(c["then"])

            def check(env, pv, cost, time):
                s1, d1, _ = cond["check"](env, pv, cost, time)
                if s1 == "error":
                    return ("error", f"if-clause: {d1}", None)
                if s1 == "violation":
                    return ("pass", "", None)
                s2, d2, ex2 = then["check"](env, pv, cost, time)
                if s2 == "error":
                    return ("error", f"then-clause: {d2}", None)
                if s2 == "violation":
                    return ("violation", f"if {cond['text']} then {then['text']} violated: {d2}", ex2)
                return ("pass", "", None)

            base.update({"text": f"if {cond['text']} then {then['text']}", "check": check, "relax": {"type": "implies"}})
            return base
        if kind == "not_both":
            ca = self._compile_cond(c["a"])
            cb = self._compile_cond(c["b"])

            def check(env, pv, cost, time):
                sa, da, _ = ca["check"](env, pv, cost, time)
                if sa == "error":
                    return ("error", f"a-clause: {da}", None)
                if sa == "violation":
                    return ("pass", "", None)
                sb, db, _ = cb["check"](env, pv, cost, time)
                if sb == "error":
                    return ("error", f"b-clause: {db}", None)
                if sb == "pass":
                    return ("violation", f"both conditions hold: {ca['text']} and {cb['text']}", None)
                return ("pass", "", None)

            base.update({"text": f"not both ({ca['text']}) and ({cb['text']})", "check": check, "relax": {"type": "not_both"}})
            return base
        if kind == "linear":
            terms = {k: D(v) for k, v in c["terms"].items()}
            op = c.get("op", "<=")
            rhs = D(c["rhs"])
            for k in terms:
                if k not in self.param_by_name:
                    raise InputError(f"constraint {cid}: unknown parameter {k!r}")

            def check(env, pv, cost, time):
                lhs = sum((co * pv[k] for k, co in terms.items()), Decimal(0))
                if _compare_op(lhs, op, rhs):
                    return ("pass", "", None)
                ex = _excess(lhs, op, rhs)
                return ("violation", f"linear form = {opt_io.num_text(lhs)} violates {op} {opt_io.num_text(rhs)} (excess {opt_io.num_text(ex)})", ex)

            text = " + ".join(f"{opt_io.num_text(co)}*{k}" for k, co in terms.items()) + f" {op} {opt_io.num_text(rhs)}"
            base.update({"text": text, "check": check, "relax": {"type": "linear", "terms": terms, "op": op, "rhs": rhs}})
            return base
        if kind == "max_cost":
            val = D(c["value"])

            def check(env, pv, cost, time):
                if _compare_op(cost, "<=", val):
                    return ("pass", "", None)
                return ("violation", f"total cost {opt_io.num_text(cost)} exceeds budget {opt_io.num_text(val)} by {opt_io.num_text(cost - val)}", cost - val)

            base.update({"text": f"total_cost <= {opt_io.num_text(val)}", "value": val, "check": check, "relax": {"type": "max_cost", "value": val}})
            return base
        if kind == "max_time":
            val = D(c["value"])

            def check(env, pv, cost, time):
                if time is None:
                    return ("error", "no time model available to check time limit", None)
                if _compare_op(time, "<=", val):
                    return ("pass", "", None)
                return ("violation", f"total time {opt_io.num_text(time)} h exceeds limit {opt_io.num_text(val)} h by {opt_io.num_text(time - val)}", time - val)

            base.update({"text": f"total_time <= {opt_io.num_text(val)}", "value": val, "check": check, "relax": {"type": "max_time", "value": val}})
            return base
        if kind == "allowed":
            p = c["param"]
            dom = self.param_by_name[p]
            vals = [D(v) if dom["kind"] == "numeric" else str(v) for v in c.get("values") or []]

            def check(env, pv, cost, time):
                if pv[p] in vals:
                    return ("pass", "", None)
                return ("violation", f"{p}={pv[p]!r} not in allowed values {[str(v) for v in vals]}", None)

            base.update({"text": f"{p} in {[str(v) for v in vals]}", "check": check, "relax": {"type": "allowed", "param": p, "values": vals}})
            return base
        if kind == "forbidden":
            assign = {}
            for k, vs in c["assign"].items():
                if k not in self.param_by_name:
                    raise InputError(f"constraint {cid}: unknown parameter {k!r}")
                dom = self.param_by_name[k]
                assign[k] = [D(x) if dom["kind"] == "numeric" else str(x) for x in (vs if isinstance(vs, list) else [vs])]

            def check(env, pv, cost, time):
                if all(pv[k] in vs for k, vs in assign.items()):
                    cond = ", ".join(f"{k} in {[str(x) for x in vs]}" for k, vs in assign.items())
                    return ("violation", f"forbidden combination: {cond}", None)
                return ("pass", "", None)

            text = "forbidden: " + ", ".join(f"{k} in {[str(x) for x in vs]}" for k, vs in assign.items())
            base.update({"text": text, "check": check, "relax": {"type": "forbidden"}})
            return base
        raise InputError(f"constraint {cid}: unsupported kind {kind!r}")

    def compute_cost(self, pv, base_env):
        breakdown = []
        total = Decimal(0)
        hours = Decimal(0)
        has_hour = False
        for t in self.terms:
            q = t["quantity"]
            if isinstance(q, SafeExpr):
                try:
                    qv = _dec(q.evaluate(base_env))
                except EvalError as exc:
                    raise EvalError(f"term {t['id']} quantity: {exc}") from None
            else:
                qv = q
            if qv < 0:
                raise EvalError(f"term {t['id']}: negative quantity {opt_io.num_text(qv)}")
            c = t["unit_price"] * qv
            total += c
            if normalize_unit(t["unit"]) == "hour":
                has_hour = True
                hours += qv
            breakdown.append({"id": t["id"], "item": t["item"], "unit": t["unit"],
                              "unit_price": t["unit_price"], "quantity": qv, "cost": c, "source": t["source"]})
            if abs(total) > Decimal("1e100"):
                raise EvalError("cost overflow")
        if self.time_expr is not None:
            if isinstance(self.time_expr, SafeExpr):
                try:
                    tv = _dec(self.time_expr.evaluate(base_env))
                except EvalError as exc:
                    raise EvalError(f"time_expr: {exc}") from None
            else:
                tv = self.time_expr
            if tv < 0:
                raise EvalError("time_expr returned negative time")
            time_total = tv
        elif has_hour:
            time_total = hours
        else:
            time_total = None
        return total, breakdown, time_total

    def evaluate_point(self, pv):
        base_env = {self.symbols[n]: v for n, v in pv.items()}
        for nm, pn in self.alias_names.items():
            if pn in pv:
                base_env[nm] = pv[pn]
        res = {"params": dict(pv), "cost": None, "cost_breakdown": [], "time_total": None,
               "response": None, "uncertainty": None, "extrapolation": False, "response_error": None,
               "violations": [], "soft_violations": [], "errors": [], "undetermined": False, "extra": {}}
        try:
            total, breakdown, time_total = self.compute_cost(pv, base_env)
        except EvalError as exc:
            res["errors"].append(f"cost/time: {exc}")
            res["undetermined"] = True
            total, breakdown, time_total = None, [], None
        res["cost"] = total
        res["cost_breakdown"] = breakdown
        res["time_total"] = time_total
        full_env = dict(base_env)
        full_env["cost"] = total if total is not None else Decimal(0)
        full_env["total_cost"] = full_env["cost"]
        full_env["total_time"] = time_total if time_total is not None else Decimal(0)
        full_env["time_hours"] = full_env["total_time"]
        for er in self.extra_responses:
            if er["expression"] is not None:
                try:
                    val = er["expression"].evaluate(full_env)
                    if isinstance(val, bool) or not isinstance(val, (Decimal, int, float)):
                        raise EvalError("did not return a number")
                    full_env[er["symbol"]] = _dec(val)
                    if er.get("alias"):
                        full_env[er["alias"]] = full_env[er["symbol"]]
                    res["extra"][er["name"]] = full_env[er["symbol"]]
                except EvalError as exc:
                    res["errors"].append(f"extra response {er['name']}: {exc}")
                    res["undetermined"] = True
        try:
            if self.response["kind"] == "expression":
                val = self.response["expression"].evaluate(base_env)
                if isinstance(val, bool) or not isinstance(val, (Decimal, int, float)):
                    raise EvalError("response expression did not return a number")
                dval = _dec(val)
                res["response"] = dval
                res["uncertainty"] = self.response.get("uncertainty")
            else:
                pred = self.response.predict(pv)
                res["response"] = pred["value"]
                res["uncertainty"] = pred["se"]
                res["extrapolation"] = pred["extrapolation"]
            full_env["response"] = res["response"] if res["response"] is not None else Decimal(0)
            if self.response_alias:
                full_env[self.response_alias] = full_env["response"]
        except EvalError as exc:
            res["response_error"] = str(exc)
            res["undetermined"] = True
        for c in self.constraints:
            status, detail, ex = c["check"](full_env, pv, total if total is not None else Decimal(0), time_total)
            item = {"id": c["id"], "detail": detail, "excess": ex}
            if status == "error":
                res["errors"].append(f"{c['id']}: {detail}")
                res["undetermined"] = True
            elif status == "violation":
                if c["severity"] == "soft":
                    res["soft_violations"].append(item)
                else:
                    res["violations"].append(item)
        res["feasible_hard"] = (not res["undetermined"]) and (not res["violations"])
        res["feasible"] = res["feasible_hard"] and (not res["soft_violations"])
        return res

def value_position(dom, v):
    """Position of value v within its domain as a float in [0, 1], or None if outside a categorical domain."""
    if dom["kind"] == "numeric":
        vals = dom["values"]
        lo, hi = vals[0], vals[-1]
        v = D(v)
        if hi == lo:
            return 0.0 if v == lo else None
        return float((v - lo) / (hi - lo))
    idx = dom["index"].get(v)
    if idx is None:
        return None
    n = len(dom["values"])
    return 0.0 if n <= 1 else idx / float(n - 1)


def level_distance(dom, a, b):
    """Distance between two values in units of domain level steps."""
    if a == b:
        return 0.0
    if dom["kind"] == "numeric":
        pa, pb = value_position(dom, a), value_position(dom, b)
        if pa is None or pb is None:
            return float("inf")
        n = len(dom["values"]) - 1
        return abs(pa - pb) * max(n, 1)
    return 1.0


def plan_distance(model, pv1, pv2):
    return sum(level_distance(d, pv1[d["name"]], pv2[d["name"]]) for d in model.params)


MAX_GRID_POINTS = 200000


def grid_size(model):
    n = 1
    for d in model.params:
        n *= max(1, len(d["values"]))
    return n


def grid_points(model):
    if grid_size(model) > MAX_GRID_POINTS:
        raise InputError(f"parameter grid has more than {MAX_GRID_POINTS} points; reduce domains or split the case")
    names = [d["name"] for d in model.params]
    for combo in itertools.product(*(d["values"] for d in model.params)):
        yield dict(zip(names, combo))


def _fdec(x):
    return Decimal(repr(float(x)))


def _col_name(col):
    if col[0] == "lin":
        return f"z({col[1]})"
    if col[0] == "quad":
        return f"z({col[1]})*z({col[2]})"
    return f"cat({col[1]}={col[2]})"


def _invert_matrix(a):
    n = len(a)
    m = []
    for i in range(n):
        m.append([float(x) for x in a[i]] + [1.0 if j == i else 0.0 for j in range(n)])
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) < 1e-10:
            return None
        if piv != col:
            m[col], m[piv] = m[piv], m[col]
        d = m[col][col]
        m[col] = [x / d for x in m[col]]
        for r in range(n):
            if r != col:
                f = m[r][col]
                if f != 0.0:
                    m[r] = [m[r][c] - f * m[col][c] for c in range(2 * n)]
    return [m[i][n:] for i in range(n)]


class SurrogateResponse(dict):
    """Response model fitted from history records when no analytic expression is given."""

    def __init__(self, model, resp):
        super().__init__()
        self.update({"kind": "surrogate", "name": model.response_name, "unit": model.response_unit,
                     "expression": None, "uncertainty": None})
        self.model = model
        self.raw = resp
        self.usable = []
        self.excluded = []
        self.notes = []
        self.fit = None
        self.no_model_reason = ""
        self.observed = {}
        self.num_stats = {}
        self.cat_levels = {}
        self._clean()
        self._fit()
        self.description = self._describe()
        self["description"] = self.description

    def _clean(self):
        model = self.model
        base_unit = model.response_unit
        for rec in model.spec.get("history") or []:
            rid = str(rec.get("id") or f"row {rec.get('row')}")
            probs = []
            y = rec.get("response")
            if y is None:
                probs.append("missing response")
            elif isinstance(y, (dict, list, bool)) or not _is_numeric(y):
                probs.append(f"non-numeric response {y!r}")
            pv = {}
            rawp = rec.get("params") or {}
            for d in model.params:
                name = d["name"]
                v = rawp.get(name)
                if v is None:
                    probs.append(f"missing parameter {name}")
                    continue
                if d["kind"] == "numeric":
                    if not _is_numeric(v):
                        probs.append(f"non-numeric value {v!r} for {name}")
                        continue
                    pv[name] = D(v)
                else:
                    sv = str(v)
                    if sv not in d["values"]:
                        probs.append(f"value {sv!r} of {name} is not a declared level")
                        continue
                    pv[name] = sv
            if probs:
                self.excluded.append({"id": rid, "reason": "; ".join(probs)})
                continue
            try:
                yv = D(y)
                unit = rec.get("unit") or base_unit
                conv = None
                if unit and base_unit and normalize_unit(unit) != normalize_unit(base_unit):
                    cy = convert_unit(yv, unit, base_unit)
                    if cy is None:
                        raise InputError(f"cannot convert response unit {unit!r} to {base_unit!r}")
                    yv = cy
                    conv = f"{unit} -> {base_unit}"
                sdv = None
                if rec.get("sd") is not None:
                    if not _is_numeric(rec.get("sd")):
                        raise InputError(f"non-numeric sd {rec.get('sd')!r}")
                    sdv = D(rec["sd"])
                    if sdv < 0:
                        raise InputError("negative sd")
                    if conv:
                        sdc = convert_unit(sdv, unit, base_unit)
                        if sdc is not None:
                            sdv = abs(sdc)
            except InputError as exc:
                self.excluded.append({"id": rid, "reason": str(exc)})
                continue
            self.usable.append({"id": rid, "params": pv, "y": yv, "sd": sdv, "unit_fixed": conv})
        if self.excluded:
            self.notes.append(f"{len(self.excluded)} history record(s) excluded during cleaning")

    def _fit(self):
        model = self.model
        n = len(self.usable)
        for d in model.params:
            if d["kind"] == "numeric":
                vals = [u["params"][d["name"]] for u in self.usable]
                if vals:
                    self.observed[d["name"]] = (min(vals), max(vals))
        for d in model.params:
            if d["kind"] != "numeric" or d["name"] not in self.observed:
                continue
            vals = [float(u["params"][d["name"]]) for u in self.usable]
            mean = sum(vals) / len(vals)
            scale = max(abs(v - mean) for v in vals)
            if scale == 0.0:
                scale = 1.0
            self.num_stats[d["name"]] = (mean, scale)
        for d in model.params:
            if d["kind"] == "categorical":
                seen = []
                for u in self.usable:
                    lv = u["params"][d["name"]]
                    if lv not in seen:
                        seen.append(lv)
                if seen:
                    self.cat_levels[d["name"]] = sorted(seen)
        if n == 0:
            self.no_model_reason = "no usable history records to fit a response model"
            return
        num_names = [d["name"] for d in model.params if d["kind"] == "numeric" and d["name"] in self.observed]
        quad_cols = [("lin", a) for a in num_names]
        for i, a in enumerate(num_names):
            for b in num_names[i:]:
                quad_cols.append(("quad", a, b))
        lin_cols = [("lin", a) for a in num_names]
        cat_cols = []
        for d in model.params:
            if d["kind"] == "categorical" and d["name"] in self.cat_levels:
                for lv in self.cat_levels[d["name"]][1:]:
                    cat_cols.append(("cat", d["name"], lv))
        quad_cols = quad_cols + cat_cols
        lin_cols = lin_cols + cat_cols
        n_dummies = sum(len(self.cat_levels.get(d["name"], [])) - 1 for d in model.params if d["kind"] == "categorical")
        p_quad = 1 + len(quad_cols) + n_dummies
        p_lin = 1 + len(lin_cols)
        chosen = None
        if num_names and n >= p_quad + 1:
            chosen = self._fit_ols(quad_cols, "quadratic_ols")
        if chosen is None and n >= p_lin + 1:
            chosen = self._fit_ols(lin_cols, "linear_ols")
        if chosen is not None:
            self.fit = chosen
            if chosen["type"] == "linear_ols" and num_names:
                self.notes.append("not enough history rows for a full quadratic model; fitted a linear surrogate")
            return
        if n >= 2 and num_names:
            self.fit = self._fit_nn()
            self.notes.append("history too small or collinear for regression; using nearest-neighbour interpolation")
        else:
            self.fit = self._fit_mean()
            self.notes.append("using the mean of usable history as the response prediction")

    def _build_x(self, pv, cols):
        row = [1.0]
        for col in cols:
            if col[0] == "lin":
                mean, scale = self.num_stats[col[1]]
                row.append((float(pv[col[1]]) - mean) / scale)
            elif col[0] == "quad":
                ma, sa = self.num_stats[col[1]]
                mb, sb = self.num_stats[col[2]]
                row.append(((float(pv[col[1]]) - ma) / sa) * ((float(pv[col[2]]) - mb) / sb))
            else:
                row.append(1.0 if pv[col[1]] == col[2] else 0.0)
        return row

    def _fit_ols(self, cols, kind):
        rows = [self._build_x(u["params"], cols)[1:] for u in self.usable]
        ys = [float(u["y"]) for u in self.usable]
        n = len(ys)
        selected = []
        for j in range(len(cols)):
            trial = selected + [j]
            mat = [[sum(rows[r][a] * rows[r][b] for r in range(n)) for b in trial] for a in trial]
            if _invert_matrix(mat) is not None:
                selected = trial
        if not selected:
            return None
        p = 1 + len(selected)
        if n < p + 1:
            return None
        X = [[1.0] + [rows[r][j] for j in selected] for r in range(n)]
        xtx = [[sum(X[r][a] * X[r][b] for r in range(n)) for b in range(p)] for a in range(p)]
        inv = _invert_matrix(xtx)
        if inv is None:
            return None
        xty = [sum(X[r][a] * ys[r] for r in range(n)) for a in range(p)]
        beta = [sum(inv[a][b] * xty[b] for b in range(p)) for a in range(p)]
        fitted = [sum(X[r][a] * beta[a] for a in range(p)) for r in range(n)]
        sse = sum((ys[r] - fitted[r]) ** 2 for r in range(n))
        ybar = sum(ys) / n
        sst = sum((y - ybar) ** 2 for y in ys)
        df = n - p
        sigma2 = sse / df if df > 0 else None
        r2 = (1.0 - sse / sst) if sst > 0 else None
        rmse = math.sqrt(sse / df) if df > 0 else None
        cov = [[sigma2 * inv[a][b] for b in range(p)] for a in range(p)] if sigma2 is not None else None
        used_cols = [cols[j] for j in selected]
        return {"type": kind, "cols": used_cols, "beta": beta, "cov": cov, "n": n, "p": p, "df": df,
                "sse": sse, "sst": sst, "r2": r2, "rmse": rmse,
                "dropped": [cols[j] for j in range(len(cols)) if j not in selected]}

    def _fit_nn(self):
        recs = [{"id": u["id"], "params": u["params"], "y": float(u["y"]), "sd": u["sd"]} for u in self.usable]
        return {"type": "nearest_neighbor", "records": recs, "k": min(3, len(recs)), "n": len(recs)}

    def _fit_mean(self):
        ys = [float(u["y"]) for u in self.usable]
        n = len(ys)
        mean = sum(ys) / n
        sd = math.sqrt(sum((y - mean) ** 2 for y in ys) / (n - 1)) if n >= 2 else None
        return {"type": "mean", "mean": mean, "sd": sd, "n": n}

    def _extrapolated(self, pv):
        for name, (lo, hi) in self.observed.items():
            v = pv[name]
            if v < lo or v > hi:
                return True
        return False

    def _check_categorical(self, pv):
        for name, levels in self.cat_levels.items():
            if pv[name] not in levels:
                raise EvalError(f"no history data for {name}={pv[name]!r}; levels with data: {levels}")

    def predict(self, pv):
        if self.fit is None:
            raise EvalError(self.no_model_reason or "no response model available")
        self._check_categorical(pv)
        f = self.fit
        extra = self._extrapolated(pv)
        if f["type"] in ("quadratic_ols", "linear_ols"):
            x = self._build_x(pv, f["cols"])
            val = sum(b * v for b, v in zip(f["beta"], x))
            se = None
            if f["cov"] is not None:
                var = 0.0
                for i in range(len(x)):
                    for j in range(len(x)):
                        var += x[i] * f["cov"][i][j] * x[j]
                se = math.sqrt(max(0.0, var))
            return {"value": _fdec(val), "se": _fdec(se) if se is not None else None, "extrapolation": extra}
        if f["type"] == "nearest_neighbor":
            scored = []
            for rec in f["records"]:
                d2 = 0.0
                for d in self.model.params:
                    name = d["name"]
                    a, b = pv[name], rec["params"][name]
                    if d["kind"] == "numeric":
                        mean, scale = self.num_stats[name]
                        d2 += ((float(a) - mean) / scale - (float(b) - mean) / scale) ** 2
                    elif a != b:
                        d2 += 1.0
                scored.append((math.sqrt(d2), rec))
            scored.sort(key=lambda t: (t[0], t[1]["id"]))
            top = scored[:f["k"]]
            if top[0][0] == 0.0:
                exact = [r for dd, r in scored if dd == 0.0]
                val = sum(r["y"] for r in exact) / len(exact)
                if len(exact) > 1:
                    se = math.sqrt(sum((r["y"] - val) ** 2 for r in exact) / (len(exact) - 1))
                else:
                    sd = exact[0]["sd"]
                    se = float(sd) if sd is not None else None
            else:
                ws = [1.0 / dd for dd, _ in top]
                wsum = sum(ws)
                val = sum(w * r["y"] for w, (_, r) in zip(ws, top)) / wsum
                if len(top) > 1:
                    se = math.sqrt(sum(w * (r["y"] - val) ** 2 for w, (_, r) in zip(ws, top)) / wsum)
                else:
                    sd = top[0][1]["sd"]
                    se = float(sd) if sd is not None else None
            return {"value": _fdec(val), "se": _fdec(se) if se is not None else None, "extrapolation": extra}
        return {"value": _fdec(f["mean"]), "se": _fdec(f["sd"]) if f["sd"] is not None else None, "extrapolation": extra}

    def _describe(self):
        model = self.model
        desc = {"type": "none", "n_usable": len(self.usable), "n_excluded": len(self.excluded),
                "n_history": len(model.spec.get("history") or []),
                "excluded": list(self.excluded), "notes": list(self.notes),
                "observed_ranges": {k: [opt_io.fmt_num(lo), opt_io.fmt_num(hi)] for k, (lo, hi) in self.observed.items()},
                "categorical_levels_with_data": {k: list(v) for k, v in self.cat_levels.items()},
                "extrapolation_rule": "numeric parameter outside its observed history range"}
        if self.fit is None:
            desc["reason"] = self.no_model_reason
            return desc
        f = self.fit
        desc["type"] = f["type"]
        desc["n_model_params"] = f.get("p")
        desc["residual_df"] = f.get("df")
        if f["type"] in ("quadratic_ols", "linear_ols"):
            names = ["1"] + [_col_name(c) for c in f["cols"]]
            desc["features"] = names
            desc["r2"] = f["r2"]
            desc["rmse"] = f["rmse"]
            desc["dropped_collinear_terms"] = [_col_name(c) for c in f["dropped"]]
            desc["coefficients"] = {n: f["beta"][i] for i, n in enumerate(names)}
        elif f["type"] == "nearest_neighbor":
            desc["k"] = f["k"]
            desc["r2"] = None
            desc["rmse"] = None
        else:
            desc["r2"] = None
            desc["rmse"] = f["sd"]
        return desc
