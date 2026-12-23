"""Static LaTeX project audit: discovery, structure, math, tables, refs, bib, template."""
from __future__ import annotations

import posixpath
import re
from pathlib import Path

from latex_io import inside, posix_rel, read_text_meta
from tex_bib import parse_bib
from tex_lex import lex, token_text
from tex_rules import (
    AMP_ENVS, COLSPEC_OPTIONAL_POS, COLSPEC_TWO_ARGS, COMMAND_PACKAGES, ENV_PACKAGES,
    KNOWN_COMMANDS, MATH_ENVS, RAW_ENVS, RULE_CATALOG, SCHEMA_AUDIT, SEVERITY_RANK,
    TABULAR_ENVS, normalize_spec, normalize_title, split_keys,
)

CORE_ENVS = {
    "document", "abstract", "figure", "figure*", "table", "table*", "itemize", "enumerate",
    "description", "center", "flushleft", "flushright", "quote", "quotation", "verse",
    "picture", "minipage", "titlepage", "tabular", "thebibliography", "math", "displaymath",
    "equation", "eqnarray", "list", "trivlist", "sloppypar", "samepage",
}


class IssueSink:
    def __init__(self):
        self.items = []

    def add(self, code, file, line, message, evidence="", fix=None, extra=None):
        severity, category, _summary, _fixable = RULE_CATALOG[code]
        item = {
            "code": code, "severity": severity, "category": category, "file": file or "",
            "line": max(0, int(line or 0)), "message": message, "evidence": evidence or "",
            "fixable": fix is not None, "fix": fix,
        }
        if extra is not None:
            item["detail"] = extra
        self.items.append(item)
        return item


def strip_comments(text):
    return re.sub(r"(?m)(?<!\\)%.*$", "", text)


def _line_text(lines, line):
    if not lines or line <= 0:
        return ""
    idx = min(line, len(lines)) - 1
    return " ".join(lines[idx].split())[:180]


def read_bracket(tokens, i):
    if i >= len(tokens) or tokens[i][0] != "char" or tokens[i][1] != "[":
        return None, i
    brace = 0
    parts = []
    j = i + 1
    while j < len(tokens):
        kind, val = tokens[j][0], tokens[j][1]
        if kind == "lbrace":
            brace += 1
        elif kind == "rbrace":
            brace = max(0, brace - 1)
        elif kind == "char" and brace == 0 and val == "]":
            return "".join(parts), j + 1
        parts.append(token_text(tokens[j]))
        j += 1
    return None, i


def read_group(tokens, i):
    if i >= len(tokens) or tokens[i][0] != "lbrace":
        return None, i
    depth = 0
    parts = []
    j = i
    while j < len(tokens):
        kind, val = tokens[j][0], tokens[j][1]
        if kind == "lbrace":
            depth += 1
            if depth == 1:
                j += 1
                continue
        elif kind == "rbrace":
            depth -= 1
            if depth == 0:
                return "".join(parts), j + 1
        parts.append(token_text(tokens[j]))
        j += 1
    return None, i


def read_args(tokens, i, optional=0, groups=1):
    """Read optional [...] groups then mandatory {...} groups.

    Returns (optionals, mandatories, next_index). Missing groups stop early
    without consuming anything that could not be parsed.
    """
    k = i
    opts = []
    for _ in range(optional):
        text, k2 = read_bracket(tokens, k)
        if text is None:
            break
        opts.append(text)
        k = k2
    texts = []
    for _ in range(groups):
        text, k2 = read_group(tokens, k)
        if text is None:
            return opts, texts, k
        texts.append(text)
        k = k2
    return opts, texts, k


def _skip_inner(spec, i):
    depth = 0
    j = i
    while j < len(spec):
        if spec[j] == "{":
            depth += 1
        elif spec[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return -1


def count_colspec(spec):
    """Count columns in a LaTeX column specification; None if unparseable."""
    total = 0
    i = 0
    n = len(spec)
    while i < n:
        ch = spec[i]
        if ch in "lcrXS":
            total += 1
            i += 1
        elif ch in "pmb":
            if i + 1 < n and spec[i + 1] == "{":
                j = _skip_inner(spec, i + 1)
                if j < 0:
                    return None
                total += 1
                i = j
            else:
                return None
        elif ch == "*":
            if i + 2 < n and spec[i + 1] == "{":
                j = _skip_inner(spec, i + 1)
                if j < 0:
                    return None
                num = spec[i + 2:j - 1].strip()
                if not num.isdigit() or j >= n or spec[j] != "{":
                    return None
                k = _skip_inner(spec, j)
                if k < 0:
                    return None
                sub = count_colspec(spec[j + 1:k - 1])
                if sub is None:
                    return None
                total += int(num) * sub
                i = k
            else:
                return None
        elif ch in "@!><":
            if i + 1 < n and spec[i + 1] == "{":
                j = _skip_inner(spec, i + 1)
                if j < 0:
                    return None
                i = j
            else:
                return None
        elif ch in "| \t":
            i += 1
        else:
            return None
    return total


_DEF_CMD_RE = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand|NewDocumentCommand|"
    r"RenewDocumentCommand|ProvideDocumentCommand|DeclareMathOperator)\*?\s*\{?\s*\\([A-Za-z@]+)")
_DEF_TEX_RE = re.compile(r"\\def\s*\\([A-Za-z@]+)|\\let\s*\\([A-Za-z@]+)")
_DEF_ENV_RE = re.compile(r"\\(?:newenvironment|renewenvironment)\*?\s*\{\s*([^}]+?)\s*\}")
_DEF_THM_RE = re.compile(r"\\newtheorem\*?\s*\{\s*([^}]+?)\s*\}")


def extract_defs(joined_text):
    cmds = set(_DEF_CMD_RE.findall(joined_text))
    for a, b in _DEF_TEX_RE.findall(joined_text):
        if a:
            cmds.add(a)
        if b:
            cmds.add(b)
    envs = set(x.strip() for x in _DEF_ENV_RE.findall(joined_text))
    envs.update(x.strip() for x in _DEF_THM_RE.findall(joined_text))
    return cmds, {e for e in envs if e}


def discover(root, main=None):
    root = Path(root)
    if root.is_file():
        main = main or root.name
        root = root.parent
    if not root.is_dir():
        raise ValueError("project path is not a directory: " + root.name)
    files = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if any(part.startswith(".") for part in rel.split("/")):
            continue
        files.append(rel)
    files.sort()
    tex_files = [f for f in files if f.endswith(".tex")]
    candidates = []
    for rel in tex_files:
        try:
            meta = read_text_meta(root / rel)
        except ValueError:
            continue
        if re.search(r"\\documentclass(?![A-Za-z@])", strip_comments(meta["text"])):
            candidates.append(rel)
    chosen = None
    notes = []
    if main:
        main = str(main).replace("\\", "/")
        while main.startswith("./"):
            main = main[2:]
        if not (root / main).is_file():
            raise ValueError("main file not found in project: " + main)
        chosen = main
    elif len(candidates) == 1:
        chosen = candidates[0]
    elif candidates:
        ordered = sorted(candidates, key=lambda r: (r.count("/"), len(r), r))
        chosen = ordered[0]
        notes.append(("MULTIPLE_MAIN", f"{len(candidates)} candidate main files; using {chosen}"))
    return {"root": root, "files": files, "tex_files": tex_files, "candidates": candidates,
            "main": chosen, "notes": notes}


def resolve_rel(root, target, base_rel, exts=("",)):
    target = str(target or "").strip().strip('"').replace("\\", "/")
    if not target:
        return None
    root = Path(root)
    bases = [""]
    base_dir = posixpath.dirname(str(base_rel or ""))
    if base_dir:
        bases.append(base_dir)
    for base in bases:
        for ext in exts:
            cand = target if target.endswith(ext) and ext else target + ext
            rel = posixpath.normpath(posixpath.join(base, cand) if base else cand)
            if rel == ".." or rel.startswith("../") or rel.startswith("/"):
                continue
            p = inside(root, rel)
            if p is not None and p.is_file():
                try:
                    return posix_rel(p, root)
                except ValueError:
                    continue
    return None


_ENGINE_RE = re.compile(r"(?im)^\s*%\s*!T(?:e)?X\s+(?:TS-)?(?:program|encoding)\s*=\s*([^\s%]+)")


def engine_hint(text):
    found = _ENGINE_RE.findall(text or "")
    for value in found:
        low = value.strip().lower()
        if low in ("pdflatex", "xelatex", "lualatex", "latex"):
            return low
    return None


_HARD_REF_RE = re.compile(
    r"(?<![A-Za-z\\])(Fig(?:ure)?\.?|Table|Tab\.?|Eq(?:uation)?\.?|Section|Sec\.?|Sect\.?)"
    r"\s*~?\s*\(?\d+(?:\.\d+)*\)?")


def find_hardcoded_refs(text):
    cleaned = strip_comments(text)
    cleaned = re.sub(r"(?<!\\)\$[^$\n]*\$", lambda m: " " * len(m.group(0)), cleaned)
    cleaned = re.sub(r"\\begin\{(equation\*?|align\*?|gather\*?|displaymath)\}(.*?)\\end\{\1\}",
                     lambda m: m.group(0)[:0] + re.sub(r"[^\n]", " ", m.group(0)), cleaned, flags=re.S)
    out = []
    for m in _HARD_REF_RE.finditer(cleaned):
        line = cleaned.count("\n", 0, m.start()) + 1
        out.append((line, m.group(0).strip()))
    return out

CITE_CMDS = {
    "cite", "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear", "citeyearpar",
    "Citep", "Citet", "nocite", "parencite", "textcite", "autocite", "footcite", "fullcite",
    "smartcite", "cites", "parencites", "textcites", "autocites", "footcites",
}
REF_CMDS = {
    "ref", "pageref", "eqref", "autoref", "nameref", "cref", "Cref", "cpageref", "Cpageref",
    "labelcref", "vref", "Vref", "namecref",
}
RANGE_REF_CMDS = {"crefrange", "Crefrange", "cpagerefrange", "Cpagerefrange"}
SECTION_CMDS = {"part", "chapter", "section", "subsection", "subsubsection", "paragraph"}
DEFNAME_CMDS = {
    "newcommand", "renewcommand", "providecommand", "DeclareRobustCommand", "NewDocumentCommand",
    "RenewDocumentCommand", "ProvideDocumentCommand", "DeclareMathOperator",
}
DEFENV_CMDS = {"newenvironment", "renewenvironment", "newtheorem"}
SPACING_CMDS = {
    " ", ",", ";", ":", "!", "quad", "qquad", "left", "right", "displaystyle",
    "textstyle", "scriptstyle", "scriptscriptstyle", "limits", "nolimits", "big", "Big",
    "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr", "biggl", "biggr", "Biggl", "Biggr",
    "middle",
}
ARG_SKIP = {
    "hypersetup": (0, 1), "DeclareGraphicsExtensions": (0, 1), "geometry": (0, 1),
    "newgeometry": (0, 1), "pgfplotsset": (0, 1), "tikzset": (0, 1), "usetikzlibrary": (0, 1),
    "sisetup": (0, 1), "lstset": (0, 1), "setmainfont": (0, 1), "setsansfont": (0, 1),
    "setmonofont": (0, 1), "captionsetup": (1, 1), "color": (0, 1), "pagecolor": (0, 1),
    "definecolor": (0, 3), "textcolor": (0, 1), "colorbox": (0, 1), "fcolorbox": (0, 2),
    "newcolumntype": (0, 2), "setlength": (0, 2), "addtolength": (0, 2), "newlength": (0, 1),
    "setcounter": (0, 2), "addtocounter": (0, 2), "title": (1, 1), "author": (0, 1),
    "date": (0, 1),
}


def audit_project(root, main=None, spec=None):
    sink = IssueSink()
    root = Path(root)
    spec_norm = {}
    if spec is not None:
        try:
            spec_norm = normalize_spec(spec)
        except ValueError as exc:
            sink.add("TEMPLATE_INVALID", "", 0, str(exc))
    main = main or spec_norm.get("main")
    disc = discover(root, main)
    root = disc["root"]
    files = disc["files"]
    file_set = set(files)
    if not disc["main"]:
        sink.add("MAIN_NOT_FOUND", "", 1, "no .tex file with " + chr(92) + "documentclass was found")
        return _finish(sink, disc, {"files_scanned": []}, [], 0, spec_norm)
    for code, msg in disc["notes"]:
        sink.add(code, disc["main"] or "", 1, msg)
    main_rel = disc["main"]
    metas = {}
    lex_cache = {}

    def get_meta(rel):
        if rel not in metas:
            try:
                metas[rel] = read_text_meta(root / rel)
            except ValueError as exc:
                metas[rel] = None
                sink.add("SOURCE_NOT_UTF8", rel, 0, str(exc))
        return metas[rel]

    def get_tokens(rel):
        if rel not in lex_cache:
            meta = get_meta(rel)
            if meta is None:
                lex_cache[rel] = None
            else:
                info = lex(meta["text"], rel)
                lex_cache[rel] = info
                lines = meta["text"].split("\n")
                for raw in info["issues"]:
                    sink.add(raw["code"], rel, raw["line"], raw["message"],
                             _line_text(lines, raw["line"]))
        return lex_cache[rel]

    if get_tokens(main_rel) is None:
        return _finish(sink, disc, {"main": main_rel}, [], 0, spec_norm)

    order = []
    seen = set()
    in_stack = set()
    input_records = []
    directives_cache = {}

    def directives(rel):
        if rel in directives_cache:
            return directives_cache[rel]
        out = []
        info = get_tokens(rel)
        if info:
            toks = info["tokens"]
            i2 = 0
            while i2 < len(toks):
                kind, val, ln, off = toks[i2]
                if kind == "cmd" and val in ("input", "include", "subfile"):
                    opts, groups, k2 = read_args(toks, i2 + 1, 0, 1)
                    if groups:
                        out.append((ln, groups[0].strip()))
                        i2 = k2
                        continue
                i2 += 1
        directives_cache[rel] = out
        return out

    def walk(rel):
        if rel in seen:
            return
        seen.add(rel)
        in_stack.add(rel)
        order.append(rel)
        for ln, target in directives(rel):
            resolved = resolve_rel(root, target, rel, ("", ".tex"))
            rec = {"source": rel, "line": ln, "target": target, "resolved": resolved, "cycle": False}
            input_records.append(rec)
            if resolved is not None and resolved in file_set and resolved.endswith(".tex"):
                if resolved in in_stack:
                    rec["cycle"] = True
                else:
                    walk(resolved)
        in_stack.discard(rel)

    walk(main_rel)

    defined_cmds, defined_envs = set(), set()
    for rel in order:
        info = get_tokens(rel)
        if info:
            joined = " ".join(token_text(t) for t in info["tokens"])
            cset, eset = extract_defs(joined)
            defined_cmds |= cset
            defined_envs |= eset

    packages = []
    docclass = None
    labels = []
    refs = []
    cites = []
    sections = []
    env_uses = []
    usage = []
    graphics = []
    graphics_dirs = []
    bib_targets = []
    bibitems = set()
    seen_cmds = set()
    begin_doc = None
    end_doc = None
    ended = False
    env_stack = []
    brace_stack = []
    math_stack = []
    levels = []
    frames = []
    token_count = 0
    lines_cache = {}

    def lines_of(rel):
        if rel not in lines_cache:
            meta = get_meta(rel)
            lines_cache[rel] = meta["text"].split("\n") if meta else []
        return lines_cache[rel]

    def in_math():
        return bool(math_stack)

    def sync_levels():
        if math_stack and not levels:
            levels.append({"sub": False, "sup": False, "await": None})
        elif not math_stack and levels:
            levels.clear()

    def math_push(kind, rel, ln):
        math_stack.append({"kind": kind, "file": rel, "line": ln})
        sync_levels()

    def math_pop(entry):
        for k in range(len(math_stack) - 1, -1, -1):
            if math_stack[k] is entry:
                del math_stack[k]
                break
        sync_levels()

    def script_token(tok_val, rel, ln):
        lvl = levels[-1]
        key = "sub" if tok_val == "_" else "sup"
        if lvl[key] or (lvl["await"] is not None and lvl["await"] != tok_val):
            sink.add("DOUBLE_SCRIPT", rel, ln,
                     "double subscript/superscript near %r; wrap the first atom in braces" % tok_val,
                     _line_text(lines_of(rel), ln))
            lvl[key] = True
            lvl["await"] = tok_val
            return
        lvl[key] = True
        lvl["await"] = tok_val

    def math_other():
        if not levels:
            return
        lvl = levels[-1]
        if lvl["await"] is not None:
            lvl["await"] = None
        else:
            lvl["sub"] = False
            lvl["sup"] = False

    def math_open_brace():
        if levels:
            lvl = levels[-1]
            if lvl["await"] is not None:
                lvl["await"] = None
            else:
                lvl["sub"] = False
                lvl["sup"] = False
        levels.append({"sub": False, "sup": False, "await": None})

    def math_close_brace():
        if len(levels) > 1:
            levels.pop()

    def open_frame(env, rel, ln, ncols):
        frame = {"env": env, "file": rel, "line": ln, "ncols": ncols, "row_cells": 0,
                 "row_has": False, "row_line": 0, "multicol_extra": 0}
        frames.append(frame)
        return frame

    def frame_content(frame, ln):
        if not frame["row_has"]:
            frame["row_has"] = True
            frame["row_line"] = ln

    def finalize_row(frame):
        if not frame["row_has"]:
            return
        cols = frame["row_cells"] + 1 + frame["multicol_extra"]
        if frame["ncols"] is not None and cols > frame["ncols"]:
            sink.add("TABULAR_TOO_MANY_COLS", frame["file"], frame["row_line"],
                     "row has %d cells but the column spec allows %d" % (cols, frame["ncols"]),
                     _line_text(lines_of(frame["file"]), frame["row_line"]))
        frame["row_cells"] = 0
        frame["row_has"] = False
        frame["multicol_extra"] = 0
        frame["row_line"] = 0

    def close_env(entry):
        frame = entry.get("frame")
        if frame is not None:
            finalize_row(frame)
            for k in range(len(frames) - 1, -1, -1):
                if frames[k] is frame:
                    del frames[k]
                    break
        m = entry.get("math")
        if m is not None:
            math_pop(m)

    BS = chr(92)
    for rel in order:
        ended = False
        info = get_tokens(rel)
        if not info:
            continue
        toks = info["tokens"]
        lines = lines_of(rel)
        ni = len(toks)
        i = 0
        while i < ni:
            if ended:
                break
            kind, val, ln, off = toks[i]
            token_count += 1
            if kind == "begin":
                env = val
                env_uses.append({"env": env, "file": rel, "line": ln})
                k = i + 1
                ncols = None
                if env in TABULAR_ENVS:
                    optional = 1 if env in COLSPEC_OPTIONAL_POS else 0
                    ngroup = 2 if env in COLSPEC_TWO_ARGS else 1
                    opts, args, k2 = read_args(toks, k, optional, ngroup)
                    if len(args) == ngroup:
                        ncols = count_colspec(args[-1])
                        k = k2
                entry = {"env": env, "file": rel, "line": ln, "frame": None, "math": None}
                if env in TABULAR_ENVS or env in AMP_ENVS:
                    entry["frame"] = open_frame(env, rel, ln, ncols if env in TABULAR_ENVS else None)
                if env in MATH_ENVS:
                    m = {"kind": "env", "file": rel, "line": ln, "env": env}
                    entry["math"] = m
                    math_stack.append(m)
                    sync_levels()
                env_stack.append(entry)
                if env == "document" and begin_doc is None:
                    begin_doc = (rel, ln)
                i = k
                continue
            if kind == "end":
                env = val
                if not env_stack:
                    sink.add("ENV_UNMATCHED_END", rel, ln,
                             BS + "end{" + env + "} has no matching " + BS + "begin{" + env + "}",
                             _line_text(lines, ln))
                    i += 1
                    continue
                if env_stack[-1]["env"] != env:
                    idx = None
                    for k2 in range(len(env_stack) - 2, -1, -1):
                        if env_stack[k2]["env"] == env:
                            idx = k2
                            break
                    if idx is None:
                        top = env_stack[-1]
                        sink.add("ENV_UNMATCHED_END", rel, ln,
                                 BS + "end{" + env + "} has no matching " + BS + "begin{" + env
                                 + "}; open environment: " + top["env"] + " (line %d)" % top["line"],
                                 _line_text(lines, ln))
                        i += 1
                        continue
                    while len(env_stack) > idx + 1:
                        inner = env_stack.pop()
                        sink.add("ENV_UNCLOSED", inner["file"], inner["line"],
                                 "environment %r opened here is still open at " + BS + "end{" + env
                                 + "} (%s:%d)" % (rel, ln),
                                 _line_text(lines_of(inner["file"]), inner["line"]))
                        close_env(inner)
                entry = env_stack.pop()
                close_env(entry)
                if env == "document":
                    end_doc = (rel, ln)
                    if not any(e["env"] == "document" for e in env_stack):
                        ended = True
                        if i + 1 < ni:
                            t2 = toks[i + 1]
                            sink.add("CONTENT_AFTER_END_DOCUMENT", rel, t2[2],
                                     "tokens after " + BS + "end{document} are ignored by TeX",
                                     _line_text(lines, t2[2]))
                i += 1
                continue
            if kind == "lbrace":
                brace_stack.append((rel, ln))
                if in_math():
                    math_open_brace()
                elif frames:
                    frame_content(frames[-1], ln)
                i += 1
                continue
            if kind == "rbrace":
                if brace_stack:
                    brace_stack.pop()
                else:
                    sink.add("BRACE_EXTRA_RBRACE", rel, ln, "extra closing brace '}'", _line_text(lines, ln))
                if in_math():
                    math_close_brace()
                elif frames:
                    frame_content(frames[-1], ln)
                i += 1
                continue
            if kind == "char":
                if val == "$":
                    if (i + 1 < ni and toks[i + 1][0] == "char" and toks[i + 1][1] == "$"
                            and toks[i + 1][3] == off + 1):
                        if math_stack and math_stack[-1]["kind"] == "ddollar":
                            math_pop(math_stack[-1])
                        elif not math_stack:
                            math_push("ddollar", rel, ln)
                            sink.add("DISPLAY_DOLLAR", rel, ln, "$$...$$ display math; prefer " + BS + "[..." + BS + "]",
                                     _line_text(lines, ln))
                        else:
                            sink.add("MATH_DELIM_MISMATCH", rel, ln,
                                     "$$ used while another math context is already open", _line_text(lines, ln))
                        i += 2
                        continue
                    if math_stack and math_stack[-1]["kind"] == "dollar":
                        math_pop(math_stack[-1])
                    elif not math_stack:
                        math_push("dollar", rel, ln)
                    else:
                        m = math_stack[-1]
                        sink.add("MATH_DELIM_MISMATCH", rel, ln,
                                 "$ used inside an already open math context (" + m["kind"] + " from %s:%d)"
                                 % (m["file"], m["line"]), _line_text(lines, ln))
                    i += 1
                    continue
                if val in ("_", "^"):
                    if in_math():
                        script_token(val, rel, ln)
                    else:
                        sink.add("TEXT_SPECIAL_CHAR", rel, ln,
                                 "raw %r in text mode triggers 'Missing $ inserted'; escape it or use math mode" % val,
                                 _line_text(lines, ln),
                                 fix={"rule": "escape_text_special", "file": rel, "line": ln,
                                      "char": val, "offset": off})
                    if frames:
                        frame_content(frames[-1], ln)
                    i += 1
                    continue
                if val == "&":
                    if frames:
                        frames[-1]["row_cells"] += 1
                        frame_content(frames[-1], ln)
                    else:
                        sink.add("ALIGN_TAB_OUTSIDE", rel, ln,
                                 "alignment tab & outside any alignment/tabular environment", _line_text(lines, ln),
                                 fix={"rule": "escape_alignment_tab", "file": rel, "line": ln, "offset": off})
                    i += 1
                    continue
                if in_math():
                    math_other()
                if frames:
                    frame_content(frames[-1], ln)
                i += 1
                continue
            # kind == "cmd"
            name = val
            if name in ("\\", "tabularnewline"):
                if frames:
                    finalize_row(frames[-1])
                i += 1
                continue
            if name == "(":
                if math_stack:
                    sink.add("MATH_DELIM_MISMATCH", rel, ln,
                             BS + "( used inside an already open math context", _line_text(lines, ln))
                else:
                    math_push("paren", rel, ln)
                i += 1
                continue
            if name == ")":
                if math_stack and math_stack[-1]["kind"] == "paren":
                    math_pop(math_stack[-1])
                else:
                    sink.add("MATH_DELIM_MISMATCH", rel, ln, BS + ") without matching " + BS + "(",
                             _line_text(lines, ln))
                i += 1
                continue
            if name == "[":
                if math_stack:
                    sink.add("MATH_DELIM_MISMATCH", rel, ln,
                             BS + "[ used inside an already open math context", _line_text(lines, ln))
                else:
                    math_push("bracket", rel, ln)
                i += 1
                continue
            if name == "]":
                if math_stack and math_stack[-1]["kind"] == "bracket":
                    math_pop(math_stack[-1])
                else:
                    sink.add("MATH_DELIM_MISMATCH", rel, ln, BS + "] without matching " + BS + "[",
                             _line_text(lines, ln))
                i += 1
                continue
            if len(name) == 1:
                if in_math() and name not in SPACING_CMDS:
                    math_other()
                if frames:
                    frame_content(frames[-1], ln)
                i += 1
                continue
            seen_cmds.add(name)
            if in_math() and name not in SPACING_CMDS:
                math_other()
            if name == "multicolumn":
                if frames:
                    _, groups, _ = read_args(toks, i + 1, 0, 1)
                    if groups and groups[0].strip().isdigit():
                        extra = int(groups[0].strip()) - 1
                        if extra > 0:
                            frames[-1]["multicol_extra"] += extra
                        frame_content(frames[-1], ln)
                i += 1
                continue
            if name in DEFNAME_CMDS:
                k = i + 1
                if k < ni and toks[k][0] == "char" and toks[k][1] == "*":
                    k += 1
                _, groups, k2 = read_args(toks, k, 0, 1)
                i = k2 if groups else i + 1
                continue
            if name in DEFENV_CMDS:
                k = i + 1
                if k < ni and toks[k][0] == "char" and toks[k][1] == "*":
                    k += 1
                _, groups, k2 = read_args(toks, k, 0, 1)
                i = k2 if groups else i + 1
                continue
            if name in SECTION_CMDS:
                k = i + 1
                if k < ni and toks[k][0] == "char" and toks[k][1] == "*":
                    k += 1
                opts, groups, k2 = read_args(toks, k, 1, 1)
                if groups:
                    sections.append({"title": groups[0], "norm": normalize_title(groups[0]),
                                     "file": rel, "line": ln, "cmd": name})
                    i = k2
                    continue
                i += 1
                continue
            if name in ("usepackage", "RequirePackage"):
                opts, groups, k2 = read_args(toks, i + 1, 1, 1)
                if groups:
                    opt_text = opts[0].strip() if opts else ""
                    for pkg in split_keys(groups[0]):
                        packages.append({"name": pkg, "options": opt_text, "file": rel, "line": ln})
                    i = k2
                    continue
                i += 1
                continue
            if name == "documentclass":
                opts, groups, k2 = read_args(toks, i + 1, 1, 1)
                if groups:
                    if docclass is None:
                        docclass = {"name": groups[0].strip(), "options": opts[0].strip() if opts else "",
                                    "file": rel, "line": ln}
                    i = k2
                    continue
                i += 1
                continue
            if name == "label":
                _, groups, k2 = read_args(toks, i + 1, 0, 1)
                if groups:
                    labels.append({"key": groups[0].strip(), "file": rel, "line": ln})
                    i = k2
                    continue
                i += 1
                continue
            if name in REF_CMDS:
                _, groups, k2 = read_args(toks, i + 1, 0, 1)
                if groups:
                    refs.append({"cmd": name, "key": groups[0].strip(), "file": rel, "line": ln})
                    i = k2
                    continue
                i += 1
                continue
            if name in RANGE_REF_CMDS:
                _, groups, k2 = read_args(toks, i + 1, 0, 2)
                for key in groups:
                    refs.append({"cmd": name, "key": key.strip(), "file": rel, "line": ln})
                i = k2 if groups else i + 1
                continue
            if name in CITE_CMDS:
                opts, groups, k2 = read_args(toks, i + 1, 2, 1)
                if groups:
                    for key in split_keys(groups[0]):
                        cites.append({"cmd": name, "key": key, "file": rel, "line": ln})
                    i = k2
                    continue
                i += 1
                continue
            if name == "bibitem":
                opts, groups, k2 = read_args(toks, i + 1, 1, 1)
                if groups:
                    bibitems.add(groups[0].strip())
                    i = k2
                    continue
                i += 1
                continue
            if name in ("input", "include", "subfile"):
                opts, groups, k2 = read_args(toks, i + 1, 0, 1)
                i = k2 if groups else i + 1
                continue
            if name in ("bibliography", "addbibresource", "bibliographystyle"):
                opts, groups, k2 = read_args(toks, i + 1, 1 if name == "addbibresource" else 0, 1)
                if groups:
                    if name == "bibliography":
                        for target in split_keys(groups[0]):
                            bib_targets.append({"target": target, "cmd": name, "file": rel, "line": ln})
                    elif name == "addbibresource":
                        bib_targets.append({"target": groups[0].strip(), "cmd": name, "file": rel, "line": ln})
                    i = k2
                    continue
                i += 1
                continue
            if name == "includegraphics":
                opts, groups, k2 = read_args(toks, i + 1, 1, 1)
                if groups:
                    graphics.append({"target": groups[0].strip(), "file": rel, "line": ln})
                    i = k2
                    continue
                i += 1
                continue
            if name == "graphicspath":
                opts, groups, k2 = read_args(toks, i + 1, 0, 1)
                if groups:
                    for d in re.findall(r"\{([^{}]*)\}", groups[0]):
                        d = d.strip().replace(chr(92), "/")
                        if d:
                            graphics_dirs.append(d)
                    i = k2
                    continue
                i += 1
                continue
            if name == "href":
                opts, groups, k2 = read_args(toks, i + 1, 0, 1)
                i = k2 if groups else i + 1
                continue
            if name in ("url", "nolinkurl", "verb", "lstinline"):
                i += 1
                continue
            if name in ARG_SKIP:
                optional, ngroup = ARG_SKIP[name]
                opts, groups, k2 = read_args(toks, i + 1, optional, ngroup)
                i = k2 if groups else i + 1
                continue
            usage.append({"cmd": name, "file": rel, "line": ln, "math": in_math()})
            if frames and name not in ("toprule", "midrule", "bottomrule", "hline", "cline", "cmidrule",
                                       "addlinespace", "morecmidrules", "specialrule", "noalign"):
                frame_content(frames[-1], ln)
            i += 1
            continue

    # ---------------- post-pass checks ----------------
    main_lines = lines_of(main_rel)
    if begin_doc is None:
        sink.add("MISSING_BEGIN_DOCUMENT", main_rel, 1,
                 BS + "begin{document} is missing from the main file", _line_text(main_lines, 1))
    for entry in env_stack:
        if entry["env"] == "document":
            sink.add("MISSING_END_DOCUMENT", main_rel, len(main_lines),
                     BS + "end{document} is missing; TeX reports a group or file that ended inside document",
                     _line_text(main_lines, len(main_lines)),
                     fix={"rule": "append_end_document", "file": entry["file"]})
        else:
            sink.add("ENV_UNCLOSED", entry["file"], entry["line"],
                     "environment %r opened here is never closed" % entry["env"],
                     _line_text(lines_of(entry["file"]), entry["line"]))
    for frel, fln in brace_stack:
        sink.add("BRACE_UNCLOSED", frel, fln, "opening brace '{' is never closed",
                 _line_text(lines_of(frel), fln))
    for m in math_stack:
        if m["kind"] in ("dollar", "ddollar"):
            sink.add("MATH_DOLLAR_ODD", m["file"], m["line"], "math delimiter $ is never closed",
                     _line_text(lines_of(m["file"]), m["line"]))
        else:
            sink.add("MATH_DELIM_UNCLOSED", m["file"], m["line"],
                     "math delimiter " + BS + ("(" if m["kind"] == "paren" else "[") + " is never closed",
                     _line_text(lines_of(m["file"]), m["line"]))
    if docclass is None:
        sink.add("MISSING_DOCUMENTCLASS", main_rel, 1,
                 BS + "documentclass is missing from the main file", _line_text(main_lines, 1))

    for rec in input_records:
        if rec["cycle"]:
            sink.add("INPUT_CYCLE", rec["source"], rec["line"], "cyclic include of %r" % rec["target"],
                     _line_text(lines_of(rec["source"]), rec["line"]))
        elif rec["resolved"] is None or rec["resolved"] not in file_set:
            sink.add("FILE_MISSING", rec["source"], rec["line"],
                     "included file %r was not found in the project" % rec["target"],
                     _line_text(lines_of(rec["source"]), rec["line"]))
    order_set = set(order)
    for rel in disc["tex_files"]:
        if rel not in order_set:
            sink.add("UNREACHABLE_TEX", rel, 1,
                     "this .tex file is not reachable from the main file and was not scanned",
                     _line_text(lines_of(rel), 1))

    for g in graphics:
        found = None
        for base in graphics_dirs + [""]:
            joined = (base.rstrip("/") + "/" + g["target"]) if base else g["target"]
            found = resolve_rel(root, joined, g["file"], ("", ".pdf", ".png", ".jpg", ".jpeg", ".eps"))
            if found:
                break
        if not found:
            sink.add("GRAPHICS_MISSING", g["file"], g["line"],
                     "includegraphics target %r was not found (tried root, graphicspath, .pdf/.png/.jpg/.jpeg/.eps)"
                     % g["target"], _line_text(lines_of(g["file"]), g["line"]))

    bib_entry_keys = {}
    bib_entries = []
    seen_bib = set()
    for b in bib_targets:
        resolved = resolve_rel(root, b["target"], b["file"], ("", ".bib"))
        if resolved is None or resolved not in file_set:
            sink.add("BIB_MISSING", b["file"], b["line"],
                     "bibliography database %r was not found" % b["target"],
                     _line_text(lines_of(b["file"]), b["line"]))
            continue
        if resolved in seen_bib:
            continue
        seen_bib.add(resolved)
        meta = get_meta(resolved)
        if meta is None:
            continue
        parsed = parse_bib(meta["text"], resolved)
        blines = meta["text"].split("\n")
        for raw in parsed["issues"]:
            sink.add(raw["code"], resolved, raw["line"], raw["message"], _line_text(blines, raw["line"]))
        for ent in parsed["entries"]:
            bib_entries.append({"key": ent["key"], "type": ent["type"], "file": resolved, "line": ent["line"]})
            bib_entry_keys.setdefault(ent["key"], {"file": resolved, "line": ent["line"]})

    loaded_set = set(p["name"] for p in packages)
    queue = [p["name"] for p in packages if p["name"]]
    if docclass and docclass["name"]:
        queue.append(docclass["name"])
    tried = set()
    steps = 0
    while queue and steps < 80:
        steps += 1
        nm = queue.pop(0)
        if nm in tried:
            continue
        tried.add(nm)
        for ext in (".sty", ".cls"):
            local = None
            for cand in (nm + ext, posixpath.join(posixpath.dirname(main_rel), nm + ext)):
                cand = posixpath.normpath(cand)
                if cand in file_set:
                    local = cand
                    break
            if local is None:
                continue
            meta = get_meta(local)
            if meta is None:
                continue
            joined = " ".join(token_text(t) for t in lex(meta["text"], local)["tokens"])
            cset, eset = extract_defs(joined)
            defined_cmds |= cset
            defined_envs |= eset
            for req in re.findall(r"\\RequirePackage(?:\[[^\]]*\])?\{([^}]*)\}", strip_comments(meta["text"])):
                for pkg in split_keys(req):
                    if pkg not in loaded_set:
                        loaded_set.add(pkg)
                        queue.append(pkg)

    first_pkg = {}
    pkg_pos = {}
    for pos, p in enumerate(packages):
        nm = p["name"]
        if nm not in first_pkg:
            first_pkg[nm] = p
            pkg_pos[nm] = pos
            continue
        fst = first_pkg[nm]
        if p["options"].strip() == "" or p["options"].strip() == fst["options"].strip():
            sink.add("PKG_DUPLICATE", p["file"], p["line"],
                     "package %r is loaded again with compatible options" % nm,
                     _line_text(lines_of(p["file"]), p["line"]),
                     fix={"rule": "remove_duplicate_package", "package": nm, "file": p["file"], "line": p["line"]})
        else:
            sink.add("PKG_OPTION_CLASH", p["file"], p["line"],
                     "package %r is loaded again with different options (%r vs %r)"
                     % (nm, fst["options"], p["options"]), _line_text(lines_of(p["file"]), p["line"]))
    if "cleveref" in first_pkg and "hyperref" in first_pkg and pkg_pos["cleveref"] < pkg_pos["hyperref"]:
        cref = first_pkg["cleveref"]
        sink.add("PKG_ORDER_CLEVEREF", cref["file"], cref["line"],
                 "cleveref must be loaded after hyperref (cleveref on line %d, hyperref on line %d)"
                 % (cref["line"], first_pkg["hyperref"]["line"]),
                 _line_text(lines_of(cref["file"]), cref["line"]),
                 fix={"rule": "move_after_hyperref", "package": "cleveref", "file": cref["file"], "line": cref["line"]})

    missing_cmd = {}
    unknown_cmd = {}
    for u in usage:
        cmd = u["cmd"]
        if cmd in defined_cmds:
            continue
        if cmd in COMMAND_PACKAGES:
            accept = COMMAND_PACKAGES[cmd]
            if any(a in loaded_set for a in accept):
                continue
            rec = missing_cmd.setdefault(cmd, {"accept": accept, "locs": []})
            rec["locs"].append((u["file"], u["line"]))
        elif cmd in KNOWN_COMMANDS:
            continue
        else:
            rec = unknown_cmd.setdefault(cmd, {"locs": []})
            rec["locs"].append((u["file"], u["line"]))
    for cmd in sorted(missing_cmd):
        rec = missing_cmd[cmd]
        f0, l0 = rec["locs"][0]
        pkg = rec["accept"][0]
        sink.add("PKG_MISSING_FOR_CMD", f0, l0,
                 BS + cmd + " is provided by package " + pkg + " which is not loaded (used %d time(s))" % len(rec["locs"]),
                 _line_text(lines_of(f0), l0),
                 fix={"rule": "add_package", "package": pkg, "provides": cmd},
                 extra={"cmd": cmd, "package": pkg, "occurrences": ["%s:%d" % x for x in rec["locs"][:20]]})
    for cmd in sorted(unknown_cmd):
        rec = unknown_cmd[cmd]
        f0, l0 = rec["locs"][0]
        sink.add("CMD_UNKNOWN", f0, l0,
                 BS + cmd + " is not in the built-in table; it may come from a template class or an unlisted package, or be a typo (used %d time(s))" % len(rec["locs"]),
                 _line_text(lines_of(f0), l0), extra={"cmd": cmd})

    missing_env = {}
    unknown_env = {}
    seen_env_names = set()
    for e in env_uses:
        env = e["env"]
        seen_env_names.add(env)
        if env in defined_envs or env in CORE_ENVS or env in RAW_ENVS:
            continue
        if env in ENV_PACKAGES:
            accept = ENV_PACKAGES[env]
            if any(a in loaded_set for a in accept):
                continue
            rec = missing_env.setdefault(env, {"accept": accept, "locs": []})
            rec["locs"].append((e["file"], e["line"]))
        else:
            rec = unknown_env.setdefault(env, {"locs": []})
            rec["locs"].append((e["file"], e["line"]))
    for env in sorted(missing_env):
        rec = missing_env[env]
        f0, l0 = rec["locs"][0]
        pkg = rec["accept"][0]
        sink.add("ENV_NEEDS_PKG", f0, l0,
                 "environment " + env + " is provided by package " + pkg + " which is not loaded",
                 _line_text(lines_of(f0), l0),
                 fix={"rule": "add_package", "package": pkg, "provides": env},
                 extra={"env": env, "package": pkg})
    for env in sorted(unknown_env):
        rec = unknown_env[env]
        f0, l0 = rec["locs"][0]
        sink.add("PKG_UNKNOWN_FOR_ENV", f0, l0,
                 "environment " + env + " is not in the built-in table; it may come from the class/template or an unlisted package",
                 _line_text(lines_of(f0), l0), extra={"env": env})

    label_map = {}
    for lab in labels:
        label_map.setdefault(lab["key"], []).append(lab)
    for key in sorted(label_map):
        locs = label_map[key]
        if len(locs) > 1:
            f0, l0 = locs[1]["file"], locs[1]["line"]
            sink.add("LABEL_DUPLICATE", f0, l0,
                     "label %r is defined %d times (%s)"
                     % (key, len(locs), ", ".join("%s:%d" % (x["file"], x["line"]) for x in locs[:8])),
                     _line_text(lines_of(f0), l0), extra={"key": key})
    ref_keys = set()
    undef_refs = {}
    for r in refs:
        key = r["key"]
        if not key or "#" in key:
            continue
        ref_keys.add(key)
        if key not in label_map:
            undef_refs.setdefault(key, []).append((r["file"], r["line"], r["cmd"]))
    for key in sorted(undef_refs):
        locs = undef_refs[key]
        f0, l0 = locs[0][0], locs[0][1]
        sink.add("REF_UNDEFINED", f0, l0,
                 "reference to undefined label %r via " % key + BS + locs[0][2] + " (used %d time(s))" % len(locs),
                 _line_text(lines_of(f0), l0), extra={"key": key})
    for key in sorted(label_map):
        if key not in ref_keys:
            first = label_map[key][0]
            sink.add("LABEL_UNUSED", first["file"], first["line"], "label %r is never referenced" % key,
                     _line_text(lines_of(first["file"]), first["line"]), extra={"key": key})

    star_cite = any(c["key"] == "*" for c in cites)
    cited_keys = set()
    undef_cites = {}
    for c in cites:
        key = c["key"]
        if not key or key == "*" or "#" in key:
            continue
        cited_keys.add(key)
        if key not in bib_entry_keys and key not in bibitems:
            undef_cites.setdefault(key, []).append((c["file"], c["line"], c["cmd"]))
    for key in sorted(undef_cites):
        locs = undef_cites[key]
        f0, l0 = locs[0][0], locs[0][1]
        sink.add("CITE_UNDEFINED", f0, l0,
                 "citation key %r is not present in any bibliography source or bibitem (used %d time(s))" % (key, len(locs)),
                 _line_text(lines_of(f0), l0), extra={"key": key})
    has_bib_source = bool(bib_targets) or bool(bibitems) or bool(bib_entries)
    if cites and not has_bib_source:
        c0 = cites[0]
        sink.add("NO_BIB_SOURCE", c0["file"], c0["line"],
                 "citations are used but no bibliography database or bibitem exists",
                 _line_text(lines_of(c0["file"]), c0["line"]))
    if bib_entry_keys and not star_cite:
        unused = sorted(k for k in bib_entry_keys if k not in cited_keys and k not in bibitems)
        if unused:
            first = bib_entry_keys[unused[0]]
            sink.add("BIB_ENTRIES_UNUSED", first["file"], first["line"],
                     "%d bibliography entr%s never cited: %s"
                     % (len(unused), "y" if len(unused) == 1 else "ies", ", ".join(unused[:12])),
                     _line_text(lines_of(first["file"]), first["line"]), extra={"keys": unused})

    titles = [s["norm"] for s in sections]
    main_line0 = begin_doc[1] if begin_doc else 1
    for req in spec_norm.get("required_sections", []):
        need = normalize_title(req)
        if not any(need == t or (need and need in t) for t in titles):
            sink.add("TEMPLATE_REQUIRED_MISSING", main_rel, main_line0,
                     "required section not found: %r" % req, _line_text(main_lines, main_line0),
                     extra={"kind": "section", "value": req})
    for req in spec_norm.get("required_packages", []):
        if req not in loaded_set:
            sink.add("TEMPLATE_REQUIRED_MISSING", main_rel, main_line0,
                     "required package not loaded: %r" % req, _line_text(main_lines, main_line0),
                     extra={"kind": "package", "value": req})
    forbidden = set(spec_norm.get("forbidden_packages", []))
    for p in packages:
        if p["name"] in forbidden:
            sink.add("TEMPLATE_FORBIDDEN_PACKAGE", p["file"], p["line"],
                     "package %r is forbidden by the task spec" % p["name"],
                     _line_text(lines_of(p["file"]), p["line"]), extra={"package": p["name"]})
    for req in spec_norm.get("required_envs", []):
        if req not in seen_env_names:
            sink.add("TEMPLATE_REQUIRED_MISSING", main_rel, main_line0,
                     "required environment not used: %r" % req, _line_text(main_lines, main_line0),
                     extra={"kind": "env", "value": req})
    for req in spec_norm.get("required_commands", []):
        nm = req[1:] if req.startswith(BS) else req
        if nm.endswith("*"):
            nm = nm[:-1]
        if nm not in seen_cmds:
            sink.add("TEMPLATE_REQUIRED_MISSING", main_rel, main_line0,
                     "required command not found: %r" % req, _line_text(main_lines, main_line0),
                     extra={"kind": "command", "value": req})
    for req in spec_norm.get("required_files", []):
        rr = posixpath.normpath(req.replace(chr(92), "/"))
        if rr not in file_set:
            sink.add("TEMPLATE_REQUIRED_MISSING", main_rel, main_line0,
                     "required file not found: %r" % req, _line_text(main_lines, main_line0),
                     extra={"kind": "file", "value": req})

    for rel in order:
        if metas.get(rel) is None:
            continue
        text = metas[rel]["text"]
        for hline, phrase in find_hardcoded_refs(text):
            sink.add("HARDCODED_REF", rel, hline,
                     "hard-coded reference %r; use a label with " % phrase + BS + "ref or " + BS + "cref",
                     _line_text(lines_of(rel), hline))

    info = {
        "main": main_rel,
        "engine_hint": engine_hint(metas[main_rel]["text"]) if metas.get(main_rel) else None,
        "documentclass": docclass,
        "packages": packages,
        "loaded_packages": sorted(loaded_set),
        "sections": sections,
        "labels": labels,
        "refs": refs,
        "cites": cites,
        "bib_entries": bib_entries,
        "bib_files": sorted(seen_bib),
        "bibitems": sorted(bibitems),
        "graphics": graphics,
        "inputs": input_records,
        "files_scanned": list(order),
        "unreachable": [r for r in disc["tex_files"] if r not in order_set],
        "begin_document": list(begin_doc) if begin_doc else None,
        "end_document": list(end_doc) if end_doc else None,
        "line_counts": {r: len(lines_of(r)) for r in order},
        "tokens": token_count,
        "seen_commands": sorted(seen_cmds),
    }
    return _finish(sink, disc, info, order, token_count, spec_norm)


def _finish(sink, disc, info, order, token_count, spec_norm):
    main_rel = disc["main"]
    file_rank = {}
    if main_rel:
        file_rank[main_rel] = 0
    nxt = 1
    for rel in (info.get("files_scanned") if isinstance(info, dict) else None) or []:
        if rel not in file_rank:
            file_rank[rel] = nxt
            nxt += 1

    def sort_key(item):
        f = item.get("file") or ""
        return (file_rank.get(f, 9999), f, item.get("line", 0),
                SEVERITY_RANK.get(item.get("severity"), 9), item.get("code", ""), item.get("message", ""))

    items = sorted(sink.items, key=sort_key)
    for idx, item in enumerate(items, 1):
        item["id"] = "I%03d" % idx
    counts = {sev: 0 for sev in ("error", "warning", "info")}
    by_code = {}
    for item in items:
        counts[item["severity"]] += 1
        by_code[item["code"]] = by_code.get(item["code"], 0) + 1
    fixable = sum(1 for item in items if item["fixable"])
    manual_errors = sum(1 for item in items if item["severity"] == "error" and not item["fixable"])
    gate = "blocked" if counts["error"] else ("warnings" if counts["warning"] else "clean")
    summary = {"counts": counts, "by_code": dict(sorted(by_code.items())), "fixable": fixable,
               "manual_errors": manual_errors, "gate": gate, "files_scanned": len(order), "tokens": token_count}
    return {"schema": SCHEMA_AUDIT, "main": main_rel, "project_files": disc["files"],
            "spec": spec_norm, "issues": items, "summary": summary, "info": info}


def summarize(report):
    s = report["summary"]
    return {"main": report.get("main"), "counts": s["counts"], "fixable": s["fixable"],
            "manual_errors": s["manual_errors"], "gate": s["gate"], "files_scanned": s["files_scanned"]}
