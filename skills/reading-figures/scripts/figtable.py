"""Parse data tables (CSV, TSV, Markdown, HTML, JSON, JSONL, fixed width).

Pure standard library, offline, deterministic. Every loader returns a normalised
table dict: {"source", "format", "header": [str], "rows": [[str]], "notes": [str],
"n_rows", "n_cols"}. Cell strings keep their printed form; numeric parsing lives in
parse_cell() / find_cell() so printed values, units, sigmas and missing markers are
never silently coerced.
"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import sys
from pathlib import Path

from figio import FigError, canonical_unit, normalize_fullwidth, parse_number, write_json

_PIPE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def _cell_text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        return repr(v)
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    return str(v).strip()


def _read_text(path):
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-16", "gb18030"):
        if enc == "utf-16" and not data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            continue
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("latin-1")


def _clean_rows(rows):
    out = []
    for r in rows:
        cells = [_cell_text(c) for c in r]
        if any(c.strip() for c in cells):
            out.append(cells)
    return out


def _split_delimited(text, delim):
    sample = "\n".join(text.splitlines()[:20])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=delim)
        reader = csv.reader(io.StringIO(text), dialect)
    except csv.Error:
        reader = csv.reader(io.StringIO(text), delimiter=delim)
    return _clean_rows(list(reader))


def _detect_delim(text):
    for line in text.splitlines():
        if not line.strip():
            continue
        if "\t" in line:
            return "\t"
        if ";" in line and line.count(";") >= line.count(","):
            return ";"
        return ","
    return ","


def _parse_markdown(text):
    header, rows, notes = None, [], []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if "|" in s and s.count("|") >= 2:
            if _PIPE_SEP.match(s):
                continue
            inner = s
            if inner.startswith("|"):
                inner = inner[1:]
            if inner.endswith("|"):
                inner = inner[:-1]
            cells = [c.strip() for c in inner.split("|")]
            if header is None:
                header = cells
            else:
                rows.append(cells)
        else:
            notes.append(s)
    return header, rows, notes


def _parse_html(text):
    rows = []
    for chunk in re.findall(r"<tr[^>]*>(.*?)</tr>", text, flags=re.S | re.I):
        cells = []
        for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", chunk, flags=re.S | re.I):
            txt = re.sub(r"<br\s*/?>", " ", cell, flags=re.I)
            txt = html.unescape(_TAG.sub("", txt))
            cells.append(_WS.sub(" ", txt).strip())
        if cells:
            rows.append(cells)
    notes = []
    cap = re.search(r"<caption[^>]*>(.*?)</caption>", text, flags=re.S | re.I)
    if cap:
        notes.append(_WS.sub(" ", html.unescape(_TAG.sub("", cap.group(1)))).strip())
    return rows, notes


def _parse_fixed_width(text):
    header, rows, notes = None, [], []
    for line in text.splitlines():
        if not line.strip():
            continue
        cells = [c.strip() for c in re.split(r"\s{2,}", line.strip())]
        if len(cells) < 2:
            cells = line.split()
        if len(cells) < 2:
            notes.append(line.strip())
            continue
        if header is None:
            header = cells
        else:
            rows.append(cells)
    return header, rows, notes


def _from_records(records):
    header = []
    for rec in records:
        for k in rec:
            if str(k) not in header:
                header.append(str(k))
    rows = [[_cell_text(rec.get(k, rec.get(str(k)))) for k in header] for rec in records]
    return header, rows


def _parse_json_obj(obj):
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            return _from_records(obj)
        if obj and all(isinstance(x, (list, tuple)) for x in obj):
            rows = _clean_rows(obj)
            if len(rows) >= 2 and all(re.search(r"[A-Za-z]", c) for c in rows[0]):
                return rows[0], rows[1:]
            return [f"col-{j + 1}" for j in range(len(rows[0]))], rows
        raise FigError("JSON table: expected a list of objects or a list of rows")
    if isinstance(obj, dict):
        if isinstance(obj.get("columns"), list) and isinstance(obj.get("rows"), list):
            header = [str(c) for c in obj["columns"]]
            rows = _clean_rows(obj["rows"])
            return header, rows
        if isinstance(obj.get("header"), list) and isinstance(obj.get("rows"), list):
            header = [str(c) for c in obj["header"]]
            rows = _clean_rows(obj["rows"])
            return header, rows
        for key in ("data", "records", "table", "results", "values", "rows"):
            if key in obj:
                try:
                    return _parse_json_obj(obj[key])
                except FigError:
                    continue
        raise FigError("JSON table: object needs columns/rows, header/rows or a data list")
    raise FigError("JSON table: expected an object or list at the top level")


def _build(source, fmt, header, rows, notes=None):
    header = [str(h).strip() for h in (header or [])]
    out_rows = []
    for r in rows or []:
        cells = [("" if c is None else str(c)).strip() for c in r]
        if len(cells) < len(header):
            cells = cells + [""] * (len(header) - len(cells))
        elif len(cells) > len(header):
            header = header + [f"col-{len(header) + k + 1}" for k in range(len(cells) - len(header))]
        out_rows.append(cells)
    if not header:
        raise FigError(f"{source}: no table header was found")
    if not out_rows:
        raise FigError(f"{source}: header found but no data rows")
    return {"source": str(source), "format": fmt, "header": header, "rows": out_rows,
            "notes": list(notes or []), "n_rows": len(out_rows), "n_cols": len(header)}


def load_table(path, fmt=None):
    """Load a table file and normalise it to header + string rows."""
    p = Path(path)
    if not p.exists():
        raise FigError(f"table file not found: {path}")
    text = _read_text(p)
    ext = p.suffix.lower()
    head = text.lstrip()[:200].lower()
    if fmt is None:
        if ext == ".json":
            fmt = "json"
        elif ext == ".jsonl":
            fmt = "jsonl"
        elif ext in (".html", ".htm"):
            fmt = "html"
        elif ext in (".md", ".markdown"):
            fmt = "markdown"
        elif ext in (".tsv", ".tab"):
            fmt = "tsv"
        elif ext == ".csv":
            fmt = "csv"
        elif head.startswith("{") or head.startswith("["):
            fmt = "json"
        elif "<table" in head or "<tr" in head:
            fmt = "html"
        else:
            lines = text.splitlines()
            has_pipe = any("|" in l and l.count("|") >= 2 for l in lines[:10])
            first = lines[0] if lines else ""
            fmt = "pipe" if has_pipe else ("tsv" if "\t" in first else "auto")
    fmt = fmt.lower()
    if fmt == "json":
        try:
            obj = json.loads(text)
        except json.JSONDecodeError as exc:
            raise FigError(f"{path}: invalid JSON ({exc})")
        header, rows = _parse_json_obj(obj)
        return _build(path, "json", header, rows)
    if fmt == "jsonl":
        recs = []
        for ln, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise FigError(f"{path}: invalid JSONL at line {ln} ({exc})")
            if not isinstance(obj, dict):
                raise FigError(f"{path}: JSONL line {ln} is not an object")
            recs.append(obj)
        header, rows = _from_records(recs)
        return _build(path, "jsonl", header, rows)
    if fmt == "html":
        rows, notes = _parse_html(text)
        if not rows:
            raise FigError(f"{path}: no <tr> rows found in HTML")
        return _build(path, "html", rows[0], rows[1:], notes)
    if fmt in ("markdown", "md", "pipe"):
        header, rows, notes = _parse_markdown(text)
        if header is None:
            header, rows, notes = _parse_fixed_width(text)
            fmt = "fixed"
        return _build(path, "markdown" if fmt != "fixed" else "fixed", header, rows, notes)
    if fmt in ("tsv", "tab"):
        rows = _split_delimited(text, "\t")
        return _build(path, "tsv", rows[0], rows[1:])
    if fmt == "csv":
        delim = _detect_delim(text)
        rows = _split_delimited(text, delim)
        return _build(path, "csv" if delim == "," else ("semicolon" if delim == ";" else "tsv"), rows[0], rows[1:])
    if fmt == "fixed":
        header, rows, notes = _parse_fixed_width(text)
        return _build(path, "fixed", header, rows, notes)
    if fmt == "auto":
        if any(_PIPE_SEP.match(l.strip()) for l in text.splitlines()):
            header, rows, notes = _parse_markdown(text)
            return _build(path, "markdown", header, rows, notes)
        delim = _detect_delim(text)
        rows = _split_delimited(text, delim)
        if rows and max(len(r) for r in rows) >= 2:
            return _build(path, "csv", rows[0], rows[1:])
        header, rows, notes = _parse_fixed_width(text)
        return _build(path, "fixed", header, rows, notes)
    raise FigError(f"{path}: unsupported table format {fmt!r}")


_NUM = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?|[+-]?\.\d+(?:[eE][+-]?\d+)?"
_NUM_UNIT = re.compile(r"^\s*(" + _NUM + r")\s*(.*)$")
_PAREN = re.compile(r"\(([^()]*)\)")
_FOOT = re.compile(r"[\*\u2020\u2021\u00a7\u00b6#\u00b9\u00b2\u00b3\u2070-\u2079]+$")
_MISSING = {"", "-", "--", "---", "\u2014", "\u2013", "\u2212", "na", "n/a", "n/a.", "nan", "null", "none",
            "nd", "n.d.", "n.d", "nr", "n.r.", "n.r", "?", "??", "...", "\u2026", "no data", "missing", "bdl"}


def _qualifier(text):
    t = text.lstrip()
    for prefix, norm in (("<=", "<="), ("\u2264", "<="), (">=", ">="), ("\u2265", ">="),
                         ("<", "<"), (">", ">"), ("~", "~"), ("\u2248", "~"), ("\u223c", "~"),
                         ("ca.", "~"), ("ca ", "~"), ("approx.", "~"), ("approx ", "~")):
        if t.startswith(prefix):
            return norm, t[len(prefix):].strip()
    return None, t


def parse_cell(raw):
    """Parse one printed table cell into value / sigma / unit / qualifier / interval."""
    raw_s = "" if raw is None else str(raw)
    s = normalize_fullwidth(raw_s).strip()
    out = {"raw": raw_s, "value": None, "sigma": None, "unit": None, "unit_canonical": None,
           "qualifier": None, "interval": None, "missing": False, "footnote": None,
           "note": None, "n": None, "percent": False}
    if s.lower() in _MISSING or re.fullmatch(r"[-.\u2013\u2014\u2212]+", s):
        out["missing"] = True
        return out
    notes = []
    for grp in _PAREN.findall(s):
        g = grp.strip()
        if not g:
            continue
        mn = re.match(r"^n\s*=\s*(\d+)$", g, flags=re.I)
        if mn:
            out["n"] = int(mn.group(1))
            continue
        mi = re.match(r"^(" + _NUM + r")\s*[,;]\s*(" + _NUM + r")\s*$", g)
        if mi:
            lo, hi = parse_number(mi.group(1), "interval bound"), parse_number(mi.group(2), "interval bound")
            out["interval"] = [min(lo, hi), max(lo, hi)]
            continue
        notes.append(g)
    s = _PAREN.sub(" ", s).strip()
    fm = _FOOT.search(s)
    if fm:
        out["footnote"] = fm.group(0)
        s = s[:fm.start()].strip()
    q, s2 = _qualifier(s)
    if q:
        out["qualifier"] = q
        s = s2
    parts = re.split(r"\u00b1|\+/-|\+-", s)
    if len(parts) == 2:
        left, right = parts[0].strip(), parts[1].strip()
    else:
        left, right = s.strip(), None
    interval_text = None
    for sep in (" to ", " \u2013 ", " \u2014 ", " - ", " ; "):
        if sep in left and right is None:
            a_txt, b_txt = left.split(sep, 1)
            if _NUM_UNIT.match(a_txt) and _NUM_UNIT.match(b_txt):
                interval_text = (a_txt.strip(), b_txt.strip())
            break
    if interval_text:
        a_txt, b_txt = interval_text
        ma, mb = _NUM_UNIT.match(a_txt), _NUM_UNIT.match(b_txt)
        lo, hi = parse_number(ma.group(1), "interval bound"), parse_number(mb.group(1), "interval bound")
        out["interval"] = [min(lo, hi), max(lo, hi)]
        unit = ma.group(2).strip() or None
        if unit:
            out["unit"] = unit
        if notes:
            out["note"] = "; ".join(notes)
        _finish_unit(out)
        return out
    m = _NUM_UNIT.match(left)
    if not m:
        out["note"] = "; ".join(notes + ["unparsed cell text"]) if notes else "unparsed cell text"
        out["unit"] = None
        return out
    out["value"] = parse_number(m.group(1), "table cell value")
    unit = m.group(2).strip() or None
    if right is not None:
        ms = _NUM_UNIT.match(right)
        if ms:
            out["sigma"] = parse_number(ms.group(1), "table cell sigma")
            ru = ms.group(2).strip() or None
            if ru:
                if unit is None:
                    unit = ru
                elif ru != unit:
                    notes.append(f"sigma unit {ru!r} differs from value unit {unit!r}")
    if unit is None and notes:
        for i, g in enumerate(list(notes)):
            if re.fullmatch(r"[A-Za-z\u00b5\u03bc\u00b0%/]{1,8}", g):
                unit = g
                notes.pop(i)
                break
    out["unit"] = unit
    if notes:
        out["note"] = "; ".join(notes)
    _finish_unit(out)
    return out


def _finish_unit(out):
    unit = out.get("unit")
    if not unit:
        return
    u = unit.strip()
    if u == "%":
        out["unit"] = "%"
        out["unit_canonical"] = "%"
        out["percent"] = True
        return
    out["unit"] = u
    try:
        out["unit_canonical"] = canonical_unit(u)
    except FigError:
        prev = out.get("note")
        msg = f"unit {u!r} is not in the unit table"
        out["note"] = f"{prev}; {msg}" if prev else msg


def find_cell(table, row_key, col_key=None):
    """Locate a cell by row label (first column) and column header, then parse it."""
    header = [str(h) for h in table.get("header") or []]
    rows = [list(r) for r in table.get("rows") or []]
    if not header or not rows:
        raise FigError("table has no header or no rows")
    rk = str(row_key).strip()
    ck = str(col_key).strip() if col_key is not None else None
    col_idx = None
    if ck is not None:
        for j, h in enumerate(header):
            if h.strip() == ck:
                col_idx = j
                break
        if col_idx is None:
            hits = [j for j, h in enumerate(header) if ck.lower() in h.lower()]
            if len(hits) == 1:
                col_idx = hits[0]
            elif len(hits) > 1:
                raise FigError(f"column {col_key!r} matches several headers: {[header[j] for j in hits]}")
        if col_idx is None:
            raise FigError(f"column {col_key!r} not found; available columns: {header}")
    row_idx = None
    for i, r in enumerate(rows):
        if r and str(r[0]).strip() == rk:
            row_idx = i
            break
    if row_idx is None:
        hits = [i for i, r in enumerate(rows) if r and rk.lower() in str(r[0]).lower()]
        if len(hits) == 1:
            row_idx = hits[0]
        elif len(hits) > 1:
            raise FigError(f"row label {row_key!r} matches several rows: {[rows[i][0] for i in hits]}")
    if row_idx is None:
        raise FigError(f"row {row_key!r} not found; available row labels: {[r[0] for r in rows][:25]}")
    if col_idx is None:
        col_idx = 1 if len(header) > 1 else 0
    row = rows[row_idx]
    raw = row[col_idx] if col_idx < len(row) else ""
    parsed = parse_cell(raw)
    rlab = str(row[0]).strip()
    clab = str(header[col_idx]).strip()
    name = table.get("name") or table.get("source") or "table"
    return {"row": row_idx, "col": col_idx, "row_label": rlab, "col_label": clab, "raw": raw,
            "parsed": parsed, "table": table.get("name"), "source": table.get("source"),
            "locator": f"table {name}: row {rlab!r}, column {clab!r} (row index {row_idx + 1}, column index {col_idx + 1})"}


def as_table(obj, name=None):
    """Coerce a path, a normalised table dict or raw JSON rows into a table dict."""
    if isinstance(obj, dict) and isinstance(obj.get("header"), list) and isinstance(obj.get("rows"), list):
        t = dict(obj)
        t.setdefault("name", name or t.get("source") or "table")
        return t
    if isinstance(obj, str):
        t = load_table(obj)
        t["name"] = name or Path(obj).stem
        return t
    if isinstance(obj, (list, dict)):
        header, rows = _parse_json_obj(obj)
        t = _build(name or "table", "json", header, rows)
        t["name"] = name or "table"
        return t
    raise FigError("table entry must be a file path, a normalised table dict or JSON rows")


def _parse_cli(argv):
    pos, opts = [], {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            key = a[2:]
            if "=" in key:
                k, v = key.split("=", 1)
                opts[k] = v
            else:
                if i + 1 >= len(argv):
                    raise FigError(f"option --{key} needs a value")
                opts[key] = argv[i + 1]
                i += 1
        else:
            pos.append(a)
        i += 1
    return pos, opts


def main(argv=None):
    """CLI: tables --file T [--format F] [--out o.json] | tablecell --file T --row R [--col C] [--out o.json]."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__ or "usage: figtable.py tables|tablecell ...")
        return 0
    cmd = args[0]
    try:
        pos, opts = _parse_cli(args[1:])
        if cmd == "tables":
            if "file" not in opts:
                raise FigError("usage: tables --file <path> [--format F] [--out out.json]")
            t = load_table(opts["file"], opts.get("format"))
            t["name"] = t.get("name") or Path(opts["file"]).stem
            if opts.get("out"):
                write_json(opts["out"], t)
            preview = {"source": t["source"], "format": t["format"], "n_rows": t["n_rows"], "n_cols": t["n_cols"],
                       "header": t["header"], "rows": t["rows"][:6], "notes": t["notes"][:5]}
            print(json.dumps(preview, ensure_ascii=False))
            return 0
        if cmd == "tablecell":
            for k in ("file", "row"):
                if k not in opts:
                    raise FigError(f"tablecell: --{k} is required")
            t = load_table(opts["file"], opts.get("format"))
            t["name"] = t.get("name") or Path(opts["file"]).stem
            res = find_cell(t, opts["row"], opts.get("col"))
            if opts.get("out"):
                write_json(opts["out"], res)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        raise FigError(f"unknown command {cmd!r}; choose tables or tablecell")
    except FigError as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
