"""Naive-baseline helpers used ONLY by the demo comparison.

These functions imitate common shortcut behaviour so that the demo can show a
fair side-by-side: missing values zero-filled, duplicates kept, Student t on
everything, no assumption checks, no effect size / CI, no multiplicity, and
SQLite TEXT columns used as-is.  Nothing here is used when analysing real
cases; it exists to quantify what the skill's cleaning and method selection
change on the synthetic demo data.
"""
import csv
import sqlite3
from pathlib import Path

import statlib as S


def naive_read_csv(path):
    text = Path(path).read_text("utf-8-sig")
    rows = list(csv.reader(text.splitlines()))
    header = rows[0]
    out = []
    for r in rows[1:]:
        if all(c.strip() == "" for c in r):
            continue
        rec = {}
        for i, h in enumerate(header):
            rec[h.strip()] = r[i].strip() if i < len(r) else ""
        out.append(rec)
    return out


def zero_filled(rows, col):
    vals = []
    for r in rows:
        try:
            vals.append(float(r.get(col, "")))
        except (TypeError, ValueError):
            vals.append(0.0)
    return vals


def naive_student_t(x, y):
    n1, n2 = len(x), len(y)
    if n1 < 2 or n2 < 2:
        return None
    m1, m2 = sum(x) / n1, sum(y) / n2
    v1 = sum((v - m1) ** 2 for v in x) / (n1 - 1)
    v2 = sum((v - m2) ** 2 for v in y) / (n2 - 1)
    sp2 = ((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2)
    if sp2 <= 0:
        return None
    t = (m1 - m2) / (sp2 * (1.0 / n1 + 1.0 / n2)) ** 0.5
    return {"t": t, "df": n1 + n2 - 2, "p_value": S.t_two_sided(t, n1 + n2 - 2)}


def naive_describe(vals):
    n = len(vals)
    m = sum(vals) / n
    sd = (sum((v - m) ** 2 for v in vals) / (n - 1)) ** 0.5 if n > 1 else 0.0
    return {"n": n, "mean": m, "sd": sd}


def naive_case_enzyme(csv_path):
    """3-group enzyme CSV: zero-fill missing, keep duplicates, pairwise Student t."""
    rows = naive_read_csv(csv_path)
    groups = {}
    for r in rows:
        groups.setdefault(r.get("group", ""), []).append(r)
    labels = sorted(groups)
    means = {}
    for g in labels:
        vals = zero_filled(groups[g], "activity_U_mL")
        means[g] = naive_describe(vals)["mean"]
    pvals = {}
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = labels[i], labels[j]
            r = naive_student_t(zero_filled(groups[a], "activity_U_mL"),
                                zero_filled(groups[b], "activity_U_mL"))
            pvals["%s_vs_%s" % (a, b)] = r["p_value"] if r else None
    return {"n_rows_used": len(rows), "group_means": means, "pairwise_student_p": pvals,
            "duplicates_removed": 0, "missing_reported": 0, "outliers_flagged": 0,
            "assumption_tests": 0, "effect_sizes": 0, "confidence_intervals": 0,
            "multiplicity_adjusted": False, "charts": 0}


def naive_case_assay(db_path, table="measurements", col="conc"):
    """SQLite TEXT column with mixed units: use raw strings as numbers."""
    con = sqlite3.connect(Path(db_path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        raw = [r[0] for r in con.execute('SELECT "%s" FROM "%s"' % (col, table))]
    finally:
        con.close()
    failed, vals = 0, []
    for v in raw:
        if v is None:
            vals.append(0.0)
            continue
        try:
            vals.append(float(str(v).strip()))
        except ValueError:
            failed += 1   # non-numeric tokens silently dropped (careless shortcut)
    d = naive_describe(vals) if vals else {"n": 0, "mean": None, "sd": None}
    return {"n_raw_rows": len(raw), "n_used": d["n"], "mean_ignoring_units": d["mean"],
            "unparseable_dropped_silently": failed, "db_type_warnings": 0,
            "duplicates_removed": 0}


def naive_case_paired(csv_path):
    """Paired pre/post with non-normal differences: naive paired t, no CI on effect."""
    rows = naive_read_csv(csv_path)
    diffs = []
    for r in rows:
        try:
            a = float(r.get("score_pre", ""))
            b = float(r.get("score_post", ""))
            diffs.append(b - a)
        except ValueError:
            diffs.append(0.0)
    n = len(diffs)
    m = sum(diffs) / n
    sd = (sum((v - m) ** 2 for v in diffs) / (n - 1)) ** 0.5 if n > 1 else 0.0
    t = m / (sd / n ** 0.5) if sd > 0 else None
    p = S.t_two_sided(t, n - 1) if t is not None else None
    g1 = zero_filled([r for r in rows if r.get("arm") == "A"], "biomarker")
    g2 = zero_filled([r for r in rows if r.get("arm") == "B"], "biomarker")
    tt = naive_student_t(g1, g2)
    n_resp = sum(1 for r in rows if str(r.get("responder", "")).strip() in ("1", "1.0"))
    return {"n_pairs": n, "paired_t": t, "paired_t_p": p, "normality_checked": 0,
            "effect_size": 0, "ci": 0, "arm_student_p": tt["p_value"] if tt else None,
            "levene_checked": 0, "responder_rate": n_resp / n if n else None,
            "responder_ci": 0}
