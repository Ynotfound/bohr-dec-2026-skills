"""Parse a TeX/pdflatex log into structured errors, cascades and warnings.

Handles both the classic "! message" + "l.NN" form and the -file-line-error
form "path:NN: message", keeps a parenthesis file stack, and separates
follow-on errors (cascades) from root causes.
"""
from __future__ import annotations

import re

from latex_io import inside, read_text_meta
from tex_rules import SCHEMA_LOG

WRAP_WIDTH = 79
BS = chr(92)
_LOG_EXTS = ("tex", "sty", "cls", "clo", "def", "cfg", "fd", "ldf", "aux", "toc", "out", "bbl", "ltx", "bib")
_EXT_ALT = "|".join(_LOG_EXTS)
_FILE_LINE_RE = re.compile(r"^(.+?[.](?:" + _EXT_ALT + r")):([0-9]+): (.*)$")
_CTX_LINE_RE = re.compile(r"^l[.]([0-9]+)(?:[ \t](.*))?$")
_PATH_TOKEN_RE = re.compile(r"[^ \t()]+")
_EXT_RE = re.compile(r"[.](?:" + _EXT_ALT + r")$")
_PKG_WARN_RE = re.compile(r"^Package ([^ ]+) Warning: (.*)$")
_FONT_WARN_RE = re.compile(r"^LaTeX Font Warning: (.*)$")
_BOX_RE = re.compile(r"^(Overfull|Underfull) " + re.escape(BS) + r"([hv])box")
_BOX_LINE_RE = re.compile(r"at lines? ([0-9]+)")
_NOBBL_RE = re.compile(r"^No file ([^ ]+[.]bbl)[.]")
_LATEX_WARN_RE = re.compile(r"^LaTeX Warning: (.*)$")
_WARN_PATTERNS = (
    (re.compile(r"^LaTeX Warning: Reference `(.+?)' on page [^ ]+ undefined"), "REF_UNDEFINED", "ref"),
    (re.compile(r"^LaTeX Warning: Citation `(.+?)' on page [^ ]+ undefined"), "CITE_UNDEFINED", "cite"),
    (re.compile(r"^LaTeX Warning: Label `(.+?)' multiply defined"), "LABEL_DUPLICATE", "label"),
    (re.compile(r"^LaTeX Warning: There were undefined references"), "UNDEFINED_REFERENCES", "rerun"),
    (re.compile(r"^LaTeX Warning: There were multiply-defined labels"), "MULTIPLY_DEFINED", "rerun"),
    (re.compile(r"^LaTeX Warning: Label[(]s[)] may have changed"), "RERUN", "rerun"),
)
CASCADE_PREFIXES = (
    "Missing $ inserted", "Missing } inserted", "Extra }", "Paragraph ended before",
    "Emergency stop", "Fatal error occurred", "Missing number, treated as zero",
    "Illegal unit of measure", "Runaway argument", "File ended while scanning", "You can't use",
)
_SKIP_STACK_PREFIXES = ("!", "l.", "See the LaTeX manual", "Type  H <return>")


def unwrap_lines(text):
    """Join physical log lines that TeX hard-wrapped at max_print_line (79)."""
    phys = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out, buf = [], ""
    for line in phys:
        buf += line
        if len(line) == WRAP_WIDTH:
            continue
        out.append(buf)
        buf = ""
    if buf:
        out.append(buf)
    return out


def attribute_file(raw, proj):
    """Map a log path to (project-relative path or raw path, raw path)."""
    if not raw:
        return None, None
    p = str(raw).replace(chr(92), "/").strip()
    while p.startswith("./"):
        p = p[2:]
    if p in proj:
        return p, p
    for f in sorted(proj):
        if p.endswith("/" + f):
            return f, p
    if "/" not in p:
        hits = [f for f in sorted(proj) if f.rsplit("/", 1)[-1] == p]
        if len(hits) == 1:
            return hits[0], p
    return p, p


def _update_stack(line, stack):
    opened = []
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch == "(":
            m = _PATH_TOKEN_RE.match(line, i + 1)
            tok = m.group(0) if m else ""
            if tok and _EXT_RE.search(tok):
                stack.append(tok)
                opened.append(tok)
                i += 1 + len(tok)
                continue
            stack.append(None)
        elif ch == ")":
            if stack:
                stack.pop()
        i += 1
    return opened


def parse_log(text, project_files=None):
    proj = set()
    for f in project_files or []:
        s = str(f).replace("\\", "/")
        while s.startswith("./"):
            s = s[2:]
        if s:
            proj.add(s)
    lines = unwrap_lines(text or "")
    errors, warnings, opened = [], [], []
    stack = []
    pending = None
    last_root = None

    def current_raw():
        for entry in reversed(stack):
            if entry is not None:
                return entry
        return None

    def add_error(message, raw_file, line_no, source):
        nonlocal last_root
        eid = "E%03d" % (len(errors) + 1)
        project_rel, raw = attribute_file(raw_file, proj)
        probe = message[4:] if message.startswith("==> ") else message
        cascade = bool(errors) and probe.startswith(CASCADE_PREFIXES)
        rec = {"id": eid, "message": message.strip(), "file": project_rel, "raw_file": raw,
               "line": line_no, "source": source, "cascade": cascade,
               "cascade_of": last_root if cascade else None, "context": None}
        errors.append(rec)
        if not cascade:
            last_root = eid
        return rec

    def add_warning(code, kind, key, message, file=None, line=None):
        rec = {"id": "W%03d" % (len(warnings) + 1), "code": code, "kind": kind, "key": key,
               "file": file, "line": line, "message": message.strip()[:200]}
        warnings.append(rec)
        return rec

    for line in lines:
        s = line.rstrip()
        if not s:
            continue
        if s.startswith("!"):
            pending = add_error(s[1:].strip(), current_raw(), None, "bang")
            continue
        mctx = _CTX_LINE_RE.match(s)
        if mctx:
            if pending is not None and pending["line"] is None:
                pending["line"] = int(mctx.group(1))
                if mctx.group(2):
                    pending["context"] = mctx.group(2).strip()[:200]
            continue
        if s.startswith("See the LaTeX manual") or s.startswith("Type  H <return>"):
            continue
        mfl = _FILE_LINE_RE.match(s)
        if mfl:
            pending = add_error(mfl.group(3).strip(), mfl.group(1), int(mfl.group(2)), "file-line")
            continue
        matched = False
        for rx, code, kind in _WARN_PATTERNS:
            mw = rx.match(s)
            if mw:
                add_warning(code, kind, mw.group(1) if mw.groups() else None, s, _attribute_only(current_raw(), proj))
                matched = True
                break
        if matched:
            continue
        mp = _PKG_WARN_RE.match(s)
        if mp:
            pkg, msg = mp.group(1), mp.group(2)
            low = msg.lower()
            kind = "rerun" if ("rerun" in low or "has changed" in low) else "package"
            add_warning("PACKAGE_WARNING", kind, pkg, "Package " + pkg + ": " + msg)
            continue
        mfont = _FONT_WARN_RE.match(s)
        if mfont:
            add_warning("FONT_WARNING", "font", None, s)
            continue
        mbox = _BOX_RE.match(s)
        if mbox:
            ml = _BOX_LINE_RE.search(s)
            add_warning("OVERFULL" if mbox.group(1) == "Overfull" else "UNDERFULL", "box", None, s,
                        _attribute_only(current_raw(), proj), int(ml.group(1)) if ml else None)
            continue
        mbbl = _NOBBL_RE.match(s)
        if mbbl:
            add_warning("NO_BBL", "bib", mbbl.group(1),
                        "bibliography file " + mbbl.group(1) + " is missing (run the bibliography step first)")
            continue
        mlw = _LATEX_WARN_RE.match(s)
        if mlw:
            add_warning("LATEX_WARNING", "other", None, s, _attribute_only(current_raw(), proj))
            continue
        if not s.startswith(_SKIP_STACK_PREFIXES):
            opened.extend(_update_stack(s, stack))

    seen = set()
    files = []
    for p in opened:
        q = p.replace(chr(92), "/")
        while q.startswith("./"):
            q = q[2:]
        if q not in seen:
            seen.add(q)
            files.append(q)
    by_code = {}
    for w in warnings:
        by_code[w["code"]] = by_code.get(w["code"], 0) + 1
    root_errors = sum(1 for e in errors if not e["cascade"])
    counts = {"errors": len(errors), "root_errors": root_errors, "cascades": len(errors) - root_errors,
              "warnings": len(warnings)}
    return {"schema": SCHEMA_LOG, "errors": errors, "warnings": warnings, "files_opened": files,
            "counts": counts, "warning_by_code": dict(sorted(by_code.items())),
            "rerun_suggested": any(w["kind"] == "rerun" for w in warnings),
            "bibtex_suggested": any(w["kind"] in ("cite", "bib") for w in warnings),
            "first_error": errors[0]["id"] if errors else None,
            "first_root_cause": next((e["id"] for e in errors if not e["cascade"]), None)}


def _attribute_only(raw, proj):
    return attribute_file(raw, proj)[0]


def correlate_errors(report, root):
    """Attach the matching source line for errors that point into project files."""
    cache = {}
    for e in report.get("errors", []):
        f, ln = e.get("file"), e.get("line")
        if not f or not isinstance(ln, int) or ln < 1:
            continue
        if f not in cache:
            p = inside(root, f)
            if p is None or not p.is_file():
                cache[f] = None
            else:
                try:
                    cache[f] = read_text_meta(p)["text"].split("\n")
                except ValueError:
                    cache[f] = None
        lines = cache[f]
        if lines is not None and 1 <= ln <= len(lines):
            e["line_verified"] = True
            e["source_line"] = lines[ln - 1].strip()[:200]
        else:
            e["line_verified"] = False
            e["source_line"] = None
    return report
