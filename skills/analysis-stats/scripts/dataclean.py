"""Data loading, type/unit inference and cleaning ledger for analysis-stats.

Pure standard library.  Every mutation of the input data is recorded in an
explicit ledger (missing, duplicates, outliers, sentinels, units, DB field
types) so that the report can be re-checked and re-run deterministically.

Row id convention (used in all ledgers):
  * CSV/TSV: 1-based physical line number, header = line 1, first data row = 2.
  * JSON records: 1-based record index (first record = 1).
  * SQLite: the table rowid (or 1-based scan index if WITHOUT ROWID).
"""
import csv
import hashlib
import json
import math
import re
import sqlite3
from pathlib import Path

import statlib as S

MISSING_TOKENS = {
    "", "na", "n/a", "nan", "null", "none", "nil", "?", "-", "--", "---",
    "#n/a", "#na", "missing", "unknown", "未知", "缺失", "缺", "无", "空", "—", "/",
}
SENTINEL_VALUES = (999.0, 9999.0, 99999.0, -999.0, -9999.0, -99999.0)
NUM_UNIT_RE = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([^\d\s].*?)?\s*$")
HEADER_UNIT_RE = re.compile(r"^(.*?)[\s_]*(?:\(([^()]+)\)|\[([^\[\]]+)\]|（([^（）]+)）)\s*$")
THOUSANDS_RE = re.compile(r"^[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
CATEGORICAL_HINTS = (
    "group", "grp", "class", "category", "cat", "type", "kind", "species", "variety",
    "cultivar", "treatment", "trt", "arm", "cohort", "sex", "gender", "stage", "grade",
    "batch", "site", "center", "label", "code", "status", "outcome_bin", "组", "组别",
    "分组", "类别", "品种", "处理", "类型", "性别", "等级", "批次",
)
ID_HINTS = ("id", "index", "idx", "编号", "序号", "sample_no", "rownum", "row_id", "case_no")
CONTINUOUS_HINTS = ("age", "height", "weight", "length", "width", "depth", "dose", "conc",
                    "temp", "time", "score", "value", "量", "值", "浓度", "温度", "时间", "年龄")

# factors to convert a unit into the canonical unit of its dimension
_MASS = {"ng": 1e-9, "ug": 1e-6, "µg": 1e-6, "mcg": 1e-6, "mg": 1e-3, "g": 1.0, "kg": 1e3}
_VOL = {"ul": 1e-6, "µl": 1e-6, "ml": 1e-3, "dl": 1e-1, "l": 1.0}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _norm_token(v):
    return str(v).strip().casefold() if v is not None else ""


def is_missing_value(v):
    return v is None or _norm_token(v) in MISSING_TOKENS


def _unit_ok(unit):
    """Accept a trailing unit token unless it looks like a date/time/range or garbage.

    Digits attached to letters or exponents (kg/m3, mg/m^3, cm2) are allowed; a remainder
    starting with - / : . or standalone numbers (2024-01-05, 12:30, 5/6) is rejected."""
    if not unit:
        return True
    if unit.startswith("^") or len(unit) > 16 or any(ch in ",;" for ch in unit):
        return False
    if re.match(r"^[\-+/.:]\s*\d", unit):
        return False
    parts = [p for p in re.split(r"[^0-9A-Za-z\u00b5\u03bc\u00b0%\u00b2\u00b3^]+", unit) if p]
    for p in parts:
        if any(ch.isdigit() for ch in p) and not any(ch.isalpha() for ch in p) and "^" not in unit:
            return False
    return True


def parse_number(value):
    """Return (float_value, unit, status).  status in {ok, missing, text}."""
    if value is None:
        return None, None, "missing"
    if isinstance(value, bool):
        return None, None, "text"
    if isinstance(value, (int, float)):
        f = float(value)
        return (f, "", "ok") if math.isfinite(f) else (None, None, "missing")
    s = str(value).strip()
    if s.casefold() in MISSING_TOKENS:
        return None, None, "missing"
    if THOUSANDS_RE.match(s):
        s = s.replace(",", "")
    m = NUM_UNIT_RE.match(s)
    if not m:
        return None, None, "text"
    unit = (m.group(2) or "").strip()
    if not _unit_ok(unit):
        return None, None, "text"
    try:
        f = float(m.group(1))
    except ValueError:
        return None, None, "text"
    if not math.isfinite(f):
        return None, None, "missing"
    return f, unit, "ok"


def _stable_float(v):
    """Round floats to result.json serialization precision (6 dp, or 6 sig digits below 1e-4).

    Analyses then run on exactly the values written to cleaned_data, so ties in rank tests are
    stable and verify_result.py can recompute every statistic from the stored records.
    """
    if v is None:
        return None
    f = float(v)
    if not math.isfinite(f):
        return None
    if f == 0.0:
        return 0.0
    a = abs(f)
    if a < 1e-4:
        return float("%.6g" % f)
    return round(f, 6)


def unit_factor(unit):
    """Return (dimension, factor_to_canonical) for a known unit, else (None, None).

    Canonical units: mass -> g, volume -> L, mass/volume -> g/L, mass/mass -> g/g.
    Plain 'U' or unknown tokens (e.g. 'U/mL', 'cells', '%') are not convertible.
    """
    u = unit.strip().replace("μ", "µ").replace(" ", "")
    low = u.lower()
    if low in _MASS:
        return "mass", _MASS[low]
    if low in _VOL:
        return "volume", _VOL[low]
    if "/" in u:
        num, den = u.split("/", 1)
        nl, dl = num.lower(), den.lower()
        if nl in _MASS and dl in _VOL:
            return "mass/volume", _MASS[nl] / _VOL[dl]
        if nl in _MASS and dl in _MASS:
            return "mass/mass", _MASS[nl] / _MASS[dl]
        if nl in _VOL and dl in _VOL:
            return "volume/volume", _VOL[nl] / _VOL[dl]
    return None, None


_UNIT_IN_MIXTURE = re.compile(r"^(kg|g|mg|µg|ug|ng)\s+in\s+a\s+m\^?3\s+mixture$", re.I)


def _normalize_unit_label(unit):
    """Compact verbose header unit labels: 'kg in a m^3 mixture' -> 'kg/m^3'; 'MPa, megapascals' -> 'MPa'."""
    u = str(unit).strip()
    m = _UNIT_IN_MIXTURE.match(u)
    if m:
        return "%s/m^3" % m.group(1)
    if "," in u:
        first, rest = u.split(",", 1)
        first, rest = first.strip(), rest.strip()
        if (first and len(first) <= 10 and " " not in first
                and re.fullmatch(r"[A-Za-z0-9µμ%/^0-9.\-]+", first)
                and re.fullmatch(r"[A-Za-z][A-Za-z\s\-]*", rest)):
            return first
    return u


def _sentinel_is_extreme(val, rest):
    """Only flag a sentinel code when it also lies outside the 1.5xIQR fences of the other values."""
    if len(rest) < 4:
        return True
    s = sorted(rest)
    q1 = S.quantile(s, 0.25)
    q3 = S.quantile(s, 0.75)
    iqr = q3 - q1
    if iqr <= 0:
        return val < q1 or val > q3
    return val < q1 - 1.5 * iqr or val > q3 + 1.5 * iqr


def split_header_unit(name):
    m = HEADER_UNIT_RE.match(str(name).strip())
    if not m:
        return str(name).strip(), None
    base = (m.group(1) or "").strip() or str(name).strip()
    unit = _normalize_unit_label((m.group(2) or m.group(3) or m.group(4) or "").strip())
    return base, (unit or None)


# --------------------------------------------------------------- loaders
def read_text(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1-replace"


def _sniff_delimiter(sample):
    line = ""
    for ln in sample.splitlines():
        if ln.strip():
            line = ln
            break
    counts = {d: line.count(d) for d in (",", "\t", ";", "|")}
    best = max(counts, key=lambda d: (counts[d], d == ","))
    return best if counts[best] > 0 else ","


def load_csv(path):
    text, enc = read_text(path)
    delim = _sniff_delimiter(text[:4096])
    reader = csv.reader(text.splitlines(), delimiter=delim)
    all_rows = [r for r in reader]
    if not all_rows:
        return [{"name": Path(path).stem, "kind": "csv", "path": str(path).replace("\\", "/"),
                 "columns": [], "raw_rows": [], "row_ids": [], "meta": {"encoding": enc, "delimiter": delim}}]
    header = [h.strip() if h is not None else "" for h in all_rows[0]]
    while header and header[-1] == "":
        header.pop()
    ncol = len(header)
    raw_rows, row_ids, empty_rows = [], [], 0
    for i, r in enumerate(all_rows[1:], start=2):
        if all(c.strip() == "" for c in r):
            empty_rows += 1
            continue
        cells = [c.strip() for c in r[:ncol]]
        if len(cells) < ncol:
            cells += [""] * (ncol - len(cells))
        raw_rows.append(cells)
        row_ids.append(i)
    # de-duplicate header names deterministically
    seen = {}
    cols = []
    for h in header:
        name = h or "col"
        if name in seen:
            seen[name] += 1
            name = "%s_%d" % (name, seen[name])
        else:
            seen[name] = 1
        cols.append(name)
    return [{"name": Path(path).stem, "kind": "csv", "path": str(path).replace("\\", "/"),
             "columns": cols, "raw_rows": raw_rows, "row_ids": row_ids,
             "meta": {"encoding": enc, "delimiter": delim, "blank_lines_skipped": empty_rows}}]


def _records_to_table(records, name, path):
    cols = []
    for rec in records:
        for k in rec.keys():
            if k not in cols:
                cols.append(str(k))
    rows = []
    for rec in records:
        row = []
        for c in cols:
            v = rec.get(c)
            row.append(None if v is None else str(v))
        rows.append(row)
    return {"name": name, "kind": "json", "path": str(path).replace("\\", "/"),
            "columns": cols, "raw_rows": rows, "row_ids": list(range(1, len(rows) + 1)),
            "meta": {"encoding": "utf-8", "row_id_convention": "1-based record index"}}


def load_json_file(path):
    text, enc = read_text(path)
    obj = json.loads(text)
    stem = Path(path).stem
    p = str(path).replace("\\", "/")
    if isinstance(obj, list):
        if obj and isinstance(obj[0], dict):
            t = _records_to_table(obj, stem, path)
            t["meta"]["encoding"] = enc
            return [t]
        return [{"name": stem, "kind": "json", "path": p, "columns": ["value"],
                 "raw_rows": [[None if v is None else str(v)] for v in obj],
                 "row_ids": list(range(1, len(obj) + 1)), "meta": {"encoding": enc}}]
    if isinstance(obj, dict):
        if "columns" in obj and "rows" in obj and isinstance(obj["rows"], list):
            cols = [str(c) for c in obj["columns"]]
            rows = [[None if v is None else str(v) for v in r] for r in obj["rows"]]
            return [{"name": str(obj.get("name", stem)), "kind": "json", "path": p, "columns": cols,
                     "raw_rows": rows, "row_ids": list(range(1, len(rows) + 1)), "meta": {"encoding": enc}}]
        for key in ("data", "records", "rows", "items", "values"):
            if key in obj and isinstance(obj[key], list) and (not obj[key] or isinstance(obj[key][0], dict)):
                t = _records_to_table(obj[key], stem, path)
                t["meta"]["encoding"] = enc
                return [t]
        list_vals = {k: v for k, v in obj.items() if isinstance(v, list)}
        scalar_vals = {k: v for k, v in obj.items() if not isinstance(v, (list, dict))}
        if list_vals and all(len(v) == len(next(iter(list_vals.values()))) for v in list_vals.values()):
            cols = list(list_vals.keys()) + list(scalar_vals.keys())
            n = len(next(iter(list_vals.values())))
            rows = []
            for i in range(n):
                row = [None if list_vals[c][i] is None else str(list_vals[c][i]) for c in list_vals]
                if scalar_vals:
                    row += [None if v is None else str(v) for v in scalar_vals.values()]
                rows.append(row)
            return [{"name": stem, "kind": "json", "path": p, "columns": cols, "raw_rows": rows,
                     "row_ids": list(range(1, n + 1)), "meta": {"encoding": enc}}]
        if scalar_vals:
            return [_records_to_table([scalar_vals], stem, path)]
    return []


def _sqlite_uri(path):
    return Path(path).resolve().as_uri() + "?mode=ro"


def _qident(name):
    return '"' + str(name).replace('"', '""') + '"'


def load_sqlite(path, table=None, max_tables=3):
    tables = []
    con = sqlite3.connect(_sqlite_uri(path), uri=True)
    try:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        if table:
            names = [n for n in names if n == table]
        for name in names[:max_tables]:
            cur = con.execute("SELECT * FROM %s" % _qident(name))
            cols = [d[0] for d in cur.description]
            info = list(con.execute("PRAGMA table_info(%s)" % _qident(name)))
            decl = {row[1]: (row[2] or "") for row in info}
            pk_cols = [row[1] for row in info if row[5]]
            raw_rows, row_ids = [], []
            try:
                rows = list(con.execute("SELECT rowid, * FROM %s ORDER BY rowid" % _qident(name)))
                has_rowid = True
                for r in rows:
                    row_ids.append(int(r[0]))
                    raw_rows.append([None if v is None else (v.hex() if isinstance(v, bytes) else str(v)) for v in r[1:]])
            except sqlite3.OperationalError:
                has_rowid = False
                for i, r in enumerate(cur.execute("SELECT * FROM %s" % _qident(name)), start=1):
                    row_ids.append(i)
                    raw_rows.append([None if v is None else (v.hex() if isinstance(v, bytes) else str(v)) for v in r])
            typeof_counts = {}
            for c in cols:
                tc = {}
                for t, cnt in con.execute(
                        "SELECT typeof(%s), COUNT(*) FROM %s GROUP BY 1" % (_qident(c), _qident(name))):
                    tc[str(t)] = int(cnt)
                typeof_counts[c] = tc
            ddl = con.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()
            tables.append({
                "name": name, "kind": "sqlite", "path": str(path).replace("\\", "/"),
                "columns": cols, "raw_rows": raw_rows, "row_ids": row_ids,
                "meta": {"encoding": "sqlite-utf8", "table": name, "declared_types": decl,
                         "primary_key": pk_cols, "rowid_available": has_rowid,
                         "typeof_counts": typeof_counts, "sql": (ddl[0] if ddl else None),
                         "row_id_convention": "rowid" if has_rowid else "1-based scan index"},
            })
    finally:
        con.close()
    return tables


def discover_tables(path, table=None):
    """Load one data file (csv/tsv/txt/json/db/sqlite/sqlite3) into raw tables."""
    suffix = Path(path).suffix.lower()
    if suffix in (".db", ".sqlite", ".sqlite3", ".db3"):
        return load_sqlite(path, table=table)
    if suffix == ".json":
        return load_json_file(path)
    return load_csv(path)


def name_tokens(name):
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name))
    return [t for t in re.split(r"[^0-9a-zA-Z\u4e00-\u9fff]+", s.lower()) if t]


_NON_ID_TAILS = ("acid", "acids", "oxid", "oxide", "lipid", "fluid", "valid", "solid",
                 "liquid", "rapid", "humid", "arid", "void", "squid", "avoid", "mid", "grid")


def looks_like_identifier_name(name):
    """True only when the name's trailing token is an id marker (id, sample_id, subject_id, 编号)."""
    raw = str(name)
    low = raw.strip().lower()
    if low in ("id", "index", "idx", "rowid", "rownum", "no", "num", "number", "row_id",
               "sample_no", "case_no", "编号", "序号", "sid", "pid", "uid", "gid", "tid",
               "eid", "cid", "fid", "oid", "qid", "xid"):
        return True
    if "编号" in raw or "序号" in raw:
        return True
    if re.fullmatch(r"id\d+", low) or low.startswith("unnamed"):
        return True
    toks = name_tokens(raw)
    if not toks:
        return False
    if len(toks) >= 2 and toks[-1] in ("id", "idx", "index", "no", "num", "number", "rowid", "rownum"):
        return True
    if len(toks) == 1:
        t = toks[0]
        if len(t) > 4 and t.endswith("id") and not t.endswith(_NON_ID_TAILS):
            return True
    return False


# ------------------------------------------------------------- inference
def infer_column(name, raw_values):
    """Infer role/unit for a column from its raw (string or None) values."""
    base, header_unit = split_header_unit(name)
    lname = str(name).casefold()
    nonmissing = [v for v in raw_values if not is_missing_value(v)]
    n = len(raw_values)
    n_ok = len(nonmissing)
    info = {"name": name, "base_name": base, "header_unit": header_unit, "n": n,
            "n_nonmissing": n_ok, "n_missing": n - n_ok, "role": "text", "unit": None,
            "numeric_ok": False, "units_seen": {}, "binary": False}
    if n_ok == 0:
        info["role"] = "empty"
        return info
    nums, units, statuses = [], [], []
    for v in raw_values:
        f, u, st = parse_number(v)
        nums.append(f)
        units.append(u)
        statuses.append(st)
    if all(st in ("ok", "missing") for st in statuses):
        info["numeric_ok"] = True
        info["parsed"] = nums
        info["parsed_units"] = units
        ucount = {}
        for u in units:
            if u is not None and u != "":
                ucount[u] = ucount.get(u, 0) + 1
        info["units_seen"] = ucount
        distinct = sorted({f for f in nums if f is not None})
        info["n_distinct"] = len(distinct)
        is_int_like = all(abs(f - round(f)) < 1e-9 for f in distinct)
        if len(distinct) <= 2 and set(distinct) <= {0.0, 1.0}:
            info["role"] = "numeric"
            info["binary"] = True
        elif (is_int_like and 2 <= len(distinct) <= 10
              and any(h in lname for h in CATEGORICAL_HINTS)
              and not any(h in lname for h in CONTINUOUS_HINTS)):
            info["role"] = "categorical"
        else:
            info["role"] = "numeric"
        return info
    # non-numeric column
    vals = [str(v).strip() for v in raw_values if not is_missing_value(v)]
    distinct = sorted(set(vals))
    info["n_distinct"] = len(distinct)
    info["values_preview"] = distinct[:12]
    if len(distinct) <= 1:
        info["role"] = "constant"
    elif looks_like_identifier_name(name) and len(distinct) >= max(8, 0.8 * n_ok):
        info["role"] = "identifier"
    elif len(distinct) > 0.9 * n_ok and n_ok >= 10:
        info["role"] = "identifier"
    elif len(distinct) <= 12 or (len(distinct) <= 30 and len(distinct) <= n_ok / 3.0):
        info["role"] = "categorical"
    else:
        info["role"] = "text"
    return info


def _quantile(sorted_x, p):
    return S.quantile(sorted_x, p)


def _outlier_scan(values_with_row):
    """values_with_row: list of (row_id, float).  Returns IQR / modified-z flags."""
    vals = sorted(v for _, v in values_with_row)
    n = len(vals)
    res = {"n": n, "n_iqr_15": 0, "n_extreme_3iqr": 0, "rows_iqr_15": [], "rows_extreme_3iqr": [],
           "n_modified_z": 0, "rows_modified_z": [], "extreme_values": [],
           "bounds_1.5iqr": None, "bounds_3iqr": None, "method": "flag_only"}
    if n < 4:
        return res
    q1, q3 = _quantile(vals, 0.25), _quantile(vals, 0.75)
    iqr = q3 - q1
    lo15, hi15 = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    lo3, hi3 = q1 - 3.0 * iqr, q3 + 3.0 * iqr
    res["bounds_1.5iqr"] = [lo15, hi15]
    res["bounds_3iqr"] = [lo3, hi3]
    med = _quantile(vals, 0.5)
    absdev = sorted(abs(v - med) for v in vals)
    mad = _quantile(absdev, 0.5)
    for rid, v in values_with_row:
        if iqr > 0 and (v < lo15 or v > hi15):
            res["n_iqr_15"] += 1
            res["rows_iqr_15"].append(rid)
        if iqr > 0 and (v < lo3 or v > hi3):
            res["n_extreme_3iqr"] += 1
            res["rows_extreme_3iqr"].append(rid)
            res["extreme_values"].append({"row": rid, "value": v})
        if mad > 0 and abs(0.6745 * (v - med) / mad) > 3.5:
            res["n_modified_z"] += 1
            res["rows_modified_z"].append(rid)
    return res


def _dedup(raw_rows, row_ids, columns):
    seen = {}
    keep_idx, removed = [], []
    for i, (row, rid) in enumerate(zip(raw_rows, row_ids)):
        key = tuple(None if is_missing_value(c) else str(c).strip() for c in row)
        if key in seen:
            removed.append({"row": rid, "duplicate_of": seen[key]})
        else:
            seen[key] = rid
            keep_idx.append(i)
    return keep_idx, removed


def analyze_table(table, options=None):
    """Clean one raw table and return records + full ledger."""
    options = options or {}
    remove_dups = options.get("remove_duplicates", True)
    cols = table["columns"]
    raw_rows = table["raw_rows"]
    row_ids = table["row_ids"]
    n_input = len(raw_rows)
    keep_idx, dup_removed = _dedup(raw_rows, row_ids, cols)
    if not remove_dups:
        keep_idx = list(range(n_input))
    rows = [raw_rows[i] for i in keep_idx]
    rids = [row_ids[i] for i in keep_idx]

    col_infos, typed_cols, outliers, sentinels, missing_ledger = [], {}, {}, {}, {}
    db_fields = {}
    meta = table.get("meta", {})
    for ci, cname in enumerate(cols):
        raw_col = [r[ci] for r in rows]
        info = infer_column(cname, raw_col)
        # missing ledger
        tok_count = {}
        for v in raw_col:
            if is_missing_value(v):
                tok = "<null>" if v is None else (str(v).strip() or "<empty>")
                tok_count[tok] = tok_count.get(tok, 0) + 1
        missing_ledger[cname] = {"n_missing": info["n_missing"], "n": info["n"], "tokens": tok_count}
        unit_ledger = None
        if info["numeric_ok"]:
            parsed = info["parsed"]
            units = info["parsed_units"]
            ucount = info["units_seen"]
            target_unit = info.get("header_unit")
            conv = None
            values = []
            if ucount:
                # choose canonical display unit: header unit if convertible & consistent,
                # else the most frequent observed unit
                distinct_units = list(ucount.keys())
                dims = {u: unit_factor(u) for u in distinct_units}
                convertible = all(d[0] is not None for d in dims.values())
                if len(distinct_units) > 1 and convertible and len({d[0] for d in dims.values()}) == 1:
                    dim = dims[distinct_units[0]][0]
                    if target_unit and unit_factor(target_unit)[0] == dim:
                        disp = target_unit
                    else:
                        disp = sorted(distinct_units, key=lambda u: (-ucount[u], u))[0]
                    f_disp = unit_factor(disp)[1]
                    conv = []
                    for f, u in zip(parsed, units):
                        if f is None:
                            values.append(None)
                        else:
                            uu = u if u else disp
                            fac = unit_factor(uu)[1] if unit_factor(uu)[0] == dim else f_disp
                            values.append(f * fac / f_disp)
                            if uu != disp:
                                conv.append({"from": uu, "to": disp})
                    # deduplicate conversion log
                    uniq = sorted({(c["from"], c["to"]) for c in conv})
                    unit_ledger = {"display_unit": disp, "dimension": dim, "units_seen": ucount,
                                   "conversions": [{"from": a, "to": b} for a, b in uniq],
                                   "n_values_converted": len(conv), "status": "converted"}
                    unit = disp
                elif len(distinct_units) > 1:
                    # mixed, non-convertible units: keep raw numbers, flag for manual review
                    values = list(parsed)
                    unit = None
                    unit_ledger = {"display_unit": None, "units_seen": ucount, "status": "mixed_incompatible",
                                   "note": "列内存在不可互换的单位，未做换算，仅保留原始数值，需人工确认口径"}
                else:
                    only = distinct_units[0]
                    values = list(parsed)
                    if target_unit and target_unit != only:
                        d1, d2 = unit_factor(only), unit_factor(target_unit)
                        if d1[0] is not None and d1[0] == d2[0]:
                            fac = d1[1] / d2[1]
                            values = [None if f is None else f * fac for f in parsed]
                            unit_ledger = {"display_unit": target_unit, "dimension": d1[0],
                                           "units_seen": ucount, "n_values_converted": info["n_nonmissing"],
                                           "conversions": [{"from": only, "to": target_unit}],
                                           "status": "converted"}
                            unit = target_unit
                        else:
                            unit = only
                            unit_ledger = {"display_unit": only, "units_seen": ucount, "status": "observed_only"}
                    else:
                        unit = only
                        unit_ledger = {"display_unit": only, "units_seen": ucount, "status": "observed_only"}
            else:
                values = list(parsed)
                unit = target_unit
                if target_unit:
                    unit_ledger = {"display_unit": target_unit, "units_seen": {}, "source": "column_header",
                                   "status": "header_unit_only"}
            info["unit"] = unit
            if info["role"] == "categorical":
                # 数值编码的分类列（如 class=1/2/3）统一转为标签字符串，避免出现 "1.0"
                typed_cols[cname] = [None if v is None else (str(int(round(v))) if abs(v - round(v)) < 1e-9 else str(v))
                                     for v in values]
            else:
                values = [_stable_float(v) for v in values]
                typed_cols[cname] = values
            # numeric outliers / sentinels
            if info["role"] == "numeric":
                vwr = [(rid, v) for rid, v in zip(rids, values) if v is not None]
                outliers[cname] = _outlier_scan(vwr)
                sent = []
                for val in SENTINEL_VALUES:
                    hits = [rid for rid, v in vwr if v == val]
                    if not hits:
                        continue
                    rest = [v for _, v in vwr if v != val]
                    rest_ns = [v for v in rest if v not in SENTINEL_VALUES]
                    base_vals = rest_ns if len(rest_ns) >= 4 else rest
                    if _sentinel_is_extreme(val, base_vals):
                        sent.append({"value": val, "rows": hits[:20], "count": len(hits),
                                     "rule": "exact_sentinel_code_and_extreme_vs_rest"})
                neg = [(rid, v) for rid, v in vwr if v < 0]
                if neg and len(neg) <= max(1, 0.05 * len(vwr)) and all(v == -1 for _, v in neg):
                    vals_nonneg = [v for _, v in vwr if v >= 0]
                    if vals_nonneg and sum(1 for v in vals_nonneg if v > 0) >= 0.8 * len(vals_nonneg):
                        sent.append({"value": -1.0, "rows": [rid for rid, _ in neg][:20],
                                     "count": len(neg), "note": "疑似用 -1 表示缺失的哨兵值"})
                sentinels[cname] = sent
            col_infos.append({k: v for k, v in info.items()
                              if k not in ("parsed", "parsed_units")})
        else:
            vals = [None if is_missing_value(v) else str(v).strip() for v in raw_col]
            typed_cols[cname] = vals
            if info["role"] in ("categorical", "constant"):
                freq = {}
                for v in vals:
                    if v is not None:
                        freq[v] = freq.get(v, 0) + 1
                info["frequencies"] = dict(sorted(freq.items(), key=lambda kv: (-kv[1], kv[0])))
            col_infos.append({k: v for k, v in info.items()
                              if k not in ("parsed", "parsed_units")})
        col_infos[-1]["unit_ledger"] = unit_ledger
        # DB field ledger
        if table.get("kind") == "sqlite":
            decl = (meta.get("declared_types") or {}).get(cname, "")
            tc = (meta.get("typeof_counts") or {}).get(cname, {})
            text_n = tc.get("text", 0) + tc.get("blob", 0)
            coerced = info["n_nonmissing"] if info["numeric_ok"] and text_n > 0 else 0
            status = "consistent"
            notes = []
            if info["numeric_ok"] and ("TEXT" in decl.upper() or "CHAR" in decl.upper() or "CLOB" in decl.upper()):
                status = "declared_text_parsed_numeric"
                notes.append("列声明为文本类型但内容可解析为数值，已按数值处理并计入 numeric_as_text")
            if info["numeric_ok"] and tc.get("text", 0) > 0 and tc.get("real", 0) + tc.get("integer", 0) > 0:
                status = "mixed_storage_classes"
                notes.append("同一列混存数值与文本（例如数值带单位后缀），已统一解析为数值")
            if not info["numeric_ok"] and any(k in decl.upper() for k in ("INT", "REAL", "NUM", "DEC")):
                status = "declared_numeric_parsed_text"
                notes.append("列声明为数值类型但存在不可解析的文本，按分类/文本处理")
            if tc.get("null", 0) > 0 and "NOT NULL" in (meta.get("sql") or "").upper():
                notes.append("DDL 含 NOT NULL 约束，但实际存在 NULL")
            db_fields[cname] = {"declared_type": decl, "typeof_counts": tc,
                                "numeric_parsed_from_text": coerced, "status": status, "notes": notes}

    records = []
    for ri, rid in enumerate(rids):
        rec = {"_row": rid}
        for cname in cols:
            rec[cname] = typed_cols[cname][ri]
        records.append(rec)
    accounting = {"n_rows_input": n_input, "n_exact_duplicates_removed": n_input - len(rows),
                  "n_rows_after_dedup": len(rows), "n_rows_analyzed": len(rows),
                  "formula": "n_rows_analyzed = n_rows_input - n_exact_duplicates_removed"}
    ledger = {
        "row_id_convention": meta.get("row_id_convention",
                                      "CSV: 1-based physical line number (header=1); JSON: 1-based record index"),
        "duplicates": {"rule": "all columns equal after whitespace strip and missing-token normalization; keep first occurrence",
                       "n_exact_duplicate_rows": len(dup_removed), "removed": dup_removed,
                       "action": "removed_in_primary" if remove_dups else "kept_by_option"},
        "missing": missing_ledger,
        "missing_rule": "tokens matched case-insensitively to a fixed list (NA, N/A, NaN, NULL, None, ?, -, empty, 未知, 缺失, ...); never imputed, never zero-filled; analyses use complete cases per variable",
        "outliers": outliers,
        "outlier_policy": "flagged only, not removed from primary analysis; rows beyond 3xIQR are re-checked in sensitivity analysis",
        "sentinels": sentinels,
        "sentinel_policy": "候选哨兵码（999/9999/99999/±999 等）仅在同时落在其余取值 1.5×IQR 围栏之外时才标记为疑似哨兵（避免把真实测量范围内的 999 等误报）；-1 缺失码规则另见各列 note",
        "constant_columns": [c["name"] for c in col_infos if c["role"] == "constant"],
        "identifier_columns": [c["name"] for c in col_infos if c["role"] == "identifier"],
        "units": {c["name"]: c.get("unit_ledger") for c in col_infos if c.get("unit_ledger")},
    }
    if db_fields:
        ledger["db_fields"] = {"table": meta.get("table"), "sql": meta.get("sql"),
                               "rowid_available": meta.get("rowid_available"),
                               "columns": db_fields,
                               "numeric_as_text_total": sum(v["numeric_parsed_from_text"] for v in db_fields.values())}
    return {"name": table["name"], "kind": table["kind"], "path": table.get("path"),
            "encoding": meta.get("encoding"),
            "n_rows_input": n_input, "n_rows": len(records), "n_cols": len(cols),
            "columns": col_infos, "column_names": cols, "records": records,
            "cleaning": ledger, "accounting": accounting}
