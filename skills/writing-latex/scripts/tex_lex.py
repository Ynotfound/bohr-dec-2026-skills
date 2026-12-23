"""Line-aware LaTeX tokenizer used by the static analyzer (no TeX needed)."""
from __future__ import annotations

from tex_rules import RAW_ENVS


def lex(text: str, file_rel: str) -> dict:
    """Tokenize LaTeX source into a flat list of (kind, text, line, offset).

    Comments, \\verb, \\url arguments and verbatim-like environments are
    skipped so that their content never triggers false positives. Lines are
    1-based relative to the file.
    """
    tokens = []
    issues = []
    i = 0
    n = len(text)
    line = 1
    allow_at = False

    def push(kind, val, ln, off):
        tokens.append((kind, val, ln, off))

    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
            i += 1
            continue
        if ch in " \t\r":
            i += 1
            continue
        if ch == "%":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if ch == "\\":
            start = i
            ln = line
            if i + 1 >= n:
                push("cmd", " ", ln, start)
                i += 1
                continue
            nxt = text[i + 1]
            if not (nxt.isalpha() or (allow_at and nxt == "@")):
                if nxt == "\n":
                    line += 1
                push("cmd", nxt, ln, start)
                i += 2
                continue
            j = i + 1
            while j < n and (text[j].isalpha() or (allow_at and text[j] == "@")):
                j += 1
            name = text[i + 1:j]
            i = j
            if name == "makeatletter":
                allow_at = True
            elif name == "makeatother":
                allow_at = False
            if name == "verb":
                k = i
                if k < n and text[k] == "*":
                    k += 1
                if k < n and text[k] != "\n":
                    delim = text[k]
                    k += 1
                    end = text.find(delim, k)
                    nl = text.find("\n", k)
                    if end < 0 or (0 <= nl < end):
                        issues.append({
                            "code": "VERB_UNTERMINATED", "file": file_rel, "line": ln,
                            "message": "\\verb delimiter %r is not closed on this line" % delim,
                        })
                        i = n if nl < 0 else nl
                    else:
                        i = end + 1
                push("cmd", "verb", ln, start)
                continue
            if name in ("url", "nolinkurl"):
                k = i
                while k < n and text[k] in " \t":
                    k += 1
                if k < n and text[k] == "{":
                    end = text.find("}", k + 1)
                    nl = text.find("\n", k)
                    if end >= 0 and (nl < 0 or end < nl):
                        i = end + 1
                push("cmd", name, ln, start)
                continue
            if name == "lstinline":
                k = i
                if k < n and text[k] == "[":
                    end = text.find("]", k + 1)
                    nl = text.find("\n", k)
                    if end >= 0 and (nl < 0 or end < nl):
                        k = end + 1
                if k < n and text[k] != "\n":
                    delim = text[k]
                    k += 1
                    end = text.find(delim, k)
                    nl = text.find("\n", k)
                    if end < 0 or (0 <= nl < end):
                        i = n if nl < 0 else nl
                    else:
                        i = end + 1
                push("cmd", "lstinline", ln, start)
                continue
            if name in ("begin", "end"):
                k = i
                while k < n and text[k] in " \t":
                    k += 1
                if k < n and text[k] == "{":
                    close = k + 1
                    while close < n and text[close] not in "}\n":
                        close += 1
                    if close < n and text[close] == "}":
                        env = text[k + 1:close].strip()
                        i = close + 1
                        if name == "begin":
                            push("begin", env, ln, start)
                            if env in RAW_ENVS:
                                marker = "\\end{" + env + "}"
                                pos = text.find(marker, i)
                                if pos >= 0:
                                    end_line = ln + text.count("\n", i, pos)
                                    push("end", env, end_line, pos)
                                    i = pos + len(marker)
                        else:
                            push("end", env, ln, start)
                        continue
                push("cmd", name, ln, start)
                continue
            push("cmd", name, ln, start)
            continue
        if ch == "{":
            push("lbrace", "{", line, i)
            i += 1
            continue
        if ch == "}":
            push("rbrace", "}", line, i)
            i += 1
            continue
        push("char", ch, line, i)
        i += 1
    return {"file": file_rel, "tokens": tokens, "issues": issues}


def token_text(tok) -> str:
    kind, val = tok[0], tok[1]
    if kind == "cmd":
        return "\\" + val
    if kind == "begin":
        return "\\begin{" + val + "}"
    if kind == "end":
        return "\\end{" + val + "}"
    return val
