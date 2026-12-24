"""Authoring support for writing-latex: case briefing, LaTeX composition and writing checks.

Everything here is offline, deterministic and uses only the Python standard library.
It complements the static auditor: a case may ask the agent to author or rewrite a
manuscript from source materials (not only to repair an existing project).  The helpers
let the agent (a) read one compact brief of the case, (b) compose a clean LaTeX project
from a structured JSON plan, and (c) check word limits, template sections, citation and
number provenance against the supplied source materials.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from latex_io import dump_json, inside, load_json

BS = chr(92)
SCHEMA_BRIEF = "writing-latex/brief/1"
SCHEMA_WRITING = "writing-latex/writing/1"
SCHEMA_COMPOSE = "writing-latex/compose/1"

TEXT_EXT = (".tex", ".bib", ".sty", ".cls", ".bst", ".def", ".clo", ".txt", ".md", ".json",
            ".yaml", ".yml", ".csv", ".dat", ".rst", ".org")
MATERIAL_EXT = TEXT_EXT + (".pdf",)
SKIP_DIRS = {"output", "work", "skills", "__pycache__", "node_modules", ".git"}
MAX_MATERIALS = 200
MAX_MATERIAL_BYTES = 1024 * 1024
MAX_TOTAL_MATERIAL_CHARS = 600000

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[-'][A-Za-z0-9]+)*")
_NUM_RE = re.compile(r"(?<![A-Za-z0-9.])[0-9]+(?:\.[0-9]+)?%?")
_STRIP_ARG_CMDS = ("label", "ref", "eqref", "cref", "Cref", "autoref", "pageref", "cite", "citep",
                   "citet", "nocite", "begin", "end", "usepackage", "documentclass", "includegraphics",
                   "bibliography", "bibliographystyle", "addbibresource", "vspace", "hspace", "rule",
                   "setlength", "resizebox", "scalebox", "url", "href", "input", "include", "printbibliography")
_SECTION_CMDS = {1: "section", 2: "subsection", 3: "subsubsection"}


def _rel_label(path, roots):
    p = Path(path)
    for root in roots or ():
        try:
            return p.resolve().relative_to(Path(root).resolve()).as_posix()
        except (OSError, ValueError):
            continue
    return p.name


def _read_text(path, limit=MAX_MATERIAL_BYTES):
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > limit:
            return None
        return p.read_text("utf-8", errors="replace")
    except OSError:
        return None


def _pdftotext(path):
    tool = shutil.which("pdftotext")
    if not tool:
        return None
    try:
        cp = subprocess.run([tool, "-layout", str(path), "-"], stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=25)
        if cp.returncode == 0 and cp.stdout.strip():
            return cp.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def gather_materials(roots, exclude_paths=(), case=None, task_text="", warnings=None):
    """Collect text of all source materials under roots (never includes output/work/skills trees)."""
    warnings = warnings if warnings is not None else []
    roots = [Path(r) for r in (roots or []) if r and Path(r).is_dir()]
    exclude = set()
    for item in exclude_paths or ():
        if item:
            try:
                exclude.add(Path(item).resolve())
            except OSError:
                pass
    files, parts, labels, notes = [], [], [], []
    total_chars = 0
    if isinstance(case, dict) and case:
        try:
            case_text = json.dumps(case, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            case_text = ""
        if case_text:
            parts.append("case.json:\n" + case_text[:200000])
            labels.append("case.json")
            total_chars += len(case_text[:200000])
    if task_text:
        parts.append("task.md:\n" + str(task_text)[:100000])
        labels.append("task.md")
        total_chars += len(str(task_text)[:100000])
    seen = set()
    for root in roots:
        try:
            entries = sorted(root.rglob("*"))
        except OSError:
            continue
        for p in entries:
            if len(files) >= MAX_MATERIALS:
                warnings.append("materials truncated at %d files" % MAX_MATERIALS)
                break
            try:
                if not p.is_file():
                    continue
                rp = p.resolve()
            except OSError:
                continue
            if rp in seen:
                continue
            if any(rp == ex or ex in rp.parents for ex in exclude):
                continue
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                rel = p.name
            if any(part.startswith(".") or part in SKIP_DIRS for part in rel.split("/")):
                continue
            ext = p.suffix.lower()
            if ext not in MATERIAL_EXT or ext == ".log":
                continue
            text = None
            if ext == ".pdf":
                text = _pdftotext(p)
                if text is None:
                    notes.append("pdf text tool unavailable or unreadable for " + rel)
                    files.append(rel)
                    continue
            else:
                text = _read_text(p)
                if text is None:
                    continue
            seen.add(rp)
            files.append(rel)
            room = MAX_TOTAL_MATERIAL_CHARS - total_chars
            if room <= 0:
                warnings.append("materials text truncated at %d characters" % MAX_TOTAL_MATERIAL_CHARS)
                break
            chunk = text[:min(room, 120000)]
            parts.append(rel + ":\n" + chunk)
            labels.append(rel)
            total_chars += len(chunk)
    text = "\n\n".join(parts)
    ranges, off = [], 0
    for lbl, part in zip(labels, parts):
        ranges.append({"label": lbl, "start": off, "end": off + len(part)})
        off += len(part) + 2
    return {"files": files, "chars": len(text), "text": text, "notes": notes,
            "sources": ranges}


def extract_constraints(case, task_text="", spec=None):
    """Find length constraints in case.json keys and task prose (max/min, total/abstract)."""
    found = []

    def add(kind, limit, scope, source, op="max"):
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            return
        if limit <= 0 or limit > 1000000:
            return
        ckey = (kind, op, limit, scope)
        if not any((c["kind"], c["op"], c["limit"], c["scope"]) == ckey for c in found):
            found.append({"kind": kind, "op": op, "limit": limit, "scope": scope, "source": source})

    def num(v):
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str):
            m = re.search(r"[0-9]+", v)
            return int(m.group(0)) if m else None
        return None

    def key_kind(key):
        k = re.sub(r"[^a-z0-9]", "", str(key or "").lower())
        if not k:
            return None
        if "word" in k:
            return "words"
        if ("char" in k or "length" in k or "token" in k or k in ("zi", "zishu")
                or k.endswith("zi") or k.endswith("zishu")):
            return "chars"
        return None

    drop_keys = {"outputcontract", "outputs", "contract", "deliverables", "expectedoutput",
                 "expectedoutputs", "resultschema"}
    ops = {"max": "max", "maximum": "max", "limit": "max", "cap": "max", "atmost": "max",
           "upper": "max", "upperbound": "max", "value": "max", "count": "max", "target": "max",
           "min": "min", "minimum": "min", "lower": "min", "lowerbound": "min", "atleast": "min"}
    scope_keys = ("scope", "target", "section", "field", "span", "where")

    def is_abstract(value):
        t = str(value).lower()
        return "abstract" in t or "摘要" in t

    def walk(node, path=""):
        if isinstance(node, dict):
            keys = list(node.keys())
            if any(str(k).lower() in drop_keys for k in keys):
                return
            node_abs = any(is_abstract(node[k]) for k in keys
                           if str(k).lower() in scope_keys and isinstance(node[k], str))
            for k in keys:
                kind = key_kind(k)
                val = node[k]
                rel = (path + "/" + str(k)).strip("/")
                scope = "abstract" if (node_abs or is_abstract(rel)) else "total"
                if kind and not isinstance(val, (dict, list)):
                    n = num(val)
                    if n is not None:
                        op = "min" if re.search(r"min|least|lower", str(k).lower()) else "max"
                        add(kind, n, scope, rel, op)
                elif kind and isinstance(val, dict):
                    for sk, sv in val.items():
                        skn = re.sub(r"[^a-z0-9]", "", str(sk).lower())
                        if skn in ops and not isinstance(sv, (dict, list)):
                            n = num(sv)
                            if n is not None:
                                add(kind, n, scope, rel + "/" + str(sk), ops[skn])
                elif isinstance(val, (dict, list)):
                    walk(val, rel)
        elif isinstance(node, list):
            for j, item in enumerate(node):
                if isinstance(item, dict):
                    desc = " ".join(str(item[d]) for d in ("unit", "metric", "kind", "name", "type",
                                                           "scope", "field", "what")
                                    if isinstance(item.get(d), (str, int))).lower()
                    dkind = None
                    if "word" in desc or "词" in desc:
                        dkind = "words"
                    elif "char" in desc or "字" in desc or "length" in desc:
                        dkind = "chars"
                    if dkind:
                        dscope = "abstract" if is_abstract(desc) else "total"
                        for lk, lv in item.items():
                            lkn = re.sub(r"[^a-z0-9]", "", str(lk).lower())
                            if lkn in ops and not isinstance(lv, (dict, list)):
                                n = num(lv)
                                if n is not None:
                                    add(dkind, n, dscope, "%s[%d]/%s" % (path, j, lk), ops[lkn])
                    walk(item, "%s[%d]" % (path, j))
                elif isinstance(item, list):
                    walk(item, "%s[%d]" % (path, j))
    try:
        walk(case if isinstance(case, dict) else {})
    except RecursionError:
        pass

    text = str(task_text or "")

    def emit(start, end, unit, op, raw, min_hint=False):
        unit_l = str(unit).lower()
        kind = "words" if unit_l.startswith(("word", "token")) or "词" in unit_l else "chars"
        before = text[max(0, start - 80):start].lower()
        before = re.split(r"[.;。；，,:：]|\band\b|\bbut\b|\bwhile\b", before)[-1]
        after = re.split(r"[.;。；，,:：\d]|\band\b|\bbut\b",
                         text[end:end + 60], 1)[0].lower()
        if min_hint and re.search(r"at least|minimum|no fewer|or more|不少于|至少|以上",
                                  before[-30:] + " " + after[:30]):
            op = "min"
        scope = "abstract" if ("abstract" in before or "摘要" in before
                               or "abstract" in after or "摘要" in after) else "total"
        add(kind, raw, scope, "task text", op)

    pats = (
        (re.compile(r"(?i)\b(?:at most|no more than|no longer than|no greater than|no larger than|"
                    r"not exceed(?:ing)?|exceed(?:ing)?|within|limit(?:ed)?\s+to|maximum(?:\s+of)?|"
                    r"up to|under|max|<=|≤)\s*([0-9]{2,6})\s*"
                    r"(words?|characters?|chars?|tokens?)\b"), "max"),
        (re.compile(r"(?i)\b(?:at least|minimum(?:\s+of)?|no fewer than|no less than|>=|≥)\s*"
                    r"([0-9]{2,6})\s*(words?|characters?|chars?|tokens?)\b"), "min"),
        (re.compile(r"(?i)\b([0-9]{2,6})[ -]?(words?|characters?|chars?|tokens?)\s*"
                    r"(max(?:imum)?|limit|cap|or fewer|or less|or below|or under|at most|at least|"
                    r"minimum|or more)\b"), "auto"),
        (re.compile(r"(?i)\b([0-9]{2,6})[\s]*(?:-|–|—|to)[\s]*([0-9]{2,6})[\s]*"
                    r"(words?|characters?|chars?|tokens?)\b"), "range"),
        (re.compile(r"(?i)\b((?:word|character|char|token)s?)\s*(?:count|limit|cap|budget)\s*"
                    r"(?:of|is|at|:|：|=)?\s*([0-9]{2,6})\b"), "count"),
    )
    for rx, mode in pats:
        for m in rx.finditer(text):
            if mode == "range":
                emit(m.start(), m.end(), m.group(3), "max", m.group(2))
                emit(m.start(), m.end(), m.group(3), "min", m.group(1))
            elif mode == "count":
                emit(m.start(), m.end(), m.group(1), "max", m.group(2), min_hint=True)
            elif mode == "auto":
                op = "min" if re.search(r"(?i)least|min|more", m.group(3) or "") else "max"
                emit(m.start(), m.end(), m.group(2), op, m.group(1))
            else:
                emit(m.start(), m.end(), m.group(2), mode, m.group(1))
    zh_pats = (
        (re.compile(r"(?:不超过|不多于|至多|最多|(?<!不)少于|控制在|上限为?|字数限制为?|字数上限为?)\s*"
                    r"([0-9]{2,6})\s*(个字|字|词)"), "max"),
        (re.compile(r"(?:不少于|至少|最低|不低于)\s*([0-9]{2,6})\s*(个字|字|词)"), "min"),
        (re.compile(r"([0-9]{2,6})\s*(个字|字|词)\s*(?:以内|以下|之内|为限|上限)"), "max"),
    )
    for rx, op in zh_pats:
        for m in rx.finditer(text):
            emit(m.start(), m.end(), m.group(2), op, m.group(1))
    zh_count = re.compile(r"字数\s*(?:[:：=]|为|是|不超过|不多于|至多|最多|控制在)?\s*([0-9]{2,6})")
    for m in zh_count.finditer(text):
        emit(m.start(), m.end(), "字", "max", m.group(1))
    for c in found:
        if c["source"] != "task text":
            c["source"] = "case.json:" + c["source"]
    return found


_ESCAPES = (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"),
            ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}"),
            ("~", r"\textasciitilde{}"), ("^", r"\textasciicircum{}"))


def escape_plain(text):
    s = str(text)
    for ch, rep in _ESCAPES:
        s = s.replace(ch, rep)
    return s


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _pkg_entry(item):
    if isinstance(item, str):
        name = item.strip()
        return {"name": name, "options": ""} if name else None
    if isinstance(item, dict):
        name = str(item.get("name") or item.get("package") or "").strip()
        opts = item.get("options") or item.get("opts") or ""
        if isinstance(opts, list):
            opts = ",".join(str(o) for o in opts)
        return {"name": name, "options": str(opts).strip()} if name else None
    return None


def _package_line(pkg):
    name, opts = pkg["name"], pkg["options"]
    return BS + "usepackage" + ("[" + opts + "]" if opts else "") + "{" + name + "}"


def _unique_packages(pkgs):
    out, index = [], {}
    for pkg in pkgs:
        if not pkg or not pkg["name"]:
            continue
        key = pkg["name"].lower()
        if key in index:
            if pkg["options"] and not out[index[key]]["options"]:
                out[index[key]]["options"] = pkg["options"]
            continue
        index[key] = len(out)
        out.append({"name": pkg["name"], "options": pkg["options"]})
    # cleveref must be loaded after hyperref
    names = [p["name"].lower() for p in out]
    if "cleveref" in names and "hyperref" in names and names.index("cleveref") < names.index("hyperref"):
        pkg = out.pop(names.index("cleveref"))
        names = [p["name"].lower() for p in out]
        out.insert(names.index("hyperref") + 1, pkg)
    return out


def _format_bib(entries):
    lines = []
    for idx, e in enumerate(entries or []):
        if not isinstance(e, dict):
            continue
        if isinstance(e.get("raw"), str) and e["raw"].strip():
            lines.append(e["raw"].strip())
            continue
        key = str(e.get("key") or e.get("cite_key") or ("ref%d" % (idx + 1))).strip()
        typ = str(e.get("type") or e.get("entry_type") or "article").strip().lower() or "article"
        if isinstance(e.get("fields"), dict):
            fields = dict(e["fields"])
        else:
            fields = {k: v for k, v in e.items() if k not in ("key", "cite_key", "type", "entry_type", "raw")}
        lines.append("@%s{%s," % (typ, key))
        for fname in sorted(fields):
            val = fields[fname]
            if isinstance(val, list):
                val = " and ".join(str(x) for x in val)
            val = str(val).replace("{", "").replace("}", "").replace("\n", " ").strip()
            lines.append("  %s = {%s}," % (fname, val))
        lines.append("}")
    return "\n".join(lines) + ("\n" if lines else "")


def _cell_text(cell, force_escape=False):
    if isinstance(cell, dict):
        raw = cell.get("text", cell.get("value", ""))
        if cell.get("escape", force_escape):
            return escape_plain(raw)
        return str(raw)
    if force_escape:
        return escape_plain(cell)
    return str(cell)


def _para_text(item, force_escape=False):
    if isinstance(item, dict):
        text = item.get("text", item.get("content", ""))
        if item.get("escape", force_escape):
            return escape_plain(text)
        return str(text)
    if force_escape:
        return escape_plain(item)
    return str(item)


def _render_equation(eq):
    if isinstance(eq, str):
        eq = {"latex": eq}
    if not isinstance(eq, dict):
        return []
    body = str(eq.get("latex", eq.get("math", eq.get("body", "")))).strip()
    if not body:
        return []
    env = str(eq.get("env") or eq.get("environment") or ("equation" if eq.get("numbered", True) else "equation*"))
    lines = [BS + "begin{" + env + "}"]
    lines.extend(body.split("\n"))
    label = eq.get("label")
    if label and not env.endswith("*"):
        lines.append(BS + "label{" + str(label) + "}")
    lines.append(BS + "end{" + env + "}")
    return lines


def _render_table(tbl, force_escape=False):
    if not isinstance(tbl, dict):
        return []
    rows = []
    for row in tbl.get("rows") or []:
        if isinstance(row, dict):
            row = row.get("cells") or row.get("row") or []
        rows.append(list(row))
    header = tbl.get("header")
    if isinstance(header, list):
        header_row = list(header)
    elif header is False:
        header_row = None
    else:
        header_row = rows[0] if rows else None
        rows = rows[1:] if rows else []
    width = max([len(header_row) if header_row else 0] + [len(r) for r in rows] + [1])
    colspec = tbl.get("colspec") or tbl.get("columns") or tbl.get("align")
    if isinstance(colspec, list):
        colspec = "".join(str(c) for c in colspec)
    if not isinstance(colspec, str) or not colspec.strip() or len(colspec.strip()) < width:
        colspec = "l" + "c" * (width - 1)
    booktabs = tbl.get("booktabs", True)
    esc = bool(tbl.get("escape", force_escape))
    placement = str(tbl.get("placement") or "htbp")
    size = tbl.get("size") or "small"
    lines = [BS + "begin{table}[" + placement + "]", BS + "centering"]
    if tbl.get("caption"):
        lines.append(BS + "caption{" + str(tbl["caption"]) + "}")
    if tbl.get("label"):
        lines.append(BS + "label{" + str(tbl["label"]) + "}")
    if size:
        lines.append(BS + str(size))
    resize = bool(tbl.get("resize") or tbl.get("wide"))
    if resize:
        lines.append(BS + "resizebox{" + BS + "linewidth}{!}{%")
    lines.append(BS + "begin{tabular}{" + colspec.strip() + "}")
    top, mid, bottom = (BS + "toprule", BS + "midrule", BS + "bottomrule") if booktabs else (BS + "hline",) * 3

    def fmt_row(r):
        r = list(r) + [""] * (width - len(r))
        return " & ".join(_cell_text(c, esc) for c in r[:width]) + " " + BS + BS
    lines.append(top)
    if header_row is not None:
        lines.append(fmt_row(header_row))
        lines.append(mid)
    for r in rows:
        lines.append(fmt_row(r))
    lines.append(bottom)
    lines.append(BS + "end{tabular}" + ("}" if resize else ""))
    lines.append(BS + "end{table}")
    return lines


def _render_figure(fig, force_escape=False):
    if not isinstance(fig, dict):
        return []
    path = str(fig.get("path") or fig.get("file") or fig.get("graphics") or "").strip()
    if not path:
        return []
    placement = str(fig.get("placement") or "htbp")
    width = str(fig.get("width") or ("0.8" + BS + "textwidth"))
    lines = [BS + "begin{figure}[" + placement + "]", BS + "centering",
             BS + "includegraphics[width=" + width + "]{" + path + "}"]
    if fig.get("caption"):
        caption = str(fig["caption"])
        if fig.get("escape", force_escape):
            caption = escape_plain(caption)
        lines.append(BS + "caption{" + caption + "}")
    if fig.get("label"):
        lines.append(BS + "label{" + str(fig["label"]) + "}")
    lines.append(BS + "end{figure}")
    return lines


def _render_sections(items, level, force_escape=False):
    out = []
    base_cmd = _SECTION_CMDS.get(level, "subsubsection")
    for sec in items or []:
        if isinstance(sec, str):
            sec = {"heading": sec}
        if not isinstance(sec, dict):
            continue
        cmd = base_cmd
        heading = sec.get("heading", sec.get("title", ""))
        if sec.get("unnumbered") or sec.get("starred"):
            cmd = cmd + "*"
        if heading:
            if sec.get("escape", force_escape):
                heading = escape_plain(heading)
            out.append(BS + cmd + "{" + str(heading) + "}")
            if sec.get("label"):
                out.append(BS + "label{" + str(sec["label"]) + "}")
            out.append("")
        for para in _as_list(sec.get("paragraphs") or sec.get("text")):
            if isinstance(para, list):
                para = " ".join(str(x) for x in para)
            text = _para_text(para, force_escape)
            if text.strip():
                out.append(text)
                out.append("")
        for eq in _as_list(sec.get("equations") or sec.get("equation")):
            block = _render_equation(eq)
            if block:
                out.extend(block)
                out.append("")
        for tbl in _as_list(sec.get("tables") or sec.get("table")):
            block = _render_table(tbl, force_escape)
            if block:
                out.extend(block)
                out.append("")
        for fig in _as_list(sec.get("figures") or sec.get("figure")):
            block = _render_figure(fig, force_escape)
            if block:
                out.extend(block)
                out.append("")
        sub = _as_list(sec.get("sections") or sec.get("subsections"))
        if sub and level < 3:
            out.extend(_render_sections(sub, level + 1, force_escape))
    return out


def compose_project(plan, out_dir, main_name="main.tex", material_dir=None):
    """Render a deterministic LaTeX project from a structured JSON plan into out_dir."""
    if not isinstance(plan, dict):
        raise ValueError("compose plan must be a JSON object")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    main_rel = str(plan.get("main") or main_name or "main.tex").replace("\\", "/")
    if inside(out, main_rel) is None or not main_rel.lower().endswith(".tex"):
        raise ValueError("main filename must be a relative .tex path inside the output directory")
    escape_all = bool(plan.get("escape_text"))
    language = str(plan.get("language") or plan.get("lang") or "").lower()
    zh = language.startswith(("zh", "cn", "chinese"))
    warnings = []

    sections_plan = _as_list(plan.get("sections"))
    tables_plan = [t for s in _as_list(sections_plan) if isinstance(s, dict)
                   for t in _as_list(s.get("tables") or s.get("table"))]
    eqs_plan = [e for s in _as_list(sections_plan) if isinstance(s, dict)
                for e in _as_list(s.get("equations") or s.get("equation"))]
    figs_plan = [f for s in _as_list(sections_plan) if isinstance(s, dict)
                 for f in _as_list(s.get("figures") or s.get("figure"))]
    eq_envs = [str(e.get("env", "equation")) if isinstance(e, dict) else "equation" for e in eqs_plan]
    need_booktabs = any(isinstance(t, dict) and t.get("booktabs", True) and t.get("rows") for t in tables_plan)
    need_amsmath = any(env.split("*")[0] in ("align", "gather", "multline", "split", "cases", "matrix",
                                             "pmatrix", "bmatrix", "aligned", "eqnarray") for env in eq_envs)

    pkgs = []
    if zh and not (plan.get("packages") and any(
            (_pkg_entry(x) or {}).get("name", "").lower() in ("ctex", "xeCJK") for x in _as_list(plan.get("packages")))):
        pkgs.append({"name": "ctex", "options": "UTF8"})
    for item in _as_list(plan.get("packages")):
        entry = _pkg_entry(item)
        if entry:
            pkgs.append(entry)
    names_low = {p["name"].lower() for p in pkgs}
    if need_amsmath and "amsmath" not in names_low:
        pkgs.append({"name": "amsmath", "options": ""})
    if need_booktabs and "booktabs" not in names_low:
        pkgs.append({"name": "booktabs", "options": ""})
    if figs_plan and "graphicx" not in names_low:
        pkgs.append({"name": "graphicx", "options": ""})
    pkgs = _unique_packages(pkgs)
    names_low = {p["name"].lower() for p in pkgs}

    bib_cfg = plan.get("bibliography") if plan.get("bibliography") is not None else plan.get("bib")
    bib_entries, bib_mode, bib_style, bib_file, bib_text = [], "none", "plain", "refs", ""
    if isinstance(bib_cfg, list):
        bib_entries, bib_mode = bib_cfg, "bibtex"
    elif isinstance(bib_cfg, str) and bib_cfg.strip():
        bib_text, bib_mode = bib_cfg.strip() + "\n", "bibtex"
    elif isinstance(bib_cfg, dict):
        raw_entries = bib_cfg.get("entries") or bib_cfg.get("items") or []
        bib_entries = [e for e in raw_entries if isinstance(e, dict)] if isinstance(raw_entries, list) else []
        bib_mode = str(bib_cfg.get("backend") or bib_cfg.get("mode") or "").lower()
        if not bib_mode:
            bib_mode = "biber" if "biblatex" in str(bib_cfg.get("style", "")) else ("bibtex" if bib_entries else "none")
        bib_style = str(bib_cfg.get("style") or "plain")
        bib_file = str(bib_cfg.get("file") or bib_cfg.get("bib_file") or "refs").replace("\\", "/")
        if bib_file.lower().endswith(".bib"):
            bib_file = bib_file[:-4]
        if isinstance(bib_cfg.get("bib_text"), str):
            bib_text = bib_cfg["bib_text"].strip() + "\n"
        if bib_entries and not bib_text:
            bib_text = _format_bib(bib_entries)
        if bib_mode in ("biblatex",):
            bib_mode = "biber"
        if bib_mode == "biber" and "biblatex" not in names_low:
            opts = "backend=biber"
            style = bib_style if bib_style not in ("plain", "plainnat", "unsrt", "abbrv", "ieeetr", "") else "numeric"
            opts += ",style=" + style
            pkgs.append({"name": "biblatex", "options": opts})
            pkgs = _unique_packages(pkgs)

    docclass = str(plan.get("documentclass") or plan.get("class") or "article").strip() or "article"
    options = plan.get("class_options") or plan.get("options") or []
    if isinstance(options, list):
        options = ",".join(str(o) for o in options)
    options = str(options).strip()
    lines = [BS + "documentclass" + ("[" + options + "]" if options else "") + "{" + docclass + "}"]
    for pkg in pkgs:
        lines.append(_package_line(pkg))
    for extra in _as_list(plan.get("preamble") or plan.get("preamble_extra")):
        text = str(extra).rstrip("\n")
        if text.strip():
            lines.append(text)
    lines.append("")
    lines.append(BS + "begin{document}")
    lines.append("")

    title = plan.get("title")
    authors = _as_list(plan.get("authors") if plan.get("authors") is not None else plan.get("author"))
    if title:
        lines.append(BS + "title{" + str(title) + "}")
    if authors:
        rendered = []
        for a in authors:
            if isinstance(a, dict):
                nm = str(a.get("name") or "").strip()
                aff = a.get("affiliation") or a.get("aff")
                if aff:
                    nm += " (" + str(aff) + ")"
                rendered.append(nm)
            else:
                rendered.append(str(a))
        lines.append(BS + "author{" + (" " + BS + "and ").join(rendered) + "}")
    if title:
        lines.append(BS + "date{" + str(plan.get("date", "")) + "}")
        lines.append(BS + "maketitle")
        lines.append("")
    abstract = plan.get("abstract")
    if isinstance(abstract, dict):
        for lang in sorted(abstract):
            txt = abstract[lang]
            if not str(txt).strip():
                continue
            if lang.lower().startswith(("en", "default")) or len(abstract) == 1:
                lines += [BS + "begin{abstract}", str(txt).strip(), BS + "end{abstract}", ""]
            else:
                heading = "摘要" if lang.lower().startswith("zh") or lang.lower() in ("cn", "chinese") else (
                    "Resumen" if lang.lower().startswith("es") else str(lang).upper() + " Abstract")
                lines += [BS + "section*{" + heading + "}", str(txt).strip(), ""]
    elif isinstance(abstract, str) and abstract.strip():
        lines += [BS + "begin{abstract}", abstract.strip(), BS + "end{abstract}", ""]
    keywords = _as_list(plan.get("keywords"))
    if keywords:
        kw = ", ".join(str(k) for k in keywords)
        label = "关键词：" if zh else "Keywords:"
        lines += [BS + "noindent" + BS + "textbf{" + label + "} " + kw, ""]

    body = _render_sections(sections_plan, 1, escape_all)
    lines.extend(body)

    if bib_mode == "bibtex" and (bib_text or bib_entries):
        lines.append(BS + "bibliographystyle{" + bib_style + "}")
        lines.append(BS + "bibliography{" + bib_file + "}")
        lines.append("")
    elif bib_mode == "biber":
        lines.append(BS + "printbibliography")
        lines.append("")
    for extra in _as_list(plan.get("raw_end") or plan.get("end_matter")):
        text = str(extra).rstrip("\n")
        if text.strip():
            lines.append(text)
    if not any(l.strip().startswith(BS + "end{document}") for l in lines):
        lines.append(BS + "end{document}")

    # trim trailing spaces, normalise blank runs
    clean = []
    for l in lines:
        clean.append(l.rstrip())
    while clean and clean[-1] == "" and not clean[-1].startswith(BS + "end{document}"):
        clean.pop()
    if clean and clean[-1] != "":
        clean.append("")
    text = "\n".join(clean) + "\n"

    files_written = []
    main_path = inside(out, main_rel)
    main_path.parent.mkdir(parents=True, exist_ok=True)
    main_path.write_text(text, encoding="utf-8", newline="\n")
    files_written.append(main_rel)
    if bib_mode in ("bibtex", "biber") and bib_text:
        bib_rel = bib_file + ".bib"
        bib_path = inside(out, bib_rel)
        if bib_path is None:
            raise ValueError("bibliography filename escapes the output directory")
        bib_path.parent.mkdir(parents=True, exist_ok=True)
        bib_path.write_text(bib_text, encoding="utf-8", newline="\n")
        files_written.append(bib_rel)
    cite_keys = set()
    for m in re.finditer(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}", text):
        for k in m.group(1).split(","):
            if k.strip():
                cite_keys.add(k.strip())
    counts = {
        "sections": len([l for l in clean if re.match(r"^" + re.escape(BS) + r"section\*?\{", l.strip())]),
        "subsections": len([l for l in clean if re.match(r"^" + re.escape(BS) + r"subsection\*?\{", l.strip())]),
        "equations": len(eqs_plan),
        "tables": len(tables_plan),
        "figures": len(figs_plan),
        "bib_entries": len(bib_entries),
        "citation_keys": sorted(cite_keys),
    }
    summary = {"schema": SCHEMA_COMPOSE, "main": main_rel, "files": sorted(files_written),
               "written": files_written, "packages": [p["name"] for p in pkgs],
               "bib_backend": bib_mode, "language": "zh" if zh else ("mixed" if language else "en"),
               "counts": counts, "warnings": warnings}
    return summary


def _strip_comments(text):
    out = []
    for line in str(text or "").split("\n"):
        m = re.search(r"(?<!\\)%", line)
        out.append(line[:m.start()] if m else line)
    return "\n".join(out)


def _strip_for_count(text):
    s = _strip_comments(text)
    arg_re = r"(?:\[[^\]]*\])*\{[^{}]*\}"
    for name in _STRIP_ARG_CMDS:
        s = re.sub(r"\\" + name + r"\*?" + arg_re, " ", s)
    s = re.sub(r"\\begin\{abstract\}|\\end\{abstract\}", " ", s)
    s = re.sub(r"\\[a-zA-Z@]+\*?", " ", s)
    s = re.sub(r"\\[^a-zA-Z@]", " ", s)
    s = s.replace("{", " ").replace("}", " ").replace("$", " ").replace("&", " ")
    return s


def count_words(text):
    s = _strip_for_count(text)
    cjk = len(_CJK_RE.findall(s))
    latin = len(_WORD_RE.findall(s))
    compact = re.sub(r"\s+", "", s)
    return {"latin_words": latin, "cjk_chars": cjk, "total_words": latin + cjk,
            "chars": len(compact)}


def _canon_number(tok):
    t = str(tok).strip().rstrip("%")
    if not t:
        return t
    if "." in t:
        a, b = t.split(".", 1)
        a = a.lstrip("0") or "0"
        b = b.rstrip("0")
        return a + ("." + b if b else "")
    return t.lstrip("0") or "0"


def _number_occurrences(text, label):
    s = _strip_for_count(text)
    s = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", s)
    occ = {}
    for ln, line in enumerate(s.split("\n"), 1):
        for m in _NUM_RE.finditer(line):
            tok = m.group(0)
            occ.setdefault(tok, [])
            if len(occ[tok]) < 5:
                occ[tok].append({"file": label, "line": ln})
    return occ


def _material_sources(text, sources=None):
    """Index numbers found in the supplied material text; values list the source labels."""
    raw, canon = {}, {}

    def scan(chunk, label):
        s = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", str(chunk or ""))
        for m in _NUM_RE.finditer(s):
            tok = m.group(0)
            raw.setdefault(tok, [])
            if label and label not in raw[tok]:
                raw[tok].append(label)
            c = _canon_number(tok)
            canon.setdefault(c, [])
            if label and label not in canon[c]:
                canon[c].append(label)

    full = str(text or "")
    spans = [r for r in (sources or []) if r.get("end", 0) > r.get("start", 0)]
    if not spans:
        scan(full, None)
        return raw, canon
    for r in spans:
        try:
            scan(full[int(r.get("start", 0)):int(r.get("end", 0))], r.get("label"))
        except (TypeError, ValueError):
            continue
    return raw, canon


def build_writing_report(project_root, audit, spec=None, constraints=None, materials_text="",
                         task_text="", materials_files=None, materials_sources=None):
    """Check length constraints, template sections, citations and number provenance."""
    root = Path(project_root)
    audit = audit or {}
    info = audit.get("info") or {}
    main = audit.get("main")
    base = {"schema": SCHEMA_WRITING, "main": main, "project_files": audit.get("project_files") or []}
    if not main:
        base.update({"ok": None, "reason": "no main LaTeX document was found, so writing checks did not run",
                     "checks": [], "constraint_checks": [], "counts": {}, "word_count": None,
                     "source_mapping": None})
        return base
    files = info.get("files_scanned") or []
    texts, bib_text = {}, ""
    for rel in files:
        p = root / rel
        try:
            if not p.is_file() or p.stat().st_size > 1024 * 1024:
                continue
            raw = p.read_text("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if rel.lower().endswith(".tex"):
            texts[rel] = raw
        elif rel.lower().endswith(".bib"):
            bib_text += raw + "\n"
    full = "\n".join(texts[rel] for rel in sorted(texts))
    doc_start = re.search(r"\\begin\{document\}", full)
    body = full[doc_start.end():] if doc_start else full
    body_text = re.sub(r"\\begin\{thebibliography\}.*?\\end\{thebibliography\}",
                       " ", body, flags=re.S)
    body_text = re.sub(r"\\bibliography\{[^{}]*\}|\\printbibliography(?:\[[^]]*\])?",
                       " ", body_text)
    wc_total = count_words(body_text)
    abstracts = re.findall(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", full, flags=re.S)
    abstract_text = "\n".join(abstracts)
    title_match = re.search(r"\\title\s*(?:\[[^]]*\])?\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", full)
    title_text = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else None
    abstract_clean = re.sub(r"\s+", " ", _strip_for_count(abstract_text)).strip() if abstracts else None
    wc_abstract = count_words(abstract_text) if abstracts else {"latin_words": 0, "cjk_chars": 0,
                                                                "total_words": 0, "chars": 0}
    cjk = wc_total["cjk_chars"]
    latin = wc_total["latin_words"]
    language = "mixed" if (cjk and latin) else ("zh" if cjk else ("en" if latin else "unknown"))

    # per-section word counts within the file that declares each heading
    sections_out = []
    secs = sorted((s for s in info.get("sections") or [] if s.get("file") in texts),
                  key=lambda s: (s.get("file"), s.get("line", 0)))
    headings_by_file = {}
    for s in secs:
        headings_by_file.setdefault(s["file"], []).append(s)
    for rel, entries in headings_by_file.items():
        lines = texts[rel].split("\n")
        entries = sorted(entries, key=lambda s: s.get("line", 0))
        for idx, s in enumerate(entries):
            start = max(0, int(s.get("line", 1)) - 1)
            end = int(entries[idx + 1]["line"]) - 1 if idx + 1 < len(entries) else len(lines)
            chunk = "\n".join(lines[start:end])
            w = count_words(chunk)
            sections_out.append({"title": s.get("title"), "file": rel, "line": s.get("line"),
                                 "level": s.get("cmd"), "words": w["total_words"]})
    sections_out.sort(key=lambda s: (s["file"], s["line"] or 0))

    nums = {}
    for rel in sorted(texts):
        for tok, locs in _number_occurrences(texts[rel], rel).items():
            nums.setdefault(tok, [])
            nums[tok].extend(locs[:2])
    mat_all = str(materials_text or "") + "\n" + str(task_text or "")
    src_ranges = list(materials_sources or [])
    task_off = len(str(materials_text or "")) + 1
    if task_text:
        src_ranges.append({"label": "task.md", "start": task_off, "end": task_off + len(str(task_text))})
    if not src_ranges and str(materials_text or "").strip():
        src_ranges.append({"label": "materials", "start": 0, "end": len(str(materials_text))})
    mat_raw, mat_canon = _material_sources(mat_all, src_ranges)
    number_map = []
    unverified = []
    for tok in sorted(nums, key=lambda t: (_canon_number(t), t)):
        canon = _canon_number(tok)
        labels = mat_raw.get(tok) or mat_canon.get(canon) or []
        if tok in mat_raw or canon in mat_canon:
            if len(number_map) < 150:
                number_map.append({"number": tok, "verified": True, "sources": labels[:4],
                                   "occurrences": nums[tok][:3]})
            continue
        unverified.append({"number": tok, "occurrences": nums[tok][:4]})
        if len(number_map) < 150:
            number_map.append({"number": tok, "verified": False, "sources": [],
                               "occurrences": nums[tok][:3]})
    verified = len(nums) - len(unverified)
    ratio = round(verified / len(nums), 3) if nums else 1.0

    # constraint checks
    cchecks = []
    for c in constraints or []:
        kind, scope, op, limit = c.get("kind"), c.get("scope", "total"), c.get("op", "max"), c.get("limit")
        if not isinstance(limit, int):
            continue
        if scope == "abstract":
            observed = wc_abstract["total_words"] if kind == "words" else wc_abstract["chars"]
        else:
            observed = wc_total["total_words"] if kind == "words" else wc_total["chars"]
        passed = observed <= limit if op == "max" else observed >= limit
        cchecks.append({"kind": kind, "scope": scope, "op": op, "limit": limit,
                        "observed": observed, "passed": bool(passed), "source": c.get("source")})

    # template checks
    from tex_rules import normalize_title
    spec = spec or {}
    have_norms = {s.get("norm") or normalize_title(s.get("title")) for s in info.get("sections") or []}
    required = []
    for req in spec.get("required_sections") or []:
        nm = normalize_title(req)
        required.append({"section": req, "present": nm in have_norms or any(nm in h for h in have_norms if h)})
    missing_required = [r["section"] for r in required if not r["present"]]

    cite_keys = sorted({c.get("key") for c in info.get("cites") or [] if c.get("key") and c.get("key") != "*"})
    bib_keys = sorted({str(b.get("key")) for b in info.get("bib_entries") or [] if b.get("key")})
    bibitems = set(info.get("bibitems") or [])
    defined = set(bib_keys) | bibitems
    undefined_cites = [k for k in cite_keys if k not in defined] if defined else []
    template_issues = [i for i in audit.get("issues") or [] if str(i.get("code", "")).startswith("TEMPLATE_")]
    cite_locs = {}
    for c in info.get("cites") or []:
        key = c.get("key")
        if not key or key == "*":
            continue
        cite_locs.setdefault(key, [])
        if len(cite_locs[key]) < 4:
            cite_locs[key].append({"file": c.get("file"), "line": c.get("line")})
    bib_locs = {str(b.get("key")): {"file": b.get("file"), "line": b.get("line")}
                for b in info.get("bib_entries") or [] if b.get("key")}
    citation_map = []
    for key in cite_keys:
        if len(citation_map) >= 100:
            break
        citation_map.append({"key": key, "defined": (key in defined) if defined else None,
                             "defined_in": bib_locs.get(key) or ({"source": "bibitem"} if key in bibitems else None),
                             "occurrences": cite_locs.get(key, [])})
    term_map = []
    term_rx = re.compile(r"\\new(?:glossaryentry|acronym|abbreviation)[*]?\s*\{([^{}]+)\}")
    for rel in sorted(texts):
        if len(term_map) >= 40:
            break
        for ln, line in enumerate(_strip_comments(texts[rel]).split("\n"), 1):
            m = term_rx.search(line)
            if m and len(term_map) < 40:
                term_map.append({"term": m.group(1).strip(), "file": rel, "line": ln})

    def _env_locations(pattern):
        locs = []
        rx = re.compile(pattern)
        for rel in sorted(texts):
            for ln, line in enumerate(_strip_comments(texts[rel]).split("\n"), 1):
                if rx.search(line) and len(locs) < 60:
                    locs.append({"file": rel, "line": ln})
        return locs

    table_locs = _env_locations(r"\\begin\{table[*]?\}|\\begin\{longtable\}")
    figure_locs = _env_locations(r"\\begin\{figure[*]?\}")
    equation_locs = _env_locations(r"\\begin\{(?:equation|align|gather|multline|eqnarray|displaymath)[*]?\}")
    source_mapping = {
        "materials_files": [str(f) for f in (materials_files or [])][:40],
        "materials_chars": len(str(materials_text or "")),
        "numbers_total": len(nums),
        "numbers_verified": verified,
        "numbers_unverified": [u["number"] for u in unverified[:40]],
        "verified_ratio": ratio,
        "number_map": number_map,
        "citation_map": citation_map,
        "section_map": [{"title": s["title"], "file": s["file"], "line": s["line"],
                         "words": s["words"]} for s in sections_out[:40]],
        "tables": table_locs, "figures": figure_locs, "equations": equation_locs,
        "terms": term_map,
        "note": "numbers are matched against the supplied materials, task text and case JSON; "
                "number_map links numbers to material labels and manuscript locations and "
                "citation_map links cite keys to definitions and locations",
    }

    begin_tab = len(re.findall(r"\\begin\{tabular\*?\}|\\begin\{longtable\}", full))
    counts = {
        "sections": len(info.get("sections") or []),
        "citations": len(cite_keys),
        "bib_entries": len(bib_keys),
        "bibitems": len(bibitems),
        "labels": len(info.get("labels") or []),
        "refs": len(info.get("refs") or []),
        "tables": len(re.findall(r"\\begin\{table\*?\}", full)) or begin_tab,
        "tabular": begin_tab,
        "equations": len(re.findall(r"\\begin\{(?:equation|align|gather|multline|eqnarray|displaymath)\*?\}", full)),
        "figures": len(re.findall(r"\\begin\{figure\*?\}", full)),
    }
    checks = []

    def check(name, passed, detail=""):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})

    check("has_title", bool(re.search(r"\\title\s*\{", full)), "document has a title")
    check("has_abstract", bool(abstracts), "abstract environment present")
    check("has_sections", counts["sections"] > 0 or bool(spec.get("required_sections")),
          "%d section heading(s)" % counts["sections"])
    check("has_end_document", BS + "end{document}" in full, "document closes with end document")
    check("no_template_violations", not template_issues,
          "template issues: " + (", ".join(sorted({i.get("code") for i in template_issues})) or "none"))
    check("required_sections", not missing_required,
          "missing: " + (", ".join(missing_required) if missing_required else "none"))
    check("citations_defined", not undefined_cites,
          "undefined keys: " + (", ".join(undefined_cites[:10]) if undefined_cites else "none"))
    for c in cchecks:
        check("constraint_%s_%s_%s%d" % (c["scope"], c["op"], c["kind"], c["limit"]), c["passed"],
              "observed %d" % c["observed"])
    ok = all(c["passed"] for c in checks)
    report = dict(base)
    report.update({
        "ok": ok,
        "language": language,
        "title": title_text,
        "abstract_text": abstract_clean,
        "word_count": dict(wc_total, abstract=wc_abstract["total_words"]),
        "abstract": wc_abstract,
        "sections": sections_out,
        "counts": counts,
        "constraint_checks": cchecks,
        "required_sections": required,
        "checks": checks,
        "numbers": {"total": len(nums), "verified": verified,
                    "unverified": unverified[:200]},
        "source_mapping": source_mapping,
        "citations": {"cite_keys": cite_keys, "bib_keys": bib_keys, "bibitems": sorted(bibitems),
                      "undefined": undefined_cites},
        "template_issues": [{"code": i.get("code"), "message": i.get("message")} for i in template_issues],
        "note": "word counts approximate LaTeX source after stripping commands and comments; "
                "unverified numbers are a review aid, not proof of fabrication",
    })
    return report


def compact_writing(report):
    if not isinstance(report, dict):
        return None
    sm = report.get("source_mapping") or {}
    nums = report.get("numbers") or {}
    sm_compact = dict(sm)
    for key, cap in (("number_map", 30), ("citation_map", 20), ("section_map", 20), ("terms", 20),
                     ("tables", 12), ("figures", 12), ("equations", 12)):
        if isinstance(sm.get(key), list):
            sm_compact[key] = sm[key][:cap]
    return {
        "ok": report.get("ok"),
        "language": report.get("language"),
        "title": report.get("title"),
        "word_count": report.get("word_count"),
        "abstract": report.get("abstract"),
        "abstract_text": report.get("abstract_text"),
        "counts": report.get("counts"),
        "sections": [{"title": s.get("title"), "words": s.get("words")} for s in (report.get("sections") or [])[:40]],
        "constraint_checks": report.get("constraint_checks") or [],
        "required_sections": report.get("required_sections") or [],
        "checks": report.get("checks") or [],
        "citations": report.get("citations"),
        "numbers": {"total": nums.get("total"), "verified": nums.get("verified"),
                    "unverified": [u.get("number") for u in (nums.get("unverified") or [])[:30]]},
        "source_mapping": sm_compact,
        "note": report.get("note"),
    }


def brief_digest(case, task_text, disc, materials, constraints, spec=None):
    from tex_build import extract_contract
    contract = extract_contract(case if isinstance(case, dict) else {})
    proj_files = disc.get("project_files") or []
    task_excerpt = " ".join(str(task_text or "").split())[:900]
    steps = []
    if proj_files:
        steps.append("run writes a baseline into output/repaired, manual_review lists errors that need edits; "
                     "edit output/repaired/<file>, then rerun run (edits are adopted, audited, compiled and reported)")
    else:
        steps.append("no input LaTeX project was found: author the manuscript under output/repaired/ "
                     "(optional scaffold: latexcheck.py compose --plan plan.json), then rerun run")
    steps.append("fill contract fields that need verified values: latexcheck.py fill --fields values.json")
    steps.append("only claim compilation success when result.json compile.succeeded is true")
    return {
        "schema": SCHEMA_BRIEF,
        "case_id": contract.get("case_id"),
        "contract": {"source": contract.get("source"), "fields": contract.get("fields") or [],
                     "warnings": contract.get("warnings") or []},
        "task_excerpt": task_excerpt,
        "project": {"source": disc.get("project_source"), "main": disc.get("main_hint"),
                    "file_count": len(proj_files), "files": proj_files[:40]},
        "logs": [l.get("label") for l in (disc.get("logs") or [])][:10],
        "spec_source": disc.get("spec_source"),
        "spec": {k: v for k, v in (spec or {}).items() if v not in (None, [], "")},
        "embedded_files": (disc.get("embedded_files") or [])[:20],
        "resources_yaml": disc.get("resources_yaml"),
        "materials": (materials or {}).get("files", [])[:40],
        "material_chars": (materials or {}).get("chars", 0),
        "constraints": constraints or [],
        "discovery_notes": (disc.get("notes") or [])[:10],
        "discovery_warnings": (disc.get("warnings") or [])[:10],
        "next_steps": steps,
    }


def render_brief(digest):
    d = digest or {}
    lines = ["writing-latex brief (synthetic helper output; read the actual case files)",
             "case_id: %s | contract source: %s | fields (%d): %s"
             % (d.get("case_id"), (d.get("contract") or {}).get("source"),
                len((d.get("contract") or {}).get("fields") or []),
                ", ".join((d.get("contract") or {}).get("fields") or []) or "-")]
    if d.get("task_excerpt"):
        lines.append("task excerpt: " + d["task_excerpt"])
    p = d.get("project") or {}
    lines.append("project: source=%s main=%s files=%d %s"
                 % (p.get("source") or "not found", p.get("main") or "?",
                    p.get("file_count") or 0, ", ".join(p.get("files") or [])[:300]))
    lines.append("logs: %s | spec: %s | resources.yaml: %s"
                 % (", ".join(d.get("logs") or []) or "-", d.get("spec_source") or "-",
                    d.get("resources_yaml") or "-"))
    if d.get("spec"):
        lines.append("spec: " + json.dumps(d["spec"], ensure_ascii=False, sort_keys=True))
    lines.append("materials (%d chars): %s"
                 % (d.get("material_chars") or 0, ", ".join(d.get("materials") or [])[:300] or "-"))
    for c in d.get("constraints") or []:
        lines.append("constraint: %s %s %s scope=%s source=%s"
                     % (c.get("kind"), c.get("op"), c.get("limit"), c.get("scope"), c.get("source")))
    for step in d.get("next_steps") or []:
        lines.append("next: " + step)
    for w in (d.get("discovery_warnings") or [])[:5]:
        lines.append("warning: " + str(w))
    return "\n".join(lines)
