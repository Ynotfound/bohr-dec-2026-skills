"""Safe deterministic expression evaluator (Decimal-first, stdlib only)."""
from __future__ import annotations

import ast
import math
from decimal import Decimal, DivisionByZero, InvalidOperation, ROUND_FLOOR, ROUND_CEILING, ROUND_HALF_EVEN

MAX_ABS = Decimal("1e100")
FUNCS = {"abs", "min", "max", "sqrt", "exp", "log", "log10", "sin", "cos", "tan", "floor", "ceil", "round"}


class EvalError(ValueError):
    pass


def _as_number(v, op="arithmetic"):
    if isinstance(v, bool):
        raise EvalError(f"boolean is not a number in {op}")
    if isinstance(v, (int, float, Decimal)):
        return v
    raise EvalError(f"{type(v).__name__} is not a number in {op}")


def _check_magnitude(v):
    if isinstance(v, Decimal):
        if abs(v) > MAX_ABS:
            raise EvalError("numeric overflow")
        return v
    if isinstance(v, float):
        if v != v or abs(v) == float("inf"):
            raise EvalError("non-finite result")
        if abs(v) > 1e100:
            raise EvalError("numeric overflow")
        return v
    return v


def _truth(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, (Decimal, int, float)):
        return v != 0
    if isinstance(v, str):
        return bool(v)
    raise EvalError("value is not boolean-like")


def _call(name, args):
    if name in ("min", "max"):
        if len(args) == 1 and isinstance(args[0], (list, tuple)):
            args = list(args[0])
        if not args:
            raise EvalError(f"{name}() needs at least one argument")
        for a in args:
            _as_number(a, name)
        return min(args) if name == "min" else max(args)
    if len(args) != 1 and not (name == "round" and len(args) == 2):
        raise EvalError(f"{name}() expects 1 argument")
    x = args[0]
    if name == "abs":
        return abs(_as_number(x, name))
    if name == "round":
        x = _as_number(x, name)
        nd = 0 if len(args) == 1 else int(_as_number(args[1], name))
        if isinstance(x, Decimal):
            return x.quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_EVEN)
        return Decimal(str(round(float(x), nd)))
    if name == "floor":
        x = _as_number(x, name)
        return x.to_integral_value(rounding=ROUND_FLOOR) if isinstance(x, Decimal) else Decimal(math.floor(x))
    if name == "ceil":
        x = _as_number(x, name)
        return x.to_integral_value(rounding=ROUND_CEILING) if isinstance(x, Decimal) else Decimal(math.ceil(x))
    f = float(_as_number(x, name))
    if name == "sqrt":
        if f < 0:
            raise EvalError("sqrt of negative value")
        return math.sqrt(f)
    if name == "exp":
        try:
            return math.exp(f)
        except OverflowError:
            raise EvalError("numeric overflow") from None
    if name in ("log", "log10"):
        if f <= 0:
            raise EvalError(f"{name} of non-positive value")
        return math.log(f) if name == "log" else math.log10(f)
    if name == "sin":
        return math.sin(f)
    if name == "cos":
        return math.cos(f)
    if name == "tan":
        return math.tan(f)
    raise EvalError(f"unknown function {name}")


class SafeExpr:
    def __init__(self, source, placeholders=None):
        if not isinstance(source, str) or not source.strip():
            raise EvalError("expression must be a non-empty string")
        text = source
        for name, sym in sorted((placeholders or {}).items(), key=lambda kv: -len(kv[0])):
            for pat in (f"[{name}]", "{" + name + "}"):
                if pat in text:
                    text = text.replace(pat, sym)
        self.source = source
        self.text = text
        try:
            tree = ast.parse(text, mode="eval")
        except SyntaxError as exc:
            raise EvalError(f"invalid syntax in {source!r}: {exc.msg}") from None
        self.tree = tree
        self.names = set()
        self._inspect(tree.body)

    def _inspect(self, node):
        if isinstance(node, ast.Name):
            self.names.add(node.id)
            return
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float, str, bool)) or node.value is None:
                return
            raise EvalError(f"unsupported literal {node.value!r}")
        if isinstance(node, ast.BinOp):
            if not isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow)):
                raise EvalError(f"unsupported operator {type(node.op).__name__}")
            self._inspect(node.left)
            self._inspect(node.right)
            return
        if isinstance(node, ast.UnaryOp):
            if not isinstance(node.op, (ast.UAdd, ast.USub, ast.Not)):
                raise EvalError(f"unsupported unary operator {type(node.op).__name__}")
            self._inspect(node.operand)
            return
        if isinstance(node, ast.BoolOp):
            for v in node.values:
                self._inspect(v)
            return
        if isinstance(node, ast.Compare):
            if len(node.ops) != len(node.comparators):
                raise EvalError("bad comparison")
            self._inspect(node.left)
            for op, comp in zip(node.ops, node.comparators):
                if not isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                    raise EvalError(f"unsupported comparison {type(op).__name__}")
                self._inspect(comp)
            return
        if isinstance(node, ast.IfExp):
            self._inspect(node.test)
            self._inspect(node.body)
            self._inspect(node.orelse)
            return
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCS:
                raise EvalError("only whitelisted function calls are allowed")
            if node.keywords:
                raise EvalError("keyword arguments are not allowed")
            for a in node.args:
                if isinstance(a, ast.Starred):
                    raise EvalError("starred arguments are not allowed")
                self._inspect(a)
            return
        if isinstance(node, (ast.List, ast.Tuple)):
            for e in node.elts:
                self._inspect(e)
            return
        raise EvalError(f"unsupported expression element: {type(node).__name__}")

    def evaluate(self, env):
        try:
            return self._eval(self.tree.body, env)
        except EvalError:
            raise
        except (ZeroDivisionError, DivisionByZero):
            raise EvalError("division by zero") from None
        except (InvalidOperation, OverflowError, ValueError) as exc:
            raise EvalError(f"arithmetic error: {exc}") from None

    def _name(self, ident, env):
        if ident == "True":
            return True
        if ident == "False":
            return False
        if ident == "None":
            return None
        if ident not in env:
            raise EvalError(f"unknown variable '{ident}'")
        return env[ident]

    def _eval(self, node, env):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or isinstance(node.value, str) or node.value is None:
                return node.value
            if isinstance(node.value, (int, float)):
                return Decimal(str(node.value))
            raise EvalError("unsupported literal")
        if isinstance(node, ast.Name):
            return self._name(node.id, env)
        if isinstance(node, ast.List):
            return [self._eval(e, env) for e in node.elts]
        if isinstance(node, ast.Tuple):
            return tuple(self._eval(e, env) for e in node.elts)
        if isinstance(node, ast.UnaryOp):
            v = self._eval(node.operand, env)
            if isinstance(node.op, ast.Not):
                return not _truth(v)
            v = _as_number(v, "unary operator")
            return -v if isinstance(node.op, ast.USub) else +v
        if isinstance(node, ast.BinOp):
            return self._binop(node, env)
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                res = True
                for v in node.values:
                    res = self._eval(v, env)
                    if not _truth(res):
                        return res
                return res
            res = False
            for v in node.values:
                res = self._eval(v, env)
                if _truth(res):
                    return res
            return res
        if isinstance(node, ast.Compare):
            left = self._eval(node.left, env)
            for op, comp in zip(node.ops, node.comparators):
                right = self._eval(comp, env)
                if not self._cmp(op, left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            return self._eval(node.body, env) if _truth(self._eval(node.test, env)) else self._eval(node.orelse, env)
        if isinstance(node, ast.Call):
            args = [self._eval(a, env) for a in node.args]
            return _call(node.func.id, args)
        raise EvalError("unsupported expression element")

    def _cmp(self, op, a, b):
        if isinstance(a, bool) or isinstance(b, bool):
            if not isinstance(op, (ast.Eq, ast.NotEq)):
                raise EvalError("only == and != compare booleans")
            return (a == b) if isinstance(op, ast.Eq) else (a != b)
        if isinstance(a, str) or isinstance(b, str):
            if isinstance(op, ast.Eq):
                return a == b
            if isinstance(op, ast.NotEq):
                return a != b
            if isinstance(op, (ast.In, ast.NotIn)) and isinstance(b, (str, list, tuple)):
                return (a in b) if isinstance(op, ast.In) else (a not in b)
            raise EvalError("strings support only ==, !=, in and not in")
        if isinstance(op, (ast.In, ast.NotIn)):
            if not isinstance(b, (list, tuple)):
                raise EvalError("'in' requires a list or tuple on the right-hand side")
            xa = float(_as_number(a, "membership test"))
            for x in b:
                xb = float(_as_number(x, "membership test"))
                if xa == xb:
                    return isinstance(op, ast.In)
            return isinstance(op, ast.NotIn)
        _as_number(a, "comparison")
        _as_number(b, "comparison")
        if isinstance(a, Decimal) != isinstance(b, Decimal):
            a = float(a)
            b = float(b)
        if isinstance(op, ast.Lt):
            return a < b
        if isinstance(op, ast.LtE):
            return a <= b
        if isinstance(op, ast.Gt):
            return a > b
        if isinstance(op, ast.GtE):
            return a >= b
        if isinstance(op, ast.Eq):
            return a == b
        if isinstance(op, ast.NotEq):
            return a != b
        raise EvalError("unsupported comparison")

    def _binop(self, node, env):
        a = self._eval(node.left, env)
        b = self._eval(node.right, env)
        op = node.op
        _as_number(a, "arithmetic")
        _as_number(b, "arithmetic")
        if isinstance(op, ast.Pow):
            if isinstance(a, Decimal) and isinstance(b, Decimal):
                if b == b.to_integral_value() and abs(b) <= 1000:
                    try:
                        return _check_magnitude(a ** int(b))
                    except (InvalidOperation, OverflowError):
                        raise EvalError("power error") from None
                a = float(a)
                b = float(b)
            else:
                a = float(a)
                b = float(b)
            if abs(b) > 1000:
                raise EvalError("exponent too large")
            if a < 0 and b != int(b):
                raise EvalError("fractional power of negative value")
            try:
                return _check_magnitude(math.pow(a, b))
            except (ValueError, OverflowError):
                raise EvalError("power error") from None
        if isinstance(a, Decimal) and isinstance(b, Decimal):
            if isinstance(op, ast.Add):
                return _check_magnitude(a + b)
            if isinstance(op, ast.Sub):
                return _check_magnitude(a - b)
            if isinstance(op, ast.Mult):
                return _check_magnitude(a * b)
            if isinstance(op, ast.Div):
                if b == 0:
                    raise EvalError("division by zero")
                return _check_magnitude(a / b)
            if isinstance(op, ast.Mod):
                if b == 0:
                    raise EvalError("modulo by zero")
                return _check_magnitude(a % b)
        fa = float(a)
        fb = float(b)
        if isinstance(op, ast.Add):
            return _check_magnitude(fa + fb)
        if isinstance(op, ast.Sub):
            return _check_magnitude(fa - fb)
        if isinstance(op, ast.Mult):
            return _check_magnitude(fa * fb)
        if isinstance(op, ast.Div):
            if fb == 0:
                raise EvalError("division by zero")
            return _check_magnitude(fa / fb)
        if isinstance(op, ast.Mod):
            if fb == 0:
                raise EvalError("modulo by zero")
            return _check_magnitude(fa % fb)
        raise EvalError("unsupported operator")
