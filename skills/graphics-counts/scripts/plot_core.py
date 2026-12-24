"""Deterministic statistics core for biological sample counts and error bars.

Standard library only (Python 3.10+). Implements the design.json contract:
filter groups, strip whitespace, parse missing values, aggregate technical
replicates (linear arithmetic mean, log10 mean), drop incomplete paired
individuals, count n per group, compute mean and SD/SEM/CI95 (Student t
quantile) and build the English caption.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import sys
from pathlib import Path

MISSING_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-"}
ERROR_BAR_CHOICES = ("SD", "SEM", "CI95")
SCALE_CHOICES = ("linear", "log")
MINUS_SIGNS = {"\u2212": "-", "\u2013": "-", "\u2014": "-"}
_THOUSANDS_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][+-]?\d+)?$")
ERROR_BAR_ALIASES = {
    "SD": "SD", "STD": "SD", "STDEV": "SD", "SDEV": "SD", "SAMPLESD": "SD",
    "STANDARDDEVIATION": "SD",
    "SEM": "SEM", "SE": "SEM", "STDERR": "SEM", "STANDARDERROR": "SEM",
    "STANDARDERROROFMEAN": "SEM",
    "CI95": "CI95", "95CI": "CI95", "95%CI": "CI95", "CI95%": "CI95", "CI": "CI95",
    "CONFIDENCEINTERVAL": "CI95", "95%CONFIDENCEINTERVAL": "CI95",
}
SCALE_ALIASES = {
    "linear": "linear", "lin": "linear", "arithmetic": "linear", "arithmeticmean": "linear",
    "log": "log", "log10": "log", "logarithmic": "log", "logscale": "log",
    "log10scale": "log", "logtransformed": "log",
}
EMPTY_TOKENS = {"", "na", "n/a", "nan", "null", "none", ".", "-"}


class DesignError(ValueError):
    """Raised when design.json or raw.csv is missing or has an invalid field."""


def _as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "yes", "y", "1"}:
        return True
    if text in {"false", "no", "n", "0", ""}:
        return False
    raise DesignError("paired must be true or false, got %r" % (value,))


def normalize_design(raw):
    if not isinstance(raw, dict):
        raise DesignError("design must be a JSON object")
    columns = raw.get("columns")
    if not isinstance(columns, dict):
        raise DesignError("design.columns must be an object")
    clean_cols = {}
    for key in ("group", "unit", "value", "technical"):
        value = columns.get(key)
        if value is None:
            clean_cols[key] = None
        elif isinstance(value, str):
            text = value.strip()
            if not text or (key == "technical" and text.lower() in EMPTY_TOKENS):
                clean_cols[key] = None
            else:
                clean_cols[key] = text
        else:
            raise DesignError("design.columns.%s must be a column name or null" % key)
    for key in ("group", "unit", "value"):
        if not clean_cols[key]:
            raise DesignError("design.columns.%s is required" % key)
    if len({clean_cols["group"], clean_cols["unit"], clean_cols["value"]}) != 3:
        raise DesignError("design.columns group, unit and value must be different columns")
    if clean_cols["technical"] in {clean_cols["group"], clean_cols["unit"], clean_cols["value"]}:
        raise DesignError("design.columns.technical must differ from group/unit/value")

    raw_groups = raw.get("groups")
    if not isinstance(raw_groups, list) or not raw_groups:
        raise DesignError("design.groups must be a non-empty list")
    groups, seen = [], set()
    for item in raw_groups:
        if not isinstance(item, str) or not item.strip():
            raise DesignError("design.groups entries must be non-empty strings")
        name = item.strip()
        if name not in seen:
            seen.add(name)
            groups.append(name)

    raw_err = raw.get("error_bar", raw.get("errorbar", raw.get("error")))
    err_key = str(raw_err if raw_err is not None else "").strip().upper()
    err_key = err_key.replace(" ", "").replace("_", "").replace("-", "")
    if err_key not in ERROR_BAR_ALIASES:
        raise DesignError("design.error_bar must be SD, SEM or CI95, got %r" % (raw_err,))
    error_bar = ERROR_BAR_ALIASES[err_key]

    raw_scale = raw.get("scale")
    scale_key = str(raw_scale if raw_scale is not None else "").strip().lower()
    scale_key = scale_key.replace(" ", "").replace("_", "").replace("-", "")
    if scale_key not in SCALE_ALIASES:
        raise DesignError("design.scale must be linear or log, got %r" % (raw_scale,))
    scale = SCALE_ALIASES[scale_key]

    y_label = raw.get("y_label", raw.get("ylabel", raw.get("y_axis_label")))
    y_label = str(y_label).strip() if y_label is not None else ""
    if not y_label:
        y_label = clean_cols["value"]
    unit_name = raw.get("unit_name", raw.get("unit_label"))
    unit_name = str(unit_name).strip() if unit_name is not None else ""
    if not unit_name:
        unit_name = "samples"

    width_cm = raw.get("width_cm", raw.get("figure_width_cm", 8.3))
    try:
        width_cm = float(width_cm)
    except (TypeError, ValueError):
        raise DesignError("design.width_cm must be a number, got %r" % (raw.get("width_cm"),))
    if not math.isfinite(width_cm) or width_cm <= 0:
        raise DesignError("design.width_cm must be a positive number")

    return {
        "columns": clean_cols,
        "groups": groups,
        "paired": _as_bool(raw.get("paired"), False),
        "error_bar": error_bar,
        "scale": scale,
        "y_label": y_label,
        "unit_name": unit_name,
        "width_cm": width_cm,
    }


def load_design(design):
    if isinstance(design, dict):
        raw = design
    else:
        path = Path(design)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError as exc:
            raise DesignError("cannot read design file %s: %s" % (path.name, exc))
        except UnicodeDecodeError:
            raise DesignError("design file is not valid UTF-8")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DesignError("design file is not valid JSON: %s" % exc)
    return normalize_design(raw)


def parse_value(raw):
    """Return (value, status) where status is 'ok', 'missing' or 'invalid'."""
    if raw is None:
        return None, "missing"
    text = str(raw).strip()
    if text.lower() in MISSING_TOKENS:
        return None, "missing"
    for ch, repl in MINUS_SIGNS.items():
        if ch in text:
            text = text.replace(ch, repl)
    if text.lower() in MISSING_TOKENS:
        return None, "missing"
    if "," in text and _THOUSANDS_RE.match(text):
        text = text.replace(",", "")
    try:
        value = float(text)
    except ValueError:
        return None, "invalid"
    if not math.isfinite(value):
        return None, "missing"
    return value, "ok"


def _parse_rows(text, delimiter):
    return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))


def read_table(raw_path):
    path = Path(raw_path)
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise DesignError("cannot read CSV file %s: %s" % (path.name, exc))
    except UnicodeDecodeError:
        raise DesignError("CSV file is not valid UTF-8")
    text = text.replace("\x00", "")
    try:
        rows = _parse_rows(text, ",")
    except csv.Error as exc:
        raise DesignError("CSV file could not be parsed: %s" % exc)
    if rows and len(rows[0]) == 1:
        cell = rows[0][0]
        for delimiter in (";", "\t"):
            if delimiter in cell:
                try:
                    retry = _parse_rows(text, delimiter)
                except csv.Error:
                    continue
                if retry and len(retry[0]) > 1:
                    rows = retry
                    break
    if not rows:
        raise DesignError("CSV file is empty")
    header = [cell.strip() for cell in rows[0]]
    index = {}
    for pos, name in enumerate(header):
        if name and name not in index:
            index[name] = pos
    body = []
    for row in rows[1:]:
        if not any(str(cell).strip() for cell in row):
            continue
        body.append(row)
    return header, index, body


_T_CACHE = {}


def t_critical(df, conf=0.95):
    """Two-sided Student t critical value for df degrees of freedom."""
    if df < 1:
        raise DesignError("degrees of freedom must be >= 1")
    key = (int(df), float(conf))
    if key not in _T_CACHE:
        _T_CACHE[key] = _t_critical(key[0], key[1])
    return _T_CACHE[key]


def _t_critical(df, conf):
    alpha = 1.0 - conf
    a = 0.5 * df
    b = 0.5
    target = alpha  # I_{df/(df+t^2)}(df/2, 1/2) equals alpha at the two-sided critical t

    def tail(t):
        x = df / (df + t * t)
        return _betainc(a, b, x)

    lo, hi = 0.0, 1.0
    while tail(hi) > target and hi < 1e9:
        hi *= 2.0
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        if tail(mid) > target:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-13 * max(1.0, hi):
            break
    return 0.5 * (lo + hi)


def _betacf(a, b, x):
    max_iter, eps, fpmin = 400, 3e-15, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betainc(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_bt = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
              + a * math.log(x) + b * math.log1p(-x))
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def compute(raw_path, design):
    d = load_design(design)
    cols = d["columns"]
    header, index, body = read_table(raw_path)
    needed = [cols["group"], cols["unit"], cols["value"]]
    if cols["technical"]:
        needed.append(cols["technical"])
    missing_cols = [name for name in needed if name not in index]
    if missing_cols:
        raise DesignError("CSV is missing required columns: %s" % ", ".join(missing_cols))

    gi = index[cols["group"]]
    ui = index[cols["unit"]]
    vi = index[cols["value"]]
    group_set = set(d["groups"])
    log_mode = d["scale"] == "log"

    buckets = {}
    dropped = {"other_group_rows": 0, "missing_unit_rows": 0, "missing_values": 0,
               "invalid_values": 0, "nonpositive_log": 0}
    kept_rows = 0
    for row in body:
        def cell(pos):
            return row[pos] if pos < len(row) else ""

        group = str(cell(gi)).strip()
        if group not in group_set:
            dropped["other_group_rows"] += 1
            continue
        unit = str(cell(ui)).strip()
        if not unit:
            dropped["missing_unit_rows"] += 1
            continue
        value, status = parse_value(cell(vi))
        if status == "missing":
            dropped["missing_values"] += 1
            continue
        if status == "invalid":
            dropped["invalid_values"] += 1
            continue
        if log_mode:
            if value <= 0:
                dropped["nonpositive_log"] += 1
                continue
            working = math.log10(value)
        else:
            working = value
        buckets.setdefault((group, unit), []).append(working)
        kept_rows += 1

    aggregated = {}
    for (group, unit), values in buckets.items():
        aggregated[(group, unit)] = math.fsum(values) / len(values)

    units_by_group = {g: sorted(u for (gg, u) in aggregated if gg == g) for g in d["groups"]}
    excluded_units = []
    if d["paired"]:
        common = set(units_by_group[d["groups"][0]])
        for g in d["groups"][1:]:
            common &= set(units_by_group[g])
        all_units = set()
        for g in d["groups"]:
            all_units |= set(units_by_group[g])
        excluded_units = sorted(all_units - common)
        units_by_group = {g: [u for u in units_by_group[g] if u in common] for g in d["groups"]}

    groups_out = []
    for g in d["groups"]:
        units = units_by_group[g]
        n = len(units)
        ws_values = [aggregated[(g, u)] for u in units]
        entry = {"group": g, "n": n, "units": units, "points": [],
                 "mean": None, "err": None, "err_low": None, "err_high": None,
                 "display_low": None, "display_high": None, "mean_transformed": None}
        for rank, (u, ws) in enumerate(zip(units, ws_values)):
            disp = (10.0 ** ws) if log_mode else ws
            entry["points"].append({"unit": u, "rank": rank, "value": disp, "transformed": ws})
        if n > 0:
            mean_ws = math.fsum(ws_values) / n
            err_ws = None
            if n >= 2:
                var = math.fsum((x - mean_ws) ** 2 for x in ws_values) / (n - 1)
                sd = math.sqrt(var)
                if d["error_bar"] == "SD":
                    err_ws = sd
                elif d["error_bar"] == "SEM":
                    err_ws = sd / math.sqrt(n)
                else:
                    err_ws = t_critical(n - 1) * sd / math.sqrt(n)
            entry["mean_transformed"] = mean_ws
            entry["err"] = err_ws
            if log_mode:
                entry["mean"] = 10.0 ** mean_ws
                if err_ws is not None:
                    entry["err_low"] = mean_ws - err_ws
                    entry["err_high"] = mean_ws + err_ws
                    entry["display_low"] = 10.0 ** (mean_ws - err_ws)
                    entry["display_high"] = 10.0 ** (mean_ws + err_ws)
            else:
                entry["mean"] = mean_ws
                if err_ws is not None:
                    entry["err_low"] = mean_ws - err_ws
                    entry["err_high"] = mean_ws + err_ws
                    entry["display_low"] = mean_ws - err_ws
                    entry["display_high"] = mean_ws + err_ws
        groups_out.append(entry)

    return {
        "design": d,
        "groups": groups_out,
        "excluded_units": excluded_units,
        "dropped": dropped,
        "counts": {"kept_rows": kept_rows, "aggregated_units": len(aggregated)},
    }


def error_token(error_bar):
    return {"SD": "SD", "SEM": "SEM", "CI95": "95% CI"}[error_bar]


def error_definition(error_bar):
    if error_bar == "SD":
        return "sample standard deviation using the n - 1 denominator"
    if error_bar == "SEM":
        return "standard error of the mean, computed as the standard deviation divided by the square root of n"
    return "95% confidence interval of the mean using the t distribution with n - 1 degrees of freedom"


def build_caption(stats):
    d = stats["design"]
    groups = stats["groups"]
    cols = d["columns"]
    unit = cols["unit"]
    unit_name = d["unit_name"]
    err_label = error_token(d["error_bar"])
    err_def = error_definition(d["error_bar"])
    log_mode = d["scale"] == "log"
    tech = cols["technical"]
    parts = []
    if log_mode:
        parts.append(
            "Center and error bars show geometric mean ± %s (%s), calculated on log10-transformed values "
            "and back-transformed to the original scale (error bars are asymmetric); the y-axis is logarithmic."
            % (err_label, err_def))
    else:
        parts.append("Center and error bars show arithmetic mean ± %s (%s)." % (err_label, err_def))
    if tech:
        if log_mode:
            parts.append(
                "Each point represents one biological individual (%s) and shows the geometric mean of its "
                "technical replicates." % unit)
        else:
            parts.append(
                "Each point represents one biological individual (%s) and shows the arithmetic mean of its "
                "technical replicates." % unit)
    else:
        parts.append(
            "Each point represents one biological individual (%s) with a single measured value." % unit)
    parts.append("n indicates the number of independent biological %s per group." % unit_name)
    sizes = "; ".join("%s, n = %d %s" % (g["group"], g["n"], unit_name) for g in groups)
    parts.append("Sample sizes: %s." % sizes)
    if d["paired"]:
        excluded = stats.get("excluded_units") or []
        if excluded:
            shown = ", ".join(excluded[:15])
            if len(excluded) > 15:
                shown += ", ... (%d individuals in total)" % len(excluded)
            excluded_text = "excluded individuals: %s" % shown
        else:
            excluded_text = "no individuals were excluded"
        parts.append(
            "Lines connect paired observations from the same %s across groups; individuals missing data "
            "in any group were excluded completely from all groups (%s)." % (unit, excluded_text))
    low_n = [g["group"] for g in groups if g["n"] < 2]
    if low_n:
        parts.append("Error bars are undefined for groups with n < 2 (%s)." % ", ".join(low_n))
    return " ".join(parts) + "\n"


def summary(stats):
    d = stats["design"]
    return {
        "scale": d["scale"],
        "error_bar": d["error_bar"],
        "paired": d["paired"],
        "groups": [
            {"group": g["group"], "n": g["n"], "mean": g["mean"], "err": g["err"],
             "display_low": g["display_low"], "display_high": g["display_high"]}
            for g in stats["groups"]
        ],
        "excluded_units": stats["excluded_units"],
        "dropped": stats["dropped"],
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -X utf8 scripts/plot_core.py <raw.csv> <design.json>", file=sys.stderr)
        return 2
    try:
        stats = compute(argv[0], argv[1])
    except DesignError as exc:
        print("design error: %s" % exc, file=sys.stderr)
        return 2
    payload = {"summary": summary(stats), "caption": build_caption(stats)}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
