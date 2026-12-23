"""Unit expression parser and dimensional arithmetic with exact Fractions. Stdlib only."""
from __future__ import annotations

from fractions import Fraction

from eq_core import EqError

DIM_NAMES = ("m", "kg", "s", "A", "K", "mol", "cd")
ZERO = (0, 0, 0, 0, 0, 0, 0)


def _d(m=0, kg=0, s=0, A=0, K=0, mol=0, cd=0):
    return (m, kg, s, A, K, mol, cd)


def d_mul(a, b):
    return tuple(x + y for x, y in zip(a, b))


def d_div(a, b):
    return tuple(x - y for x, y in zip(a, b))


def d_pow(a, n):
    return tuple(x * n for x in a)


def describe_dims(dims) -> str:
    parts = []
    for name, power in zip(DIM_NAMES, dims):
        if power:
            parts.append(f"{name}^{power}" if power != 1 else name)
    return " ".join(parts) if parts else "1"


def _build_table():
    table = {
        "1": (Fraction(1), ZERO),
        "dimensionless": (Fraction(1), ZERO),
        "%": (Fraction(1, 100), ZERO),
        "rad": (Fraction(1), ZERO),
        "sr": (Fraction(1), ZERO),
        "m": (Fraction(1), _d(m=1)),
        "kg": (Fraction(1), _d(kg=1)),
        "g": (Fraction(1, 1000), _d(kg=1)),
        "s": (Fraction(1), _d(s=1)),
        "A": (Fraction(1), _d(A=1)),
        "K": (Fraction(1), _d(K=1)),
        "mol": (Fraction(1), _d(mol=1)),
        "cd": (Fraction(1), _d(cd=1)),
    }
    newton = (Fraction(1), _d(m=1, kg=1, s=-2))
    joule = (Fraction(1), _d(m=2, kg=1, s=-2))
    watt = (Fraction(1), _d(m=2, kg=1, s=-3))
    pascal = (Fraction(1), _d(m=-1, kg=1, s=-2))
    hertz = (Fraction(1), _d(s=-1))
    coulomb = (Fraction(1), _d(s=1, A=1))
    volt = (Fraction(1), _d(m=2, kg=1, s=-3, A=-1))
    farad = (Fraction(1), _d(m=-2, kg=-1, s=4, A=2))
    ohm = (Fraction(1), _d(m=2, kg=1, s=-3, A=-2))
    siemens = (Fraction(1), _d(m=-2, kg=-1, s=3, A=2))
    tesla = (Fraction(1), _d(kg=1, s=-2, A=-1))
    weber = (Fraction(1), _d(m=2, kg=1, s=-2, A=-1))
    henry = (Fraction(1), _d(m=2, kg=1, s=-2, A=-2))
    table.update({
        "N": newton, "J": joule, "W": watt, "Pa": pascal, "Hz": hertz, "C": coulomb,
        "V": volt, "F": farad, "Ω": ohm, "ohm": ohm, "S": siemens, "T": tesla,
        "Wb": weber, "H": henry,
        "eV": (Fraction("1.602176634e-19"), joule[1]),
        "Å": (Fraction(1, 10 ** 10), _d(m=1)), "angstrom": (Fraction(1, 10 ** 10), _d(m=1)),
        "L": (Fraction(1, 1000), _d(m=3)),
        "atm": (Fraction(101325), pascal[1]), "bar": (Fraction(100000), pascal[1]),
        "Torr": (Fraction(101325, 760), pascal[1]),
        "cal": (Fraction("4.184"), joule[1]), "erg": (Fraction(1, 10 ** 7), joule[1]),
        "u": (Fraction("1.66053906660e-27"), _d(kg=1)), "Da": (Fraction("1.66053906660e-27"), _d(kg=1)),
        "min": (Fraction(60), _d(s=1)), "h": (Fraction(3600), _d(s=1)), "hr": (Fraction(3600), _d(s=1)),
        "day": (Fraction(86400), _d(s=1)),
        "M": (Fraction(1000), _d(m=-3, mol=1)),
        "ppm": (Fraction(1, 10 ** 6), ZERO), "ppb": (Fraction(1, 10 ** 9), ZERO),
        "amu": (Fraction("1.66053906660e-27"), _d(kg=1)),
        "mmHg": (Fraction("133.322387415"), pascal[1]),
        "psi": (Fraction("6894.757293168"), pascal[1]),
    })
    return table


_UNITS = _build_table()
PREFIXES = {"da": 1, "Y": 24, "Z": 21, "E": 18, "P": 15, "T": 12, "G": 9, "M": 6, "k": 3,
            "h": 2, "d": -1, "c": -2, "m": -3, "μ": -6, "µ": -6, "u": -6, "n": -9, "p": -12,
            "f": -15, "a": -18, "z": -21, "y": -24}
OFFSET_UNITS = {"°C", "degC", "℃", "°F", "degF", "℉"}
SUPERSCRIPT = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6",
               "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "⁺": "+"}
NAME_EXTRA = set("ΩÅμµ°%℃℉")


class UnitError(EqError):
    """Raised for any malformed or unsupported unit expression."""


class Unit:
    __slots__ = ("factor", "dims", "text")

    def __init__(self, factor: Fraction, dims, text: str):
        self.factor = factor
        self.dims = tuple(dims)
        self.text = text

    def describe(self) -> dict:
        return {"text": self.text, "dims": describe_dims(self.dims), "factor_to_si": str(self.factor)}


def _expand_superscripts(text: str) -> str:
    out = []
    i = 0
    while i < len(text):
        if text[i] in SUPERSCRIPT:
            j = i
            run = []
            while j < len(text) and text[j] in SUPERSCRIPT:
                run.append(SUPERSCRIPT[text[j]])
                j += 1
            out.append("^" + "".join(run))
            i = j
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _tokenize(text: str, original: str):
    toks = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if text.startswith("**", i):
            toks.append(("op", "^"))
            i += 2
            continue
        if ch in "*·⋅×":
            toks.append(("op", "*"))
            i += 1
            continue
        if ch == "/":
            toks.append(("op", "/"))
            i += 1
            continue
        if ch == "^":
            toks.append(("op", "^"))
            i += 1
            continue
        if ch in "+-":
            toks.append(("op", ch))
            i += 1
            continue
        if ch in "()":
            toks.append((ch, ch))
            i += 1
            continue
        if ch.isdigit():
            j = i
            while j < len(text) and text[j].isdigit():
                j += 1
            toks.append(("int", text[i:j]))
            i = j
            continue
        if ch.isalpha() or ch in NAME_EXTRA:
            j = i
            while j < len(text) and (text[j].isalpha() or text[j] in NAME_EXTRA):
                j += 1
            toks.append(("name", text[i:j]))
            i = j
            continue
        raise UnitError("E_UNIT_SYNTAX", f"unexpected character {ch!r} in unit {original!r}")
    return toks


def _resolve(name: str):
    if name in _UNITS:
        return _UNITS[name]
    if name in OFFSET_UNITS:
        raise UnitError("E_UNIT_OFFSET", f"offset unit {name!r} is not supported; convert to K explicitly")
    for prefix in sorted(PREFIXES, key=lambda p: (-len(p), p)):
        if name.startswith(prefix) and len(name) > len(prefix):
            rest = name[len(prefix):]
            if rest in _UNITS:
                factor, dims = _UNITS[rest]
                return factor * (Fraction(10) ** PREFIXES[prefix]), dims
    raise UnitError("E_UNIT_UNKNOWN", f"unknown unit {name!r}")


class _Parser:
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

    def parse(self):
        if not self.t:
            raise UnitError("E_UNIT_EMPTY", "empty unit expression")
        value = self.expr()
        if self.i != len(self.t):
            raise UnitError("E_UNIT_SYNTAX", f"unexpected token {self.t[self.i][1]!r} in unit {self.text!r}")
        return value

    def expr(self):
        factor, dims = self.factor()
        while True:
            tok = self.peek()
            if tok is None or tok[0] == ")":
                return factor, dims
            if tok == ("op", "/"):
                self.take()
                f2, d2 = self.factor()
                factor = factor / f2
                dims = d_div(dims, d2)
            elif tok == ("op", "*"):
                self.take()
                f2, d2 = self.factor()
                factor = factor * f2
                dims = d_mul(dims, d2)
            elif tok[0] in ("name", "("):
                f2, d2 = self.factor()
                factor = factor * f2
                dims = d_mul(dims, d2)
            elif tok[0] == "int":
                raise UnitError("E_UNIT_SYNTAX", f"number {tok[1]!r} directly after a unit factor in {self.text!r}; write exponents with '^' such as m^2")
            else:
                raise UnitError("E_UNIT_SYNTAX", f"unexpected token {tok[1]!r} in unit {self.text!r}")

    def factor(self):
        tok = self.take()
        if tok is None:
            raise UnitError("E_UNIT_SYNTAX", f"unit ends unexpectedly: {self.text!r}")
        if tok == ("(", "("):
            factor, dims = self.expr()
            end = self.take()
            if end != (")", ")"):
                raise UnitError("E_UNIT_SYNTAX", f"unbalanced parentheses in unit {self.text!r}")
        elif tok[0] == "name":
            factor, dims = _resolve(tok[1])
        elif tok[0] == "int":
            if tok[1] == "1":
                factor, dims = Fraction(1), ZERO
            else:
                raise UnitError("E_UNIT_SYNTAX", f"unexpected number {tok[1]!r} in unit {self.text!r}")
        else:
            raise UnitError("E_UNIT_SYNTAX", f"unexpected token {tok[1]!r} in unit {self.text!r}")
        nxt = self.peek()
        if nxt == ("op", "^"):
            self.take()
            exp = self.exponent()
            factor = factor ** exp
            dims = d_pow(dims, exp)
        return factor, dims

    def exponent(self):
        sign = 1
        tok = self.peek()
        if tok is not None and tok[0] == "op" and tok[1] in ("+", "-"):
            self.take()
            if tok[1] == "-":
                sign = -1
        tok = self.take()
        if tok is None or tok[0] != "int":
            raise UnitError("E_UNIT_EXPONENT", f"unit exponent must be an integer in {self.text!r}")
        return sign * int(tok[1])


_CACHE = {}


def parse_unit(text) -> Unit:
    if not isinstance(text, str):
        raise UnitError("E_UNIT_TYPE", "unit must be a string such as 'kg m^-2'")
    key = text
    if key in _CACHE:
        return _CACHE[key]
    original = text
    text = _expand_superscripts(text.strip())
    if not text:
        raise UnitError("E_UNIT_EMPTY", "empty unit expression; write '1' for dimensionless quantities")
    unit = Unit(*_Parser(_tokenize(text, original), original).parse(), original)
    _CACHE[key] = unit
    return unit


def unit_mul(a: Unit, b: Unit) -> Unit:
    return Unit(a.factor * b.factor, d_mul(a.dims, b.dims), f"({a.text})*({b.text})")


def unit_div(a: Unit, b: Unit) -> Unit:
    return Unit(a.factor / b.factor, d_div(a.dims, b.dims), f"({a.text})/({b.text})")


def unit_pow(a: Unit, n: int) -> Unit:
    return Unit(a.factor ** n, d_pow(a.dims, n), f"({a.text})^{n}")


def same_dims(a, b) -> bool:
    return tuple(a) == tuple(b)
