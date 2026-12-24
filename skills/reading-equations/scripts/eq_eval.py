"""Deterministic numeric evaluation of expression ASTs, text expressions and check definitions."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from fractions import Fraction


def _fac(factor):
    if isinstance(factor, Fraction):
        with localcontext() as ctx:
            ctx.prec = PREC
            return Decimal(factor.numerator) / Decimal(factor.denominator)
    return Decimal(factor)


def _mul_fac(value_dec, factor):
    f = _fac(factor)
    with localcontext() as ctx:
        ctx.prec = PREC
        return value_dec * f


def _div_fac(value_dec, factor):
    f = _fac(factor)
    with localcontext() as ctx:
        ctx.prec = PREC
        return value_dec / f

from eq_core import TOOL, EqError, diag
from eq_units import ZERO, UnitError, d_div, d_mul, d_pow, describe_dims, parse_unit, same_dims

PREC = 34
CONSTANTS = {"π": "3.14159265358979323846264338327950288419716939937510582097494459"}
TEXT_FUNCS = {"sqrt": "sqrt", "sin": "sin", "cos": "cos", "tan": "tan", "exp": "exp", "ln": "ln",
              "log": "log", "log10": "lg", "lg": "lg", "abs": "abs"}
REL_CHARS = {"=": "=", "<": "<", ">": ">", "≤": "<=", "≥": ">=", "≠": "!=", "≈": "≈", "∼": "≈"}
NUMERIC_RELATIONS = ("=", "<", "<=", ">", ">=", "≈", "!=")


class EvalError(EqError):
    """Raised when a ready-looking formula cannot be evaluated."""


def to_decimal(value, what="value") -> Decimal:
    if isinstance(value, bool):
        raise EqError("E_BAD_NUMBER", f"{what} must be numeric, got boolean")
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, (int, float)):
        d = Decimal(repr(value)) if isinstance(value, float) else Decimal(value)
    elif isinstance(value, str):
        try:
            d = Decimal(value.strip())
        except InvalidOperation as exc:
            raise EqError("E_BAD_NUMBER", f"{what} is not a decimal number: {value!r}") from exc
    else:
        raise EqError("E_BAD_NUMBER", f"{what} must be a number or numeric string")
    if not d.is_finite():
        raise EqError("E_BAD_NUMBER", f"{what} must be finite")
    return d


class Value:
    __slots__ = ("v", "sigma", "dims")

    def __init__(self, v: Decimal, sigma, dims):
        self.v = v
        self.sigma = sigma
        self.dims = tuple(dims)


def _sin_cos(x: Decimal):
    pi = Decimal(CONSTANTS["π"])
    n = (x / (2 * pi)).to_integral_value(rounding=ROUND_HALF_EVEN)
    r = x - n * 2 * pi
    sin_term = r
    sin_sum = r
    cos_term = Decimal(1)
    cos_sum = Decimal(1)
    r2 = r * r
    for i in range(1, 80):
        sin_term = -sin_term * r2 / Decimal((2 * i) * (2 * i + 1))
        cos_term = -cos_term * r2 / Decimal((2 * i - 1) * (2 * i))
        sin_sum += sin_term
        cos_sum += cos_term
        if abs(sin_term) < Decimal("1e-40") and abs(cos_term) < Decimal("1e-40"):
            break
    return sin_sum, cos_sum


def _combined_rel(pairs):
    total = Decimal(0)
    any_known = False
    for v, s in pairs:
        if s is None:
            continue
        any_known = True
        if v == 0:
            return None
        total += (s / v) ** 2
    if not any_known:
        return None
    return total.sqrt()


def evaluate(node, env):
    if not isinstance(node, dict):
        raise EvalError("E_PARSE", "malformed expression node")
    k = node.get("k")
    if k == "num":
        return Value(to_decimal(node.get("v"), "number literal"), None, ZERO)
    if k == "sym":
        key = node.get("key")
        if key in env:
            return env[key]
        if key in CONSTANTS:
            return Value(Decimal(CONSTANTS[key]), None, ZERO)
        raise EvalError("E_MISSING_SYMBOL", f"no value for symbol {key!r}; unknown values are never filled with 0")
    if k == "neg":
        a = evaluate(node["a"], env)
        return Value(-a.v, a.sigma, a.dims)
    if k == "unsupported":
        raise EvalError("E_UNSUPPORTED_NODE", "formula is marked structure-only and cannot be evaluated")
    if k == "rel":
        raise EvalError("E_RELATION_NODE", "relations are handled by the check runner, not by evaluate()")
    if k in ("add", "sub"):
        a = evaluate(node["a"], env)
        b = evaluate(node["b"], env)
        if not same_dims(a.dims, b.dims):
            raise EvalError("E_UNIT_ADD_MISMATCH", f"cannot combine dimensions {describe_dims(a.dims)} and {describe_dims(b.dims)} by addition or subtraction")
        v = a.v + b.v if k == "add" else a.v - b.v
        sigma = None
        if a.sigma is not None and b.sigma is not None:
            sigma = (a.sigma ** 2 + b.sigma ** 2).sqrt()
        return Value(v, sigma, a.dims)
    if k in ("mul", "div"):
        a = evaluate(node["a"], env)
        b = evaluate(node["b"], env)
        if k == "mul":
            v = a.v * b.v
            dims = d_mul(a.dims, b.dims)
        else:
            if b.v == 0:
                raise EvalError("E_DIV_ZERO", "division by zero during evaluation")
            v = a.v / b.v
            dims = d_div(a.dims, b.dims)
        sigma = None
        if a.sigma is not None or b.sigma is not None:
            rel = _combined_rel([(a.v, a.sigma), (b.v, b.sigma)])
            sigma = abs(v) * rel if rel is not None else None
        return Value(v, sigma, dims)
    if k == "pow":
        a = evaluate(node["a"], env)
        b = evaluate(node["b"], env)
        if not same_dims(b.dims, ZERO):
            raise EvalError("E_EXPONENT_DIMENSION", "exponent must be dimensionless")
        exp = b.v
        if exp == exp.to_integral_value():
            n = int(exp)
            if a.v == 0 and n < 0:
                raise EvalError("E_DIV_ZERO", "zero raised to a negative power")
            v = a.v ** n
            sigma = None
            if a.sigma is not None:
                if n == 0:
                    sigma = Decimal(0)
                else:
                    base = a.v ** (n - 1) if n >= 1 else Decimal(1) / (a.v ** (1 - n))
                    sigma = abs(Decimal(n)) * abs(base) * a.sigma
            return Value(v, sigma, d_pow(a.dims, n))
        if not same_dims(a.dims, ZERO):
            raise EvalError("E_UNIT_FRACTIONAL_POWER", f"non-integer power of dimension {describe_dims(a.dims)} is not supported")
        if a.v < 0:
            raise EvalError("E_DOMAIN", "negative base with non-integer exponent")
        if a.v == 0 and exp <= 0:
            raise EvalError("E_DIV_ZERO", "zero raised to a non-positive power")
        return Value((exp * a.v.ln()).exp(), None, ZERO)
    if k == "call":
        fn = node.get("fn")
        a = evaluate(node["a"], env)
        if fn == "sqrt":
            if a.v < 0:
                raise EvalError("E_DOMAIN", "square root of a negative value")
            if any(x % 2 for x in a.dims):
                raise EvalError("E_UNIT_FRACTIONAL_POWER", f"square root of dimension {describe_dims(a.dims)} has fractional exponents")
            root = a.v.sqrt()
            sigma = None
            if a.sigma is not None and root != 0:
                sigma = a.sigma / (2 * root)
            return Value(root, sigma, tuple(x // 2 for x in a.dims))
        if fn == "abs":
            return Value(abs(a.v), a.sigma, a.dims)
        if fn in ("sin", "cos", "tan", "exp", "ln", "log", "lg"):
            if not same_dims(a.dims, ZERO):
                raise EvalError("E_ARG_DIMENSION", f"{fn}() requires a dimensionless argument, got {describe_dims(a.dims)}")
            if fn in ("sin", "cos", "tan"):
                s, c = _sin_cos(a.v)
                if fn == "sin":
                    return Value(s, None, ZERO)
                if fn == "cos":
                    return Value(c, None, ZERO)
                if c == 0:
                    raise EvalError("E_DOMAIN", "tangent undefined at this argument")
                return Value(s / c, None, ZERO)
            if fn == "exp":
                return Value(a.v.exp(), None, ZERO)
            if a.v <= 0 and fn in ("ln", "log", "lg"):
                raise EvalError("E_DOMAIN", f"{fn}() requires a positive argument")
            if fn == "ln":
                return Value(a.v.ln(), None, ZERO)
            return Value(a.v.ln() / Decimal(10).ln(), None, ZERO)
        raise EvalError("E_UNSUPPORTED_FUNCTION", f"function {fn!r} is not supported numerically")
    raise EvalError("E_PARSE", f"unknown expression node kind {k!r}")


def tokenize_text(text: str):
    toks = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        for pair, canon_op in (("<=", "<="), (">=", ">="), ("!=", "!="), ("~=", "≈")):
            if text.startswith(pair, i):
                toks.append(("rel", canon_op))
                i += 2
                break
        else:
            if ch.isdigit() or (ch == "." and i + 1 < n and text[i + 1].isdigit()):
                j = i
                while j < n and text[j].isdigit():
                    j += 1
                if j < n and text[j] == ".":
                    j += 1
                    while j < n and text[j].isdigit():
                        j += 1
                if j < n and text[j] in "eE":
                    k = j + 1
                    if k < n and text[k] in "+-":
                        k += 1
                    if k < n and text[k].isdigit():
                        while k < n and text[k].isdigit():
                            k += 1
                        j = k
                toks.append(("num", text[i:j]))
                i = j
                continue
            if ch.isalpha():
                j = i
                while j < n and (text[j].isalnum() or text[j] == "_"):
                    j += 1
                word = text[i:j]
                i = j
                if word in TEXT_FUNCS:
                    toks.append(("func", TEXT_FUNCS[word]))
                else:
                    toks.append(("name", word))
                continue
            if ch == "(":
                toks.append(("lp", ch))
                i += 1
                continue
            if ch == ")":
                toks.append(("rp", ch))
                i += 1
                continue
            if ch in "+-*/^":
                toks.append(("op", ch))
                i += 1
                continue
            if ch in "×·⋅∗":
                toks.append(("op", "*"))
                i += 1
                continue
            if ch in "−–":
                toks.append(("op", "-"))
                i += 1
                continue
            if ch == "÷":
                toks.append(("op", "/"))
                i += 1
                continue
            if ch in REL_CHARS:
                toks.append(("rel", REL_CHARS[ch]))
                i += 1
                continue
            raise EqError("E_PARSE", f"unexpected character {ch!r} in expression")
            continue
        continue
    return toks


class TextParser:
    def __init__(self, tokens, text: str):
        self.t = tokens
        self.i = 0
        self.text = text

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        tok = self.peek()
        if tok is not None:
            self.i += 1
        return tok

    def parse_all(self):
        if not self.t:
            raise EqError("E_PARSE", "empty expression")
        depth = 0
        rels = []
        for idx, tok in enumerate(self.t):
            if tok[0] == "lp":
                depth += 1
            elif tok[0] == "rp":
                depth = max(0, depth - 1)
            elif tok[0] == "rel" and depth == 0:
                rels.append(idx)
        if len(rels) > 1:
            raise EqError("E_PARSE", f"multiple relations in {self.text!r}")
        if len(rels) == 1:
            idx = rels[0]
            lhs = TextParser(self.t[:idx], self.text).parse_expr_all()
            rhs = TextParser(self.t[idx + 1:], self.text).parse_expr_all()
            return {"k": "rel", "op": self.t[idx][1], "a": lhs, "b": rhs}
        return self.parse_expr_all()

    def parse_expr_all(self):
        if not self.t:
            raise EqError("E_PARSE", f"empty sub-expression in {self.text!r}")
        node = self.expr()
        if self.i != len(self.t):
            raise EqError("E_PARSE", f"unexpected token {self.t[self.i][1]!r} in {self.text!r}")
        return node

    def starts_value(self, tok):
        return tok is not None and tok[0] in ("num", "name", "func", "lp")

    def expr(self):
        node = self.term()
        while True:
            tok = self.peek()
            if tok is not None and tok[0] == "op" and tok[1] in "+-":
                self.take()
                rhs = self.term()
                node = {"k": "add" if tok[1] == "+" else "sub", "a": node, "b": rhs}
            else:
                return node

    def term(self):
        node = self.unary()
        while True:
            tok = self.peek()
            if tok is None:
                return node
            if tok[0] == "op" and tok[1] in "*/":
                self.take()
                rhs = self.unary()
                node = {"k": "mul" if tok[1] == "*" else "div", "a": node, "b": rhs}
            elif self.starts_value(tok):
                rhs = self.unary()
                node = {"k": "mul", "a": node, "b": rhs}
            else:
                return node

    def unary(self):
        tok = self.peek()
        if tok is not None and tok[0] == "op" and tok[1] in "+-":
            self.take()
            inner = self.unary()
            return {"k": "neg", "a": inner} if tok[1] == "-" else inner
        return self.power()

    def power(self):
        base = self.atom()
        tok = self.peek()
        if tok is not None and tok[0] == "op" and tok[1] == "^":
            self.take()
            exp = self.unary()
            return {"k": "pow", "a": base, "b": exp}
        return base

    def atom(self):
        tok = self.take()
        if tok is None:
            raise EqError("E_PARSE", f"expression ended early in {self.text!r}")
        if tok[0] == "num":
            return {"k": "num", "v": tok[1]}
        if tok[0] == "name":
            return {"k": "sym", "key": tok[1]}
        if tok[0] == "func":
            nxt = self.peek()
            if nxt is not None and nxt[0] == "lp":
                self.take()
                arg = self.expr()
                end = self.take()
                if end is None or end[0] != "rp":
                    raise EqError("E_PARSE", f"unclosed parenthesis in {self.text!r}")
                return {"k": "call", "fn": tok[1], "a": arg}
            arg = self.unary()
            return {"k": "call", "fn": tok[1], "a": arg}
        if tok[0] == "lp":
            arg = self.expr()
            end = self.take()
            if end is None or end[0] != "rp":
                raise EqError("E_PARSE", f"unclosed parenthesis in {self.text!r}")
            return arg
        raise EqError("E_PARSE", f"unexpected token {tok[1]!r} in {self.text!r}")


def parse_expression_text(text: str):
    return TextParser(tokenize_text(text), text).parse_all()


def evaluate_naive(text: str, numeric_env):
    """Evaluate a flattened text expression ignoring units. Used only for baseline comparison."""
    node = parse_expression_text(text)
    if node.get("k") == "rel":
        lhs = node["a"].get("key") if node["a"].get("k") == "sym" else None
        expr = node["b"]
    else:
        lhs, expr = None, node
    env = {k: Value(to_decimal(v, f"naive assignment {k}"), None, ZERO) for k, v in numeric_env.items()}
    with localcontext() as ctx:
        ctx.prec = PREC
        val = evaluate(expr, env)
    return lhs, val.v


def _dec_str(d: Decimal) -> str:
    if d == 0:
        return "0"
    n = d.normalize()
    if Decimal("1e-6") <= abs(n) < Decimal("1e21"):
        return format(n, "f")
    return format(n, "E")


def _keys_in(node):
    found = set()

    def walk(n):
        if isinstance(n, dict):
            if n.get("k") == "sym" and isinstance(n.get("key"), str):
                found.add(n["key"])
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)

    walk(node)
    return found


def _tolerance(check):
    tol = check.get("tolerance") or {}
    if not isinstance(tol, dict):
        raise EqError("E_BAD_CHECK", "tolerance must be an object with rel and/or abs")
    rel = to_decimal(tol.get("rel", "1e-6"), "tolerance.rel")
    ab = to_decimal(tol.get("abs", "0"), "tolerance.abs")
    if rel < 0 or ab < 0:
        raise EqError("E_BAD_CHECK", "tolerance values must be non-negative")
    return rel, ab


def _symbol_unit_crosscheck(out, symbol, dims, symbols_by_key):
    entry = symbols_by_key.get(symbol) or {}
    unit_text = entry.get("unit")
    if not isinstance(unit_text, str) or not unit_text.strip():
        return
    try:
        table_unit = parse_unit(unit_text)
    except EqError:
        return
    consistent = same_dims(table_unit.dims, dims)
    out["symbol_unit_check"] = {"symbol": symbol, "table_unit": unit_text,
                                "table_dims": describe_dims(table_unit.dims),
                                "computed_dims": describe_dims(dims), "consistent": consistent}
    if not consistent:
        out["diagnostics"].append(diag("W_UNIT_INCONSISTENT_WITH_TABLE",
                                       f"symbol table unit {unit_text!r} for {symbol!r} differs from computed dimension {describe_dims(dims)}"))


def _classify_value_fail(out, computed_v, expected_v, rel_tol):
    reason = "value_mismatch"
    if expected_v != 0 and computed_v != 0:
        ratio = computed_v / expected_v
        out["ratio_computed_to_expected"] = _dec_str(ratio)
        if ratio < 0 and abs(abs(ratio) - 1) <= max(rel_tol * 10, Decimal("1e-3")):
            reason = "sign_mismatch"
        else:
            a = abs(ratio)
            for cand in range(-12, 13):
                base = Decimal(10) ** cand
                if base * Decimal("0.98") <= a <= base * Decimal("1.02"):
                    if cand != 0:
                        reason = "order_of_magnitude"
                        out["magnitude_factor"] = f"1e{cand:+d}"
                    break
    return reason


def _finish_relation(check, out, relation, pair, env, symbols_by_key):
    left_node, right_node = pair
    lv = evaluate(left_node, env)
    rv = evaluate(right_node, env)
    out["relation"] = relation
    computed = {"lhs_value": _dec_str(lv.v), "rhs_value": _dec_str(rv.v),
                "lhs_si_dims": describe_dims(lv.dims), "rhs_si_dims": describe_dims(rv.dims),
                "lhs_si_dims_vector": list(lv.dims), "rhs_si_dims_vector": list(rv.dims)}
    if lv.sigma is not None:
        computed["lhs_sigma"] = _dec_str(lv.sigma)
    if rv.sigma is not None:
        computed["rhs_sigma"] = _dec_str(rv.sigma)
    out["computed"] = computed
    if check.get("expected") is not None:
        out["diagnostics"].append(diag("W_EXPECTED_IGNORED", "relation checks compare both sides of the formula; 'expected' is ignored"))
    if not same_dims(lv.dims, rv.dims):
        out["status"] = "fail"
        out["reason"] = "unit_mismatch"
        out["diagnostics"].append(diag("E_UNIT_MISMATCH",
            f"left side dimension {describe_dims(lv.dims)} != right side dimension {describe_dims(rv.dims)}"))
        return out
    rel_tol, abs_tol = _tolerance(check)
    threshold = max(abs_tol, rel_tol * max(abs(lv.v), abs(rv.v)))
    diff = lv.v - rv.v
    out["difference_si"] = _dec_str(diff)
    if rv.v != 0:
        out["relative_error"] = _dec_str(abs(diff) / abs(rv.v))
    out["tolerance"] = {"rel": _dec_str(rel_tol), "abs": _dec_str(abs_tol)}
    close = abs(diff) <= threshold
    fail_reason = "relation_violated"
    if relation in ("=", "≈"):
        holds = close
        if not holds:
            fail_reason = _classify_value_fail(out, lv.v, rv.v, rel_tol)
    elif relation == "!=":
        holds = not close
        if not holds:
            fail_reason = "values_equal_within_tolerance"
    elif relation == "<":
        holds = lv.v < rv.v and not close
        if not holds and close:
            fail_reason = "boundary_equal"
    elif relation == "<=":
        holds = lv.v < rv.v or close
    elif relation == ">":
        holds = lv.v > rv.v and not close
        if not holds and close:
            fail_reason = "boundary_equal"
    else:
        holds = lv.v > rv.v or close
    if holds:
        out["status"] = "pass"
        out["reason"] = "both_sides_equal" if relation == "=" else "relation_holds"
    else:
        out["status"] = "fail"
        out["reason"] = fail_reason
        out["diagnostics"].append(diag("E_RELATION", f"relation {relation!r} does not hold ({fail_reason})"))
    return out


def run_check(check, by_source, symbols_by_key):
    cid = str(check.get("id") or "check")
    out = {"id": cid, "source_id": check.get("source_id"), "note": check.get("note", ""),
           "status": "error", "reason": None, "diagnostics": [], "missing_symbols": []}
    try:
        return _run_check(check, by_source, symbols_by_key, out)
    except EqError as exc:
        out["status"] = "error"
        out["reason"] = exc.code
        out["diagnostics"].append(diag(exc.code, exc.message))
        return out


def _run_check(check, by_source, symbols_by_key, out):
    if not isinstance(check, dict):
        raise EqError("E_BAD_CHECK", "each check must be an object")
    sid = check.get("source_id")
    if not isinstance(sid, str) or not sid:
        raise EqError("E_BAD_CHECK", "check requires a non-empty source_id")
    if sid not in by_source:
        known = ", ".join(sorted(by_source)) or "none"
        raise EqError("E_UNKNOWN_SOURCE", f"no parsed formula with source_id {sid!r}; available: {known}")
    eq = by_source[sid]
    out["equation_latex"] = eq["latex"]
    out["equation_label"] = eq.get("label")
    if not eq.get("eval_ready"):
        out["status"] = "not_applicable"
        out["reason"] = "formula_not_evaluable"
        out["diagnostics"] = list(eq.get("diagnostics", []))
        return out
    ast = eq["ast"]
    target_symbol = None
    identity_pair = None
    relation = None
    if ast.get("k") == "rel":
        relation = ast.get("op")
        if relation == "∝" or relation not in NUMERIC_RELATIONS:
            out["status"] = "not_applicable"
            out["reason"] = "relation_not_comparable"
            out["relation"] = relation
            return out
        if relation == "=" and ast["a"].get("k") == "sym" and check.get("mode") != "identity":
            target_symbol = ast["a"]["key"]
            expr = ast["b"]
        elif relation != "=" or check.get("mode") == "identity":
            identity_pair = (ast["a"], ast["b"])
            expr = None
        else:
            out["diagnostics"].append(diag("W_LHS_NOT_SYMBOL", "left-hand side is not a plain symbol; only the right-hand side is evaluated"))
            expr = ast["b"]
    else:
        expr = ast
    assignments = check.get("assignments") or {}
    if not isinstance(assignments, dict):
        raise EqError("E_BAD_CHECK", "assignments must map symbol to {value, unit}")
    required = set(_keys_in(expr)) if expr is not None else set()
    if identity_pair is not None:
        required |= set(_keys_in(identity_pair[0]))
        required |= set(_keys_in(identity_pair[1]))
    env = {}
    unit_sources = {}
    missing = []
    for key in sorted(required):
        if key in CONSTANTS and key not in assignments:
            env[key] = Value(Decimal(CONSTANTS[key]), None, ZERO)
            unit_sources[key] = "builtin_constant"
            continue
        if key not in assignments:
            missing.append(key)
            continue
        spec = assignments[key]
        if not isinstance(spec, dict):
            raise EqError("E_BAD_CHECK", f"assignment for {key!r} must be an object with value and unit")
        if spec.get("value") is None:
            missing.append(key)
            continue
        val = to_decimal(spec["value"], f"assignment {key}")
        table_entry = symbols_by_key.get(key) or {}
        unit_text = spec.get("unit")
        if unit_text is None or (isinstance(unit_text, str) and not unit_text.strip()):
            if isinstance(table_entry.get("unit"), str) and table_entry["unit"].strip():
                unit_text = table_entry["unit"]
                unit_sources[key] = "symbol_table"
            else:
                raise EvalError("E_MISSING_UNIT", f"symbol {key!r} needs an explicit unit ('1' if dimensionless)")
        else:
            unit_sources[key] = "assignment"
        try:
            unit = parse_unit(unit_text)
        except UnitError as exc:
            raise EvalError(exc.code, f"symbol {key!r}: {exc.message}") from exc
        sigma = None
        if spec.get("uncertainty") is not None:
            sigma_raw = to_decimal(spec["uncertainty"], f"uncertainty {key}")
            if sigma_raw < 0:
                raise EqError("E_NEGATIVE_UNCERTAINTY", f"uncertainty for {key!r} must be non-negative")
            sigma = _mul_fac(sigma_raw, unit.factor)
        env[key] = Value(_mul_fac(val, unit.factor), sigma, unit.dims)
    out["unit_sources"] = unit_sources
    extra = sorted(k for k in assignments if k not in required)
    if extra:
        out["diagnostics"].append(diag("W_UNUSED_ASSIGNMENT", "assigned symbols not used by this formula: " + ", ".join(extra), symbols=extra))
    if missing:
        out["status"] = "insufficient_evidence"
        out["reason"] = "missing_symbol_values"
        out["missing_symbols"] = sorted(missing)
        return out
    if target_symbol:
        out["target_symbol"] = target_symbol
    with localcontext() as ctx:
        ctx.prec = PREC
        if identity_pair is not None:
            return _finish_relation(check, out, relation, identity_pair, env, symbols_by_key)
        val = evaluate(expr, env)
        computed = {"value": _dec_str(val.v), "si_dims": describe_dims(val.dims), "si_dims_vector": list(val.dims)}
        if val.sigma is not None:
            computed["sigma"] = _dec_str(val.sigma)
        out["computed"] = computed
        expected = check.get("expected")
        if expected is None:
            out["status"] = "computed"
            out["reason"] = "no_expected_value"
            return out
        if not isinstance(expected, dict):
            raise EqError("E_BAD_CHECK", "expected must be an object with value and unit")
        exp_val = to_decimal(expected.get("value"), "expected.value")
        rel_tol, abs_tol = _tolerance(check)
        exp_unit_text = expected.get("unit")
        if exp_unit_text is None or (isinstance(exp_unit_text, str) and not exp_unit_text.strip()):
            if same_dims(val.dims, ZERO):
                exp_unit_text = "1"
            else:
                raise EvalError("E_MISSING_UNIT", f"expected value needs an explicit unit; computed dimension is {describe_dims(val.dims)}")
        exp_unit = parse_unit(exp_unit_text)
        exp_si = _mul_fac(exp_val, exp_unit.factor)
        out["expected"] = {"value": _dec_str(exp_val), "unit": exp_unit_text, "si_value": _dec_str(exp_si),
                           "si_dims": describe_dims(exp_unit.dims)}
        if not same_dims(val.dims, exp_unit.dims):
            out["status"] = "fail"
            out["reason"] = "unit_mismatch"
            out["diagnostics"].append(diag("E_UNIT_MISMATCH",
                                           f"computed dimension {describe_dims(val.dims)} != expected dimension {describe_dims(exp_unit.dims)} ({exp_unit_text})"))
            if target_symbol:
                _symbol_unit_crosscheck(out, target_symbol, val.dims, symbols_by_key)
            return out
        computed["value_in_expected_unit"] = _dec_str(_div_fac(val.v, exp_unit.factor))
        abs_tol_si = _mul_fac(abs_tol, exp_unit.factor)
        threshold = max(abs_tol_si, rel_tol * abs(exp_si))
        diff = val.v - exp_si
        out["difference_si"] = _dec_str(diff)
        out["relative_error"] = _dec_str(abs(diff) / abs(exp_si)) if exp_si != 0 else None
        out["tolerance"] = {"rel": _dec_str(rel_tol), "abs": _dec_str(abs_tol)}
        if abs(diff) <= threshold:
            out["status"] = "pass"
            out["reason"] = "within_tolerance"
            if target_symbol:
                _symbol_unit_crosscheck(out, target_symbol, val.dims, symbols_by_key)
            return out
        out["status"] = "fail"
        reason = _classify_value_fail(out, val.v, exp_si, rel_tol)
        out["reason"] = reason
        out["diagnostics"].append(diag("E_VALUE", f"computed value differs from expected beyond tolerance ({reason})"))
        if target_symbol:
            _symbol_unit_crosscheck(out, target_symbol, val.dims, symbols_by_key)
        return out


def run_checks(formulas, checks_doc, symbols_doc=None):
    if not isinstance(formulas, dict) or not isinstance(formulas.get("equations"), list):
        raise EqError("E_BAD_FORMULAS", "formulas document must come from extract (missing equations list)")
    checks = checks_doc.get("checks") if isinstance(checks_doc, dict) else checks_doc
    if not isinstance(checks, list):
        raise EqError("E_BAD_CHECKS", "checks document must contain a 'checks' list")
    by_source = {eq["source_id"]: eq for eq in formulas["equations"]}
    symbols_by_key = {}
    if isinstance(symbols_doc, dict):
        table = symbols_doc.get("symbols")
        if isinstance(table, list):
            for entry in table:
                if isinstance(entry, dict) and isinstance(entry.get("symbol"), str):
                    symbols_by_key.setdefault(entry["symbol"].strip(), entry)
        elif isinstance(table, dict):
            for key, entry in table.items():
                if isinstance(entry, dict):
                    symbols_by_key[key] = dict(entry, symbol=key)
    results = []
    seen = set()
    for idx, raw in enumerate(checks):
        check = dict(raw) if isinstance(raw, dict) else raw
        if isinstance(check, dict) and not check.get("id"):
            check["id"] = f"check-{idx + 1:02d}"
        rec = run_check(check, by_source, symbols_by_key)
        if rec["id"] in seen:
            rec["diagnostics"].append(diag("W_DUPLICATE_ID", f"duplicate check id {rec['id']!r}"))
        seen.add(rec["id"])
        results.append(rec)
    for rec in results:
        status = rec.get("status")
        reason = rec.get("reason")
        rec["check_id"] = rec.get("id")
        rec["passed"] = True if status == "pass" else (False if status in ("fail", "error") else None)
        bits = [str(status or "unknown")]
        if reason:
            bits.append(str(reason))
        if rec.get("difference_si") is not None and status in ("pass", "fail"):
            bits.append("diff_si=" + str(rec["difference_si"]))
        if rec.get("relative_error") is not None and status in ("pass", "fail"):
            bits.append("rel_err=" + str(rec["relative_error"]))
        rec["detail"] = ": ".join(bits)
        ev = {"source_id": rec.get("source_id")}
        if rec.get("equation_label") is not None:
            ev["equation_label"] = rec["equation_label"]
        if rec.get("equation_latex") is not None:
            ev["equation_latex"] = rec["equation_latex"]
        rec["evidence"] = ev
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    counts = {k: counts[k] for k in sorted(counts)}
    bad = counts.get("error", 0) + counts.get("insufficient_evidence", 0) + counts.get("not_applicable", 0)
    fails = counts.get("fail", 0)
    if not results:
        status = "empty"
    elif bad:
        status = "partial"
    elif fails:
        status = "failures_found"
    else:
        status = "all_passed"
    return {"tool": TOOL, "count": len(results), "counts": counts, "status": status, "checks": results}
