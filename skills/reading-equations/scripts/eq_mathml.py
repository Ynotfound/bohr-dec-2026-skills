"""Presentation MathML -> canonical LaTeX, linear/naive text, expression AST and symbols."""
from __future__ import annotations

import re

from eq_core import (TOOL, VERSION, canon, diag, element_text, local, norm_space, parse_xml,
                     sha256_file, sha256_text, sorted_counts)

GREEK = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\epsilon",
    "ϵ": r"\varepsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ϑ": r"\vartheta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu", "ξ": r"\xi",
    "π": r"\pi", "ϖ": r"\varpi", "ρ": r"\rho", "ϱ": r"\varrho", "σ": r"\sigma",
    "ς": r"\varsigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\phi", "ϕ": r"\varphi",
    "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega", "Γ": r"\Gamma", "Δ": r"\Delta",
    "Θ": r"\Theta", "Λ": r"\Lambda", "Ξ": r"\Xi", "Π": r"\Pi", "Σ": r"\Sigma",
    "Υ": r"\Upsilon", "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
}
FUNCTIONS = {
    "sin", "cos", "tan", "cot", "sec", "csc", "arcsin", "arccos", "arctan", "sinh",
    "cosh", "tanh", "coth", "exp", "log", "ln", "lg", "lim", "max", "min", "sup", "inf",
    "det", "dim", "gcd", "arg", "deg", "mod", "Pr",
}
LIMIT_BASES = {r"\sum", r"\prod", r"\int", r"\lim", r"\max", r"\min", r"\sup", r"\inf"}
MO_TEX = {
    "−": "-", "–": "-", "×": r"\times", "·": r"\cdot", "⋅": r"\cdot", "∗": "*",
    "±": r"\pm", "∓": r"\mp", "÷": r"\div", "≤": r"\leq", "≥": r"\geq", "≠": r"\neq",
    "≈": r"\approx", "∼": r"\sim", "≃": r"\simeq", "≅": r"\cong", "≡": r"\equiv",
    "∝": r"\propto", "∞": r"\infty", "∂": r"\partial", "∇": r"\nabla", "∑": r"\sum",
    "∏": r"\prod", "∫": r"\int", "∈": r"\in", "∉": r"\notin", "→": r"\to",
    "←": r"\leftarrow", "⇒": r"\Rightarrow", "⇌": r"\rightleftharpoons", "⟨": r"\langle",
    "⟩": r"\rangle", "°": r"^{\circ}", "′": "'", "″": "''", "…": r"\ldots",
    "⋯": r"\cdots", "≪": r"\ll", "≫": r"\gg", "⊥": r"\perp", "∥": r"\parallel",
    "ℏ": r"\hbar", "ℓ": r"\ell", "∅": r"\emptyset", "⊂": r"\subset", "⊆": r"\subseteq",
    "∪": r"\cup", "∩": r"\cap", "∀": r"\forall", "∃": r"\exists", "≈": r"\approx",
}
ARITH = {"+": "+", "-": "-", "−": "-", "–": "-", "*": "*", "×": "*", "·": "*", "⋅": "*",
         "∗": "*", "/": "/", "÷": "/", "^": "^"}
REL = {"=": "=", ":=": "=", "<": "<", ">": ">", "≤": "<=", "≥": ">=", "≠": "!=", "≈": "≈",
       "∼": "≈", "≡": "≡", "∝": "∝"}
ACCENTS = {"¯": r"\bar", "‾": r"\overline", "^": r"\widehat", "ˆ": r"\widehat", "˜": r"\widetilde",
           "~": r"\widetilde", "→": r"\vec", "⃗": r"\vec", "˙": r"\dot", "¨": r"\ddot",
           "︙": r"\vdots", "⋯": r"\cdots"}
PLAIN_OPS = {"−": "-", "–": "-", "×": "*", "·": "*", "⋅": "*", "∗": "*", "÷": "/",
             "≤": "<=", "≥": ">=", "≠": "!=", "∼": "≈", "′": "'", "″": "''"}
NUM_RE = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
ATOM_TEX_RE = re.compile(r"^(?:\\[A-Za-z]+\{[^{}]*\}|\\[A-Za-z]+|[A-Za-z0-9])$")
SIMPLE_SUB_RE = re.compile(r"^[\w.]*$", re.UNICODE)
ESCAPES = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%", "#": r"\#",
           "&": r"\&", "_": r"\_", "$": r"\$", "^": r"\^{}", "~": r"\sim "}


def esc_text(text: str) -> str:
    return "".join(ESCAPES.get(ch, ch) for ch in text)


def mi_tex(el) -> str:
    text = norm_space(element_text(el))
    variant = el.get("mathvariant", "")
    if not text:
        return ""
    if text in GREEK:
        return GREEK[text]
    if len(text) == 1:
        if variant == "normal" and text.isascii() and text.isalpha():
            return r"\mathrm{" + text + "}"
        return esc_text(text)
    if text in FUNCTIONS:
        return "\\" + text
    if variant == "normal":
        return r"\mathrm{" + esc_text(text) + "}"
    return r"\mathit{" + esc_text(text) + "}"


def mo_tex(el) -> str:
    text = norm_space(element_text(el))
    if not text:
        return ""
    if text in MO_TEX:
        return MO_TEX[text]
    if text.isascii():
        if len(text) > 1 and text.isalpha():
            return ("\\" + text) if text in FUNCTIONS else r"\operatorname{" + text + "}"
        if text == "-":
            return "-"
        if text in {"(", ")", "[", "]", "|", ",", ";", ":", "!", "?", ".", "/", "'", "<", ">", "+", "*", "="}:
            return text
        return esc_text(text)
    return r"\text{" + esc_text(text) + "}"


def delim_tex(ch: str) -> str:
    return {"(": "(", ")": ")", "[": "[", "]": "]", "{": r"\{", "}": r"\}", "|": "|",
            "‖": r"\|", "⟨": r"\langle", "⟩": r"\rangle", "": "."}.get(ch, mo_tex_text(ch))


def mo_tex_text(ch: str) -> str:
    if ch in MO_TEX:
        return MO_TEX[ch]
    return esc_text(ch)


def _children(el):
    return [c for c in el if isinstance(c.tag, str)]


def _join(parts, sep=" ") -> str:
    return norm_space(sep.join(p for p in parts if p))


def tex(el) -> str:
    n = local(el.tag)
    ch = _children(el)
    if n in ("math", "mrow", "mstyle", "mpadded", "maction", "mphantom"):
        return _join(tex(c) for c in ch)
    if n == "semantics":
        return tex(ch[0]) if ch else ""
    if n == "mi":
        out = mi_tex(el)
        return out if out else _join(tex(c) for c in ch)
    if n == "mn":
        return esc_text(norm_space(element_text(el)))
    if n == "mo":
        return mo_tex(el) if el.text and el.text.strip() else _join(tex(c) for c in ch)
    if n == "mtext":
        return r"\text{" + esc_text(norm_space(element_text(el))) + "}"
    if n == "mspace":
        return ""
    if n == "mfrac":
        if len(ch) < 2:
            return r"\frac{" + (tex(ch[0]) if ch else "") + "}{}"
        return r"\frac{" + tex(ch[0]) + "}{" + tex(ch[1]) + "}"
    if n == "msqrt":
        return r"\sqrt{" + _join(tex(c) for c in ch) + "}"
    if n == "mroot":
        if len(ch) < 2:
            return r"\sqrt{" + (tex(ch[0]) if ch else "") + "}"
        return r"\sqrt[" + tex(ch[1]) + "]{" + tex(ch[0]) + "}"
    if n == "msup":
        return _script(tex(ch[0]) if ch else "", None, tex(ch[1]) if len(ch) > 1 else "")
    if n == "msub":
        return _script(tex(ch[0]) if ch else "", tex(ch[1]) if len(ch) > 1 else "", None)
    if n == "msubsup":
        return _script(tex(ch[0]) if ch else "", tex(ch[1]) if len(ch) > 1 else "", tex(ch[2]) if len(ch) > 2 else "")
    if n == "mfenced":
        op = delim_tex(el.get("open", "("))
        cl = delim_tex(el.get("close", ")"))
        sep = el.get("separators", ",")
        sep = "" if sep is None else sep.strip()
        inner = _join((tex(c) for c in ch), (sep + " ") if sep else " ")
        return op + " " + inner + " " + cl if inner else op + cl
    if n == "mtable":
        rows = []
        for row in ch:
            cells = _children(row) if local(row.tag) == "mtr" else [row]
            rows.append([tex(c) for c in cells])
        ncols = max((len(r) for r in rows), default=0)
        colalign = el.get("columnalign", "").split()
        body = r" \\ ".join(" & ".join(r) for r in rows)
        if colalign:
            spec = "".join({"left": "l", "right": "r", "center": "c"}.get(a, "c") for a in colalign)
            if len(spec) < ncols:
                spec = (colalign[-1] if colalign else "c")[0:1].replace("l", "l").replace("r", "r").replace("c", "c")
                spec = "".join({"left": "l", "right": "r", "center": "c"}.get(a, "c") for a in colalign)
                spec = (spec * ncols)[:ncols] if spec else "c" * ncols
            return r"\begin{array}{" + spec + "} " + body + r" \end{array}"
        return r"\begin{matrix} " + body + r" \end{matrix}"
    if n == "mover":
        base = tex(ch[0]) if ch else ""
        over_el = ch[1] if len(ch) > 1 else None
        over_raw = norm_space(element_text(over_el)) if over_el is not None else ""
        if over_raw in ACCENTS and local(over_el.tag) in ("mo", "mi", "mtext"):
            return ACCENTS[over_raw] + "{" + base + "}"
        return r"\overset{" + (tex(over_el) if over_el is not None else "") + "}{" + base + "}"
    if n == "munder":
        base = tex(ch[0]) if ch else ""
        under = tex(ch[1]) if len(ch) > 1 else ""
        if base in LIMIT_BASES:
            return base + "_{" + under + "}"
        return r"\underset{" + under + "}{" + base + "}"
    if n == "munderover":
        base = tex(ch[0]) if ch else ""
        under = tex(ch[1]) if len(ch) > 1 else ""
        over = tex(ch[2]) if len(ch) > 2 else ""
        if base in LIMIT_BASES:
            return base + "_{" + under + "}^{" + over + "}"
        return r"\underset{" + under + r"}{\overset{" + over + r"}{" + base + r"}}"
    if n == "menclose":
        inner = _join(tex(c) for c in ch)
        if el.get("notation", "box").startswith("top"):
            return r"\overline{" + inner + "}"
        return r"\boxed{" + inner + "}"
    if ch:
        return _join(tex(c) for c in ch)
    return r"\text{" + esc_text(norm_space(element_text(el))) + "}"


def _script(base: str, sub, sup) -> str:
    b = base if ATOM_TEX_RE.match(base) else "{" + base + "}"
    if sub is not None:
        b += "_{" + sub + "}"
    if sup is not None:
        b += "^{" + sup + "}"
    return b


def mi_plain(el) -> str:
    return norm_space(element_text(el))


def sub_plain(el) -> str:
    n = local(el.tag)
    ch = _children(el)
    if n in ("mi", "mn", "mtext"):
        return norm_space(element_text(el)).replace(" ", "")
    if n == "mo":
        t = norm_space(element_text(el))
        return PLAIN_OPS.get(t, t).replace(" ", "")
    if n == "mspace":
        return ""
    joined = "".join(sub_plain(c) for c in ch)
    return joined if joined else norm_space(element_text(el)).replace(" ", "")


def sym_key(base: str, sub=None) -> str:
    base = norm_space(base)
    if not sub:
        return base
    sub = norm_space(sub)
    if SIMPLE_SUB_RE.match(sub):
        return base + "_" + sub
    return base + "_{" + sub + "}"


def mo_plain(el) -> str:
    t = norm_space(element_text(el))
    return PLAIN_OPS.get(t, t)


def wrap_atom(text: str) -> str:
    if re.fullmatch(r"[\w.π]+", text):
        return text
    return "(" + text + ")"


def linear(el) -> str:
    n = local(el.tag)
    ch = _children(el)
    if n in ("math", "mrow", "mstyle", "mpadded", "maction", "mphantom"):
        return _join(linear(c) for c in ch)
    if n == "semantics":
        return linear(ch[0]) if ch else ""
    if n == "mi":
        return mi_plain(el)
    if n == "mn":
        return norm_space(element_text(el))
    if n == "mtext":
        return norm_space(element_text(el))
    if n == "mspace":
        return ""
    if n == "mo":
        return mo_plain(el) if el.text and el.text.strip() else _join(linear(c) for c in ch)
    if n == "mfrac":
        if len(ch) < 2:
            return "((" + (linear(ch[0]) if ch else "") + ")/())"
        return "((" + linear(ch[0]) + ")/(" + linear(ch[1]) + "))"
    if n == "msqrt":
        return "sqrt(" + _join(linear(c) for c in ch) + ")"
    if n == "mroot":
        if len(ch) < 2:
            return "sqrt(" + (linear(ch[0]) if ch else "") + ")"
        return "((" + linear(ch[0]) + ")^(1/(" + linear(ch[1]) + ")))"
    if n == "msup":
        return wrap_atom(linear(ch[0]) if ch else "") + "^(" + (linear(ch[1]) if len(ch) > 1 else "") + ")"
    if n == "msub":
        if len(ch) >= 2 and local(ch[0].tag) == "mi":
            return sym_key(mi_plain(ch[0]), sub_plain(ch[1]))
        return wrap_atom(linear(ch[0]) if ch else "") + "_" + (linear(ch[1]) if len(ch) > 1 else "")
    if n == "msubsup":
        if len(ch) >= 2 and local(ch[0].tag) == "mi":
            base = sym_key(mi_plain(ch[0]), sub_plain(ch[1]))
        else:
            base = wrap_atom(linear(ch[0]) if ch else "") + "_" + (linear(ch[1]) if len(ch) > 1 else "")
        return wrap_atom(base) + "^(" + (linear(ch[2]) if len(ch) > 2 else "") + ")"
    if n == "mfenced":
        op = el.get("open", "(")
        cl = el.get("close", ")")
        sep = el.get("separators", ",")
        sep = "" if sep is None else sep.strip()
        return op + _join((linear(c) for c in ch), (sep + " ") if sep else " ") + cl
    if n == "mtable":
        rows = []
        for row in ch:
            cells = _children(row) if local(row.tag) == "mtr" else [row]
            rows.append(", ".join(linear(c) for c in cells))
        return "[" + "; ".join(rows) + "]"
    if n in ("mover", "munder", "munderover"):
        return _join(linear(c) for c in ch)
    if n == "menclose":
        return _join(linear(c) for c in ch)
    return _join(linear(c) for c in ch) if ch else norm_space(element_text(el))


def naive(el) -> str:
    n = local(el.tag)
    ch = _children(el)
    if n in ("math", "mrow", "mstyle", "mpadded", "maction", "mphantom"):
        return _join(naive(c) for c in ch)
    if n == "semantics":
        return naive(ch[0]) if ch else ""
    if n in ("mi", "mn", "mtext"):
        return norm_space(element_text(el))
    if n == "mspace":
        return ""
    if n == "mo":
        return mo_plain(el)
    if n == "mfrac":
        return _join([naive(ch[0]) if ch else "", "/", naive(ch[1]) if len(ch) > 1 else ""])
    if n == "msqrt":
        return "sqrt " + _join(naive(c) for c in ch)
    if n == "mroot":
        return "root " + _join(naive(c) for c in ch)
    if n == "msup":
        return _join([naive(ch[0]) if ch else "", "^", naive(ch[1]) if len(ch) > 1 else ""])
    if n == "msub":
        if len(ch) >= 2 and local(ch[0].tag) == "mi":
            return sym_key(mi_plain(ch[0]), sub_plain(ch[1]))
        return _join(naive(c) for c in ch)
    if n == "msubsup":
        base = sym_key(mi_plain(ch[0]), sub_plain(ch[1])) if len(ch) >= 2 and local(ch[0].tag) == "mi" else _join(naive(c) for c in ch[:2])
        return _join([base, "^", naive(ch[2]) if len(ch) > 2 else ""])
    if n == "mfenced":
        op = el.get("open", "(")
        cl = el.get("close", ")")
        sep = el.get("separators", ",")
        sep = "" if sep is None else sep.strip()
        return op + _join((naive(c) for c in ch), (sep + " ") if sep else " ") + cl
    if n == "mtable":
        rows = []
        for row in ch:
            cells = _children(row) if local(row.tag) == "mtr" else [row]
            rows.append(", ".join(naive(c) for c in cells))
        return "[" + "; ".join(rows) + "]"
    if n == "menclose":
        return _join(naive(c) for c in ch)
    return _join(naive(c) for c in ch) if ch else norm_space(element_text(el))


from pathlib import Path

from eq_core import EqError


def _add_diag(diags, d):
    key = (d["code"], d["message"])
    for existing in diags:
        if (existing["code"], existing["message"]) == key:
            return
    diags.append(d)


def _unsupported(code, message, diags):
    _add_diag(diags, diag(code, message))
    return {"t": "unsupported", "code": code, "message": message}


def _flat(children, diags):
    out = []
    for c in children:
        out.extend(_items(c, diags))
    return out


def _bad_node(code):
    return {"t": "val", "node": {"k": "unsupported", "why": code}}


def _items(el, diags):
    n = local(el.tag)
    ch = _children(el)
    if n in ("math", "mrow", "mstyle", "mpadded", "maction", "mphantom"):
        return _flat(ch, diags)
    if n == "semantics":
        return _items(ch[0], diags) if ch else []
    if n == "annotation" or n == "annotation-xml":
        return []
    if n == "mi":
        text = norm_space(element_text(el))
        if not text:
            return []
        if text in FUNCTIONS and el.get("mathvariant") != "normal":
            return [{"t": "func", "name": text}]
        return [{"t": "val", "node": {"k": "sym", "key": sym_key(text)}}]
    if n == "mn":
        text = norm_space(element_text(el))
        if NUM_RE.fullmatch(text):
            return [{"t": "val", "node": {"k": "num", "v": text}}]
        return [_unsupported("E_BAD_NUMBER", f"number literal not recognized: {text!r}", diags)]
    if n == "mo":
        text = norm_space(element_text(el))
        if text in ARITH:
            return [{"t": "op", "op": ARITH[text]}]
        if text in REL:
            return [{"t": "rel", "op": REL[text]}]
        if text in ("(", "[", "{", "⟨"):
            return [{"t": "lp", "ch": text}]
        if text in (")", "]", "}", "⟩"):
            return [{"t": "rp", "ch": text}]
        return [_unsupported("E_UNSUPPORTED_OPERATOR", f"operator {text!r} is not evaluated numerically", diags)]
    if n == "mtext":
        return [{"t": "text", "v": element_text(el)}]
    if n == "mspace":
        return []
    if n == "mfrac":
        if len(ch) != 2:
            _add_diag(diags, diag("E_MALFORMED", f"mfrac expects 2 children, got {len(ch)}"))
            return [_bad_node("E_MALFORMED")]
        a = _parse_expr(_items(ch[0], diags), diags)
        b = _parse_expr(_items(ch[1], diags), diags)
        return [{"t": "val", "node": {"k": "div", "a": a, "b": b}}]
    if n == "msqrt":
        arg = _parse_expr(_flat(ch, diags), diags)
        return [{"t": "val", "node": {"k": "call", "fn": "sqrt", "a": arg}}]
    if n == "mroot":
        if len(ch) != 2:
            _add_diag(diags, diag("E_MALFORMED", f"mroot expects 2 children, got {len(ch)}"))
            return [_bad_node("E_MALFORMED")]
        base = _parse_expr(_items(ch[0], diags), diags)
        index = _parse_expr(_items(ch[1], diags), diags)
        return [{"t": "val", "node": {"k": "pow", "a": base, "b": {"k": "div", "a": {"k": "num", "v": "1"}, "b": index}}}]
    if n == "msup":
        if len(ch) != 2:
            _add_diag(diags, diag("E_MALFORMED", f"msup expects 2 children, got {len(ch)}"))
            return [_bad_node("E_MALFORMED")]
        base = _parse_expr(_items(ch[0], diags), diags)
        exp = _parse_expr(_items(ch[1], diags), diags)
        return [{"t": "val", "node": {"k": "pow", "a": base, "b": exp}}]
    if n in ("msub", "msubsup"):
        need = 2 if n == "msub" else 3
        if len(ch) != need:
            _add_diag(diags, diag("E_MALFORMED", f"{n} expects {need} children, got {len(ch)}"))
            return [_bad_node("E_MALFORMED")]
        base_el = ch[0]
        base_text = norm_space(element_text(base_el)) if local(base_el.tag) == "mi" else ""
        if base_text and (base_text not in FUNCTIONS or base_el.get("mathvariant") == "normal"):
            node = {"k": "sym", "key": sym_key(base_text, sub_plain(ch[1]))}
        else:
            _unsupported("E_NON_SYMBOL_SUBSCRIPT", "subscript is attached to a non-symbol base; structure only", diags)
            return [_bad_node("E_NON_SYMBOL_SUBSCRIPT")]
        if n == "msubsup":
            exp = _parse_expr(_items(ch[2], diags), diags)
            node = {"k": "pow", "a": node, "b": exp}
        return [{"t": "val", "node": node}]
    if n == "mfenced":
        if len(ch) == 1:
            inner = _parse_expr(_items(ch[0], diags), diags)
            return [{"t": "val", "node": inner}]
        _unsupported("E_FENCED_MULTI", "fenced group with several entries is structure only", diags)
        return [_bad_node("E_FENCED_MULTI")]
    if n == "mover":
        _unsupported("E_ACCENT_NOT_EVALUABLE", "accented or overset expression is structure only", diags)
        return [_bad_node("E_ACCENT_NOT_EVALUABLE")]
    if n in ("munder", "munderover"):
        _unsupported("E_LIMIT_OPERATOR", "limit / summation-style operator is structure only", diags)
        return [_bad_node("E_LIMIT_OPERATOR")]
    if n == "mtable":
        _unsupported("E_MATRIX", "matrix or piecewise table is structure only", diags)
        return [_bad_node("E_MATRIX")]
    if n == "menclose":
        _unsupported("E_ENCLOSE", "enclosed expression is structure only", diags)
        return [_bad_node("E_ENCLOSE")]
    if ch:
        return _flat(ch, diags)
    _unsupported("E_UNSUPPORTED_TAG", f"unsupported element <{n}>", diags)
    return [_bad_node("E_UNSUPPORTED_TAG")]


class _Parser:
    def __init__(self, tokens, diags):
        self.t = tokens
        self.i = 0
        self.diags = diags
        self.bad = False
        self.first = None

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def take(self):
        tok = self.peek()
        if tok is not None:
            self.i += 1
        return tok

    def fail(self, code, message):
        self.bad = True
        if self.first is None:
            self.first = code
        _add_diag(self.diags, diag(code, message))
        return {"k": "unsupported", "why": code}

    def parse(self):
        if not self.t:
            return self.fail("E_EMPTY", "empty expression")
        node = self.expr()
        if not self.bad and self.i != len(self.t):
            return self.fail("E_SYNTAX", f"unexpected token {self.peek().get('t')!r} at position {self.i}")
        return node

    def expr(self):
        node = self.term()
        while True:
            tok = self.peek()
            if tok is not None and tok["t"] == "op" and tok["op"] in "+-":
                self.take()
                rhs = self.term()
                node = {"k": "add" if tok["op"] == "+" else "sub", "a": node, "b": rhs}
            else:
                return node

    def starts_value(self, tok):
        return tok is not None and tok["t"] in ("val", "func", "lp")

    def term(self):
        node = self.unary()
        while True:
            tok = self.peek()
            if tok is None:
                return node
            if tok["t"] == "op" and tok["op"] in "*/":
                self.take()
                rhs = self.unary()
                node = {"k": "mul" if tok["op"] == "*" else "div", "a": node, "b": rhs}
            elif self.starts_value(tok):
                rhs = self.unary()
                node = {"k": "mul", "a": node, "b": rhs}
            else:
                return node

    def unary(self):
        tok = self.peek()
        if tok is not None and tok["t"] == "op" and tok["op"] in "+-":
            self.take()
            inner = self.unary()
            return {"k": "neg", "a": inner} if tok["op"] == "-" else inner
        return self.power()

    def power(self):
        base = self.atom()
        tok = self.peek()
        if tok is not None and tok["t"] == "op" and tok["op"] == "^":
            self.take()
            exp = self.unary()
            return {"k": "pow", "a": base, "b": exp}
        return base

    def atom(self):
        tok = self.take()
        if tok is None:
            return self.fail("E_UNEXPECTED_END", "expression ended early")
        kind = tok["t"]
        if kind == "val":
            return tok["node"]
        if kind == "func":
            nxt = self.peek()
            if nxt is not None and nxt["t"] == "lp":
                self.take()
                arg = self.expr()
                end = self.take()
                if end is None or end["t"] != "rp":
                    return self.fail("E_UNBALANCED", "unclosed parenthesis after function argument")
                return {"k": "call", "fn": tok["name"], "a": arg}
            arg = self.unary()
            return {"k": "call", "fn": tok["name"], "a": arg}
        if kind == "lp":
            arg = self.expr()
            end = self.take()
            if end is None or end["t"] != "rp":
                return self.fail("E_UNBALANCED", "unclosed parenthesis")
            return arg
        return self.fail("E_SYNTAX", f"unexpected token {kind!r}")


def _parse_tokens(tokens, diags):
    for tok in tokens:
        if tok["t"] == "text":
            _add_diag(diags, diag("E_TEXT_IN_EXPRESSION", "embedded text or unit inside an expression; verify manually"))
            return {"k": "unsupported", "why": "E_TEXT_IN_EXPRESSION"}
        if tok["t"] == "op" and tok["op"] == "^":
            pass
    parser = _Parser(tokens, diags)
    node = parser.parse()
    if parser.bad:
        return {"k": "unsupported", "why": parser.first or "E_SYNTAX"}
    return node


def _parse_expr(items, diags):
    if not items:
        _add_diag(diags, diag("E_EMPTY", "empty expression"))
        return {"k": "unsupported", "why": "E_EMPTY"}
    for it in items:
        if it["t"] == "unsupported":
            return {"k": "unsupported", "why": it["code"]}
    depth = 0
    rels = []
    for idx, it in enumerate(items):
        if it["t"] == "lp":
            depth += 1
        elif it["t"] == "rp":
            depth = max(0, depth - 1)
        elif it["t"] == "rel" and depth == 0:
            rels.append(idx)
    if len(rels) > 1:
        _add_diag(diags, diag("E_MULTI_RELATION", "chained relations are structure only"))
        return {"k": "unsupported", "why": "E_MULTI_RELATION"}
    if len(rels) == 1:
        idx = rels[0]
        lhs = _parse_tokens(items[:idx], diags)
        rhs = _parse_tokens(items[idx + 1:], diags)
        return {"k": "rel", "op": items[idx]["op"], "a": lhs, "b": rhs}
    return _parse_tokens(items, diags)


def has_unsupported(node):
    if isinstance(node, dict):
        if node.get("k") == "unsupported":
            return True
        return any(has_unsupported(v) for v in node.values())
    if isinstance(node, list):
        return any(has_unsupported(v) for v in node)
    return False


def collect_symbols(el, out):
    n = local(el.tag)
    ch = _children(el)
    if n in ("annotation", "annotation-xml"):
        return
    if n == "semantics":
        if ch:
            collect_symbols(ch[0], out)
        return
    if n == "mi":
        text = norm_space(element_text(el))
        if text and text not in FUNCTIONS and not ch:
            out.append(text)
        for c in ch:
            collect_symbols(c, out)
        return
    if n in ("msub", "msubsup") and len(ch) >= 2 and local(ch[0].tag) == "mi":
        base = norm_space(element_text(ch[0]))
        if base and base not in FUNCTIONS:
            out.append(sym_key(base, sub_plain(ch[1])))
        if n == "msubsup" and len(ch) >= 3:
            collect_symbols(ch[2], out)
        return
    if n == "msup" and len(ch) >= 2 and local(ch[0].tag) == "mi":
        base = norm_space(element_text(ch[0]))
        if base and base not in FUNCTIONS:
            out.append(base)
        collect_symbols(ch[1], out)
        return
    for c in ch:
        collect_symbols(c, out)


def _formula_id(math_el, ancestors, index):
    for a in reversed(ancestors):
        if local(a.tag) in ("disp-formula", "formula", "equation", "e") and a.get("id"):
            return a.get("id").strip()
    if math_el.get("id"):
        return math_el.get("id").strip()
    for a in reversed(ancestors):
        if a.get("id"):
            return a.get("id").strip()
    return f"formula-{index:04d}"


def _formula_label(ancestors):
    for a in reversed(ancestors):
        for c in _children(a):
            if local(c.tag) == "label":
                text = norm_space(element_text(c))
                if text:
                    return text
        attr = a.get("label")
        if isinstance(attr, str) and attr.strip():
            return norm_space(attr)
    return ""


def build_formula(math_el, ancestors, index):
    diags = []
    source_id = _formula_id(math_el, ancestors, index)
    label = _formula_label(ancestors)
    latex = norm_space(tex(math_el))
    lin = norm_space(linear(math_el))
    flat = norm_space(naive(math_el))
    items = _items(math_el, diags)
    top = _parse_expr(items, diags)
    raw_symbols = []
    collect_symbols(math_el, raw_symbols)
    unique = []
    for s in raw_symbols:
        if s not in unique:
            unique.append(s)
    occurrences = {s: 0 for s in unique}
    for s in raw_symbols:
        occurrences[s] += 1
    tags = sorted_counts(local(c.tag) for c in math_el.iter() if c is not math_el and isinstance(c.tag, str))
    eval_ready = (not has_unsupported(top)) and not any(d["code"].startswith("E_") for d in diags)
    content_math = any(local(c.tag) in ("apply", "ci", "cn", "csymbol", "bind") for c in math_el.iter())
    annotation_count = sum(1 for c in math_el.iter() if local(c.tag) in ("annotation", "annotation-xml"))
    digest = sha256_text(canon({"source_id": source_id, "label": label, "latex": latex, "linear": lin, "ast": top}))
    return {"index": index, "source_id": source_id, "label": label, "latex": latex, "linear": lin,
            "naive": flat, "ast": top, "symbols": sorted(unique), "symbol_occurrences": occurrences,
            "eval_ready": eval_ready, "content_math": content_math, "annotation_count": annotation_count,
            "element_counts": tags, "diagnostics": diags, "digest": digest}


def extract_formulas(xml_path, source_label=None):
    root = parse_xml(xml_path)
    found = []

    def walk(el, ancestors):
        if local(el.tag) == "math":
            found.append(build_formula(el, ancestors, len(found) + 1))
            return
        for c in _children(el):
            walk(c, ancestors + [el])

    walk(root, [])
    if not found:
        raise EqError("E_NO_MATH", "no <math> elements found in the XML; inspect the input before extracting")
    symbols = {}
    for eq in found:
        for s in eq["symbols"]:
            rec = symbols.setdefault(s, {"occurrences": 0, "equations": []})
            rec["occurrences"] += eq["symbol_occurrences"][s]
            rec["equations"].append(eq["source_id"])
    ordered = {k: symbols[k] for k in sorted(symbols)}
    return {"tool": TOOL, "version": VERSION,
            "source": {"file": source_label or Path(xml_path).name, "sha256": sha256_file(xml_path),
                       "bytes": Path(xml_path).stat().st_size},
            "count": len(found), "equations": found, "symbols": ordered,
            "digest": sha256_text(canon(found))}
