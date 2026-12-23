"""Small brace-aware BibTeX parser with line-numbered diagnostics."""
from __future__ import annotations

import bisect

SKIP_TYPES = {"comment", "preamble", "string"}


def _line_starts(text):
    starts = [0]
    for idx, ch in enumerate(text):
        if ch == "\n":
            starts.append(idx + 1)
    return starts


def parse_bib(text: str, file_rel: str) -> dict:
    """Parse a .bib database. Returns entries, keys (key -> line) and raw issues."""
    starts = _line_starts(text)
    n = len(text)

    def line_of(off):
        return bisect.bisect_right(starts, max(0, min(off, n)))

    def skip_ws(k):
        while k < n and text[k] in " \t\r\n":
            k += 1
        return k

    def skip_group(k, opener, closer):
        depth = 1
        while k < n:
            c = text[k]
            if c == "\\" and k + 1 < n:
                k += 2
                continue
            if opener != closer and c == opener:
                depth += 1
            elif c == closer:
                depth -= 1
                if depth == 0:
                    return k + 1
            k += 1
        return -1

    entries = []
    issues = []
    keys = {}
    i = 0

    def bad(off, message):
        issues.append({"code": "BIB_SYNTAX", "file": file_rel, "line": line_of(off), "message": message})

    while True:
        at = text.find("@", i)
        if at < 0:
            break
        i = at + 1
        j = i
        while j < n and (text[j].isalpha() or text[j] == "_"):
            j += 1
        etype = text[i:j].lower()
        k = skip_ws(j)
        if k >= n or text[k] not in "{(":
            if etype and etype not in SKIP_TYPES:
                bad(at, "entry @%s has no opening brace" % etype)
            i = k if k > at else at + 1
            continue
        opener = text[k]
        closer = "}" if opener == "{" else ")"
        i = k + 1
        if etype in SKIP_TYPES:
            end = skip_group(i, opener, closer)
            i = end if end > 0 else n
            continue
        k = i
        while k < n and text[k] not in "," + closer:
            k += 1
        key = text[i:k].strip()
        entry_line = line_of(at)
        if k >= n or text[k] != ",":
            end = skip_group(i, opener, closer)
            bad(at, "entry @%s{%s} has no comma after the citation key" % (etype, key or "?"))
            i = end if end > 0 else n
            if key:
                entries.append({"key": key, "type": etype, "line": entry_line, "fields": []})
                if key in keys:
                    issues.append({"code": "BIB_DUPLICATE_KEY", "file": file_rel, "line": entry_line,
                                   "message": "duplicate BibTeX key %r (first defined on line %d)" % (key, keys[key])})
                else:
                    keys[key] = entry_line
            continue
        i = k + 1
        fields = []
        closed = False
        while i < n:
            i = skip_ws(i)
            while i < n and text[i] == ",":
                i = skip_ws(i + 1)
            if i >= n:
                break
            if text[i] == closer:
                i += 1
                closed = True
                break
            k = i
            while k < n and (text[k].isalnum() or text[k] in "_-:."):
                k += 1
            fname = text[i:k].strip()
            k2 = skip_ws(k)
            if not fname or k2 >= n or text[k2] != "=":
                bad(i, "malformed field%r in entry %r" % ((" " + fname) if fname else "", key or "?"))
                while i < n and text[i] not in "," + closer:
                    i += 1
                if i < n and text[i] == closer:
                    i += 1
                    closed = True
                    break
                i += 1
                continue
            fields.append(fname.lower())
            i = skip_ws(k2 + 1)
            value_ok = False
            while i < n:
                c = text[i]
                if c == "{":
                    end = skip_group(i + 1, "{", "}")
                    if end < 0:
                        bad(i, "unclosed braced value for field %r in entry %r" % (fname, key or "?"))
                        i = n
                        value_ok = False
                        break
                    i = end
                    value_ok = True
                elif c == '"':
                    j = i + 1
                    depth = 0
                    while j < n and not (text[j] == '"' and depth == 0):
                        if text[j] == "{":
                            depth += 1
                        elif text[j] == "}" and depth:
                            depth -= 1
                        j += 1
                    if j >= n:
                        bad(i, "unclosed quoted value for field %r in entry %r" % (fname, key or "?"))
                        i = n
                        value_ok = False
                        break
                    i = j + 1
                    value_ok = True
                else:
                    j = i
                    while j < n and text[j] not in ", " + closer + "\t\r\n":
                        j += 1
                    if j == i:
                        break
                    i = j
                    value_ok = True
                k2 = skip_ws(i)
                if k2 < n and text[k2] == "#":
                    i = skip_ws(k2 + 1)
                    continue
                i = k2
                break
            if not value_ok:
                bad(k, "field %r in entry %r has no value" % (fname, key or "?"))
                if i < n and text[i] == closer:
                    i += 1
                    closed = True
                    break
                if i < n and text[i] == ",":
                    i += 1
        if not closed:
            bad(at, "entry @%s{%s} is not closed" % (etype, key or "?"))
        if key:
            entries.append({"key": key, "type": etype, "line": entry_line, "fields": fields})
            if key in keys:
                issues.append({"code": "BIB_DUPLICATE_KEY", "file": file_rel, "line": entry_line,
                               "message": "duplicate BibTeX key %r (first defined on line %d)" % (key, keys[key])})
            else:
                keys[key] = entry_line
    return {"file": file_rel, "entries": entries, "keys": keys, "issues": issues}
