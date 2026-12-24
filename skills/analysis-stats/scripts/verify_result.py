"""Verify a statreport/1.0 result.json produced by analysis.py.

Checks (default):
  * schema / case_id / status / required sections present
  * accounting identity per table
  * internal consistency of every analysis (p in [0,1], flags match p vs alpha,
    effect sizes and CIs consistent, adjusted p >= raw p, holm >= bh, ...)
  * charts referenced in `charts` / `chart_plan` exist and are SVG
  * output_contract: mapped fields exist, unmapped fields are honest placeholders
  * interpretation_zh present and non-empty

Optional:
  --case PATH     compare case_id and output_contract fields against case.json
  --crosscheck    recompute every analysis from `cleaned_data` using statlib and
                  compare statistics / p values / key estimates
  --rerun         rerun the pipeline on the same case in a temp dir and require
                  the result to be byte-for-byte equal as JSON (determinism)
  --json          machine-readable summary on stdout
Exit code 0 if all checks pass, 1 otherwise.
"""
import argparse
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import statlib as S

REQUIRED_SECTIONS = ("schema", "case_id", "status", "environment", "inputs", "data", "accounting",
                     "cleaning", "descriptive_stats", "assumptions", "hypothesis_tests", "effect_sizes",
                     "confidence_intervals", "analyses", "multiple_comparisons", "charts", "chart_plan",
                     "chart_selection", "interpretation_zh", "limitations", "uncertainty", "provenance",
                     "output_contract", "change_log", "cleaned_data", "sources", "code", "manual_review")


def _close(a, b, tol=2e-4):
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return False
    return abs(a - b) <= 1e-6 + tol * max(abs(a), abs(b))


def _isnum(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Checker:
    def __init__(self):
        self.passed = []
        self.failed = []

    def check(self, cond, name, detail=""):
        if cond:
            self.passed.append(name)
        else:
            self.failed.append({"check": name, "detail": detail})
        return bool(cond)

    def close(self, a, b, name, detail="", tol=2e-4):
        return self.check(_close(a, b, tol), name, "%s: got %r expected %r" % (detail, a, b))


# ---------------------------------------------------------------- structure
def check_structure(ck, res, case=None):
    ck.check(res.get("schema") == "statreport/1.0", "schema == statreport/1.0", str(res.get("schema")))
    ck.check(bool(res.get("case_id")), "case_id non-empty")
    ck.check(res.get("status") in ("ok", "partial", "failed"), "status in {ok,partial,failed}", str(res.get("status")))
    missing = [k for k in REQUIRED_SECTIONS if k not in res]
    ck.check(not missing, "required sections present", "missing: %s" % missing)
    if case is not None:
        ck.check(str(case.get("case_id") or case.get("id") or "unknown") == str(res.get("case_id")),
                 "case_id matches case.json", "%r vs %r" % (case.get("case_id"), res.get("case_id")))
    env = res.get("environment") or {}
    ck.check(env.get("deterministic") is True and _isnum(env.get("random_seed")), "environment declares seed/determinism")
    ck.check(env.get("third_party_dependencies") == [], "no third-party dependencies declared")
    sc = res.get("self_check")
    if isinstance(sc, dict):
        bad_sc = [c.get("check") for c in sc.get("checks") or [] if not c.get("pass")]
        ck.check(sc.get("all_passed") is True and not bad_sc, "self_check all_passed", str(bad_sc[:3])[:200])
        chk = sc.get("checks") or []
        n_ok = sum(1 for c in chk if c.get("pass"))
        ck.check(sc.get("n_checks") == len(chk) and sc.get("n_passed") == n_ok, "self_check counts consistent",
                 "%r/%r/%r/%r" % (sc.get("n_passed"), sc.get("n_checks"), n_ok, len(chk)))
        ck.check(sc.get("all_passed") == (n_ok == len(chk)), "self_check all_passed flag consistent")
    art = res.get("artifacts")
    if isinstance(art, dict):
        ck.check(art.get("result_file") == "result.json", "artifacts.result_file == result.json")
        ck.check(isinstance(art.get("charts"), list) and isinstance(art.get("scripts"), dict) and bool(art.get("scripts")),
                 "artifacts lists charts and scripts")


def check_accounting(ck, res):
    acc = (res.get("accounting") or {}).get("tables") or {}
    failed_steps = (res.get("anomalies") or {}).get("failed_queries_or_steps") or []
    load_failed = any(isinstance(e, dict) and e.get("stage") == "load" for e in failed_steps)
    if load_failed and res.get("status") == "partial" and not acc:
        ck.check(not (res.get("data") or {}).get("tables"), "no data tables declared when accounting is empty")
    else:
        ck.check(bool(acc), "accounting.tables non-empty")
    for tname, a in acc.items():
        ck.check(a["n_rows_analyzed"] == a["n_rows_input"] - a["n_exact_duplicates_removed"],
                 "accounting identity [%s]" % tname, str(a))
        ck.check(a["n_rows_after_dedup"] == a["n_rows_analyzed"], "accounting dedup==analyzed [%s]" % tname)
    tot = (res.get("accounting") or {}).get("totals") or {}
    ck.check(tot.get("n_rows_input") == sum(a["n_rows_input"] for a in acc.values()), "accounting totals n_rows_input")
    ck.check(tot.get("n_rows_analyzed") == sum(a["n_rows_analyzed"] for a in acc.values()), "accounting totals n_rows_analyzed")
    # cleaned_data row counts match accounting
    for tbl in res.get("cleaned_data") or []:
        tname = tbl.get("table")
        if tname in acc:
            ck.check(len(tbl.get("records") or []) == acc[tname]["n_rows_analyzed"],
                     "cleaned_data rows == accounting [%s]" % tname,
                     "%d vs %d" % (len(tbl.get("records") or []), acc[tname]["n_rows_analyzed"]))


# ------------------------------------------------------------------ analyses
def _check_mult_adj(ck, p_raw, p_holm, p_bh, name):
    if _isnum(p_raw) and _isnum(p_holm):
        ck.check(p_holm >= p_raw - 1e-9, "%s: p_holm >= p_raw" % name, "%r < %r" % (p_holm, p_raw))
    if _isnum(p_holm) and _isnum(p_bh):
        ck.check(p_bh <= p_holm + 1e-9, "%s: p_bh <= p_holm" % name, "%r > %r" % (p_bh, p_holm))
    for v, lab in ((p_raw, "p_raw"), (p_holm, "p_holm"), (p_bh, "p_bh")):
        if v is not None:
            ck.check(-1e-12 <= v <= 1.0 + 1e-12, "%s: %s in [0,1]" % (name, lab), repr(v))


def _check_group(ck, a):
    aid = a["id"]
    prim = a.get("primary") or {}
    p = prim.get("p_value")
    ck.check(p is None or (0.0 <= p <= 1.0), "%s primary p in [0,1]" % aid, repr(p))
    if _isnum(p):
        ck.check(prim.get("significant") == (p < a["alpha"]), "%s significant flag == p<alpha" % aid, "%r p=%r" % (prim.get("significant"), p))
    nsum = sum(g.get("n", 0) for g in a.get("group_summary") or [])
    ck.check(nsum == a.get("n_used"), "%s group n sums to n_used" % aid, "%r vs %r" % (nsum, a.get("n_used")))
    for g in a.get("group_summary") or []:
        d = g
        if _isnum(d.get("mean")) and _isnum(d.get("min")) and _isnum(d.get("max")):
            ck.check(d["min"] <= d["mean"] <= d["max"], "%s group %s mean within [min,max]" % (aid, g["group"]))
        ci = d.get("ci_95_mean")
        if ci and _isnum(d.get("mean")):
            ck.check(ci[0] <= d["mean"] <= ci[1], "%s group %s mean inside its 95%% CI" % (aid, g["group"]))
    es = a.get("effect_size") or {}
    if _isnum(es.get("hedges_g")) and _isnum(es.get("cohens_d")) and _isnum(es.get("j_correction")):
        ck.close(es["hedges_g"], es["cohens_d"] * es["j_correction"], "%s hedges_g == d*j" % aid)
        if _isnum(a.get("ci", {}).get("mean_diff")) and _isnum(es.get("mean_diff")):
            ck.close(es["mean_diff"], a["ci"]["mean_diff"], "%s effect mean_diff == ci.mean_diff" % aid)
        gci = a.get("ci", {}).get("hedges_g_ci_95")
        if gci:
            ck.check(gci[0] <= es["hedges_g"] <= gci[1], "%s hedges_g inside its CI" % aid, str(gci))
            # CI excludes 0 iff primary p < alpha is NOT required in general (noncentral t CI vs t test do agree); check agreement
            if _isnum(p) and prim.get("method") in ("student_t", "welch_t"):
                excl = gci[0] > 0 or gci[1] < 0
                ck.check(excl == (p < a["alpha"]), "%s effect CI excludes 0 iff p<alpha" % aid,
                         "CI=%s p=%r" % (gci, p))
    ci_k = es.get("ci_95")
    if ci_k and es.get("ci_for"):
        ck.check(es.get("ci_for") == es.get("primary"), "%s k>=3 effect ci_for == primary effect key" % aid,
                 "%r vs %r" % (es.get("ci_for"), es.get("primary")))
        ck.check(_isnum(ci_k[0]) and _isnum(ci_k[1]) and ci_k[0] <= ci_k[1], "%s k>=3 effect bootstrap CI ordered" % aid, str(ci_k))
    if a.get("primary", {}).get("method") == "mann_whitney":
        ck.check(_isnum(es.get("rank_biserial_r")) and -1.0 <= es["rank_biserial_r"] <= 1.0,
                 "%s rank_biserial_r in [-1,1]" % aid, repr(es.get("rank_biserial_r")))
    mc = a.get("multiple_comparison")
    if mc:
        ck.check(mc.get("p_raw") == prim.get("p_raw", mc.get("p_raw")), "%s multiple_comparison attached" % aid)
        _check_mult_adj(ck, mc.get("p_raw"), mc.get("p_holm"), mc.get("p_bh"), aid)
        ck.check(prim.get("p_adjusted_holm") == mc.get("p_holm"), "%s primary.p_adjusted_holm == mc.p_holm" % aid)
        ck.check(prim.get("significant_holm") == (mc.get("p_holm") is not None and mc["p_holm"] < a["alpha"]),
                 "%s significant_holm consistent" % aid)
    post = a.get("posthoc")
    if post:
        k_grp = len(a.get("group_summary") or [])
        ck.check(len(post.get("pairs") or []) == post.get("n_pairs") == k_grp * (k_grp - 1) // 2,
                 "%s posthoc pair count == k(k-1)/2" % aid,
                 "%r vs %r vs %r" % (len(post.get("pairs") or []), post.get("n_pairs"), k_grp * (k_grp - 1) // 2))
        for e in post.get("pairs") or []:
            nm = "%s posthoc %s-%s" % (aid, e["pair"][0], e["pair"][1])
            _check_mult_adj(ck, e.get("p_raw"), e.get("p_holm"), e.get("p_bh"), nm)
            ck.check(e.get("significant_holm") == (e.get("p_holm") is not None and e["p_holm"] < a["alpha"]),
                     "%s significant_holm consistent" % nm)
            ci = e.get("ci_95_mean_diff") or e.get("ci_95_mean_diff_welch")
            if ci and _isnum(e.get("mean_diff")):
                ck.check(ci[0] <= e["mean_diff"] <= ci[1], "%s mean_diff inside its CI" % nm, str(ci))
            gci = e.get("hedges_g_ci_95")
            if gci:
                ck.check(_isnum(gci[0]) and _isnum(gci[1]) and gci[0] <= gci[1], "%s hedges_g CI ordered" % nm, str(gci))
                if _isnum(e.get("hedges_g")):
                    ck.check(gci[0] - 1e-9 <= e["hedges_g"] <= gci[1] + 1e-9, "%s hedges_g inside its CI" % nm,
                             "g=%r CI=%s" % (e.get("hedges_g"), gci))
    sens = a.get("sensitivity") or {}
    for sk, sv in sens.items():
        if sv.get("p_value") is None:
            continue
        ck.check(0.0 <= sv["p_value"] <= 1.0, "%s sensitivity %s p in [0,1]" % (aid, sk))
        ck.check(sv.get("significant") == (sv["p_value"] < a["alpha"]), "%s sensitivity %s flag" % (aid, sk))
        if sk == "exclude_extreme_outliers_3iqr":
            ck.check(sv.get("n_used", 0) <= a["n_used"], "%s sensitivity excludes rows (n_used<=primary)" % aid)


def _check_corr(ck, a):
    aid = a["id"]
    prim = a.get("primary") or {}
    est = prim.get("estimate")
    ck.check(_isnum(est) and -1.0 - 1e-9 <= est <= 1.0 + 1e-9, "%s correlation estimate in [-1,1]" % aid, repr(est))
    p = prim.get("p_value")
    if _isnum(p):
        ck.check(0.0 <= p <= 1.0, "%s correlation p in [0,1]" % aid)
        ck.check(prim.get("significant") == (p < a["alpha"]), "%s corr significant flag" % aid)
    es = a.get("effect_size") or {}
    if _isnum(est) and _isnum(es.get("r_squared")):
        ck.close(es["r_squared"], est * est, "%s r_squared == est^2" % aid)
    ci = (a.get("ci") or {}).get("ci_95_primary")
    if ci and _isnum(est):
        ck.check(ci[0] <= est <= ci[1], "%s correlation estimate inside CI" % aid, "%r not in %s" % (est, ci))
    for sec in a.get("secondary") or []:
        if _isnum(sec.get("estimate")):
            ck.check(-1.0 - 1e-9 <= sec["estimate"] <= 1.0 + 1e-9, "%s secondary %s estimate in [-1,1]" % (aid, sec["method"]))
    mc = a.get("multiple_comparison")
    if mc:
        _check_mult_adj(ck, mc.get("p_raw"), mc.get("p_holm"), mc.get("p_bh"), aid)


def _check_regression(ck, a):
    aid = a["id"]
    if a.get("status") == "failed":
        ck.check(bool(a.get("error")), "%s failed regression records error" % aid)
        return
    m = a.get("model") or {}
    r2, adj = m.get("r_squared"), m.get("adj_r_squared")
    ck.check(_isnum(r2) and 0.0 <= r2 <= 1.0 + 1e-9, "%s R^2 in [0,1]" % aid, repr(r2))
    ck.check(_isnum(adj) and adj <= r2 + 1e-9, "%s adj R^2 <= R^2" % aid, "%r vs %r" % (adj, r2))
    if _isnum(m.get("f_p_value")):
        ck.check(0.0 <= m["f_p_value"] <= 1.0, "%s model F p in [0,1]" % aid)
    coefs = a.get("coefficients") or []
    ck.check(len(coefs) == len(a.get("predictors") or []) + 1, "%s one coefficient per predictor + intercept" % aid)
    ck.check(coefs and coefs[0].get("term") == "intercept", "%s first term is intercept" % aid)
    ck.check(a.get("n_used") == m.get("df_resid", 0) + len(coefs), "%s n == df_resid + n_params" % aid,
             "%r vs %r+%r" % (a.get("n_used"), m.get("df_resid"), len(coefs)))
    for c in coefs:
        ci = c.get("ci_95")
        if ci and _isnum(c.get("estimate")):
            ck.check(ci[0] <= c["estimate"] <= ci[1], "%s coef %s estimate inside CI" % (aid, c["term"]), str(ci))
        if _isnum(c.get("t")) and _isnum(c.get("estimate")) and _isnum(c.get("se")) and c["se"] > 0:
            ck.close(c["t"], c["estimate"] / c["se"], "%s coef %s t == est/se" % (aid, c["term"]), tol=2e-3)
        if _isnum(c.get("p_value")):
            ck.check(c.get("significant") == (c["p_value"] < a["alpha"]), "%s coef %s significant flag" % (aid, c["term"]))
        v = c.get("vif")
        if c["term"] != "intercept" and v is not None:
            ck.check(v >= 1.0 - 1e-6 or not _isnum(v), "%s coef %s VIF >= 1" % (aid, c["term"]), repr(v))
    # R^2 from residuals stored? residuals are not stored; rely on crosscheck for numeric recompute


def _check_paired(ck, a):
    aid = a["id"]
    prim = a.get("primary") or {}
    p = prim.get("p_value")
    if _isnum(p):
        ck.check(0.0 <= p <= 1.0, "%s paired p in [0,1]" % aid)
        ck.check(prim.get("significant") == (p < a["alpha"]), "%s paired significant flag" % aid)
    ci = a.get("ci") or {}
    m = ci.get("mean_diff")
    tci = ci.get("ci_95_mean_diff_t")
    if tci and _isnum(m):
        ck.check(tci[0] <= m <= tci[1], "%s paired mean diff inside t CI" % aid, str(tci))
    bci = ci.get("bootstrap_ci_95_mean_diff")
    if bci and _isnum(m):
        ck.check(bci[0] <= bci[1], "%s bootstrap CI ordered" % aid)
    dz = (a.get("effect_size") or {}).get("cohens_dz")
    if _isnum(dz) and _isnum(m):
        ck.check(dz * m >= 0, "%s dz sign matches mean diff sign" % aid)
    summ = a.get("summary") or {}
    if summ.get("diff"):
        ck.check(summ["diff"].get("n") == a.get("n_used"), "%s summary.diff.n == n_used" % aid)
        ck.close(summ["diff"].get("mean"), m, "%s summary.diff.mean == ci.mean_diff" % aid)


def _check_categorical(ck, a):
    aid = a["id"]
    ct = a.get("contingency_table") or {}
    counts = ct.get("counts") or []
    ntab = sum(sum(r) for r in counts) if counts else 0
    ck.check(ntab == a.get("n_used"), "%s contingency counts sum == n_used" % aid, "%r vs %r" % (ntab, a.get("n_used")))
    R, C = len(ct.get("row_levels") or []), len(ct.get("col_levels") or [])
    ck.check(len(counts) == R and all(len(r) == C for r in counts), "%s table shape matches levels" % aid)
    ck.close((a.get("primary") or {}).get("statistic", {}).get("df"), (R - 1) * (C - 1), "%s df == (R-1)(C-1)" % aid)
    p = (a.get("primary") or {}).get("p_value")
    if _isnum(p):
        ck.check(0.0 <= p <= 1.0, "%s categorical p in [0,1]" % aid)
        ck.check(a["primary"].get("significant") == (p < a["alpha"]), "%s categorical significant flag" % aid)
    v = (a.get("effect_size") or {}).get("cramers_v")
    ck.check(_isnum(v) and 0.0 <= v <= 1.0 + 1e-9, "%s Cramer's V in [0,1]" % aid, repr(v))
    for rp in a.get("row_proportions") or []:
        ss = sum(x for x in rp["proportions"].values() if _isnum(x))
        if rp.get("n"):
            ck.check(abs(ss - 1.0) < 1e-6 or abs(ss) < 1e-9, "%s row proportions sum to 1 (%s)" % (aid, rp["level"]), repr(ss))
    mc = a.get("multiple_comparison")
    if mc:
        _check_mult_adj(ck, mc.get("p_raw"), mc.get("p_holm"), mc.get("p_bh"), aid)


def _check_proportion(ck, a):
    aid = a["id"]
    k, n = a.get("events"), a.get("n_used")
    ck.check(isinstance(k, int) and isinstance(n, int) and 0 <= k <= n, "%s 0 <= events <= n" % aid, "%r/%r" % (k, n))
    if not n:
        return
    phat = k / n
    ci = a.get("ci") or {}
    w = ci.get("wilson_95")
    cp = ci.get("clopper_pearson_95")
    if w:
        ck.check(w[0] <= phat + 1e-9 and phat <= w[1] + 1e-9, "%s phat inside Wilson CI" % aid, "%r %s" % (phat, w))
        ck.check(0.0 <= w[0] <= w[1] <= 1.0, "%s Wilson CI within [0,1]" % aid)
    if cp:
        ck.check(cp[0] <= phat + 1e-9 and phat <= cp[1] + 1e-9, "%s phat inside Clopper-Pearson CI" % aid, "%r %s" % (phat, cp))
        ck.check(cp[0] <= w[0] + 1e-6 and w[1] <= cp[1] + 1e-6, "%s Wilson CI nested in Clopper-Pearson" % aid, "%s vs %s" % (w, cp))
    ck.close((a.get("effect_size") or {}).get("estimate"), phat, "%s effect estimate == k/n" % aid)
    p = (a.get("primary") or {}).get("p_value")
    if _isnum(p):
        ck.check(0.0 <= p <= 1.0, "%s proportion p in [0,1]" % aid)
        ck.check(a["primary"].get("significant") == (p < a["alpha"]), "%s proportion significant flag" % aid)


def check_analyses(ck, res):
    analyses = res.get("analyses") or []
    seen = set()
    for a in analyses:
        aid = a.get("id")
        ck.check(bool(aid) and aid not in seen, "analysis id unique (%s)" % aid)
        seen.add(aid)
        t = a.get("type")
        if t == "group_comparison":
            _check_group(ck, a)
        elif t == "correlation":
            _check_corr(ck, a)
        elif t == "regression":
            _check_regression(ck, a)
        elif t == "paired_comparison":
            _check_paired(ck, a)
        elif t == "categorical_association":
            _check_categorical(ck, a)
        elif t == "proportion_test":
            _check_proportion(ck, a)
        else:
            ck.check(False, "known analysis type (%s)" % t, str(t))
        if t != "regression" or a.get("status") != "failed":
            txt = a.get("interpretation_zh")
            ck.check(isinstance(txt, str) and len(txt) >= 10, "%s interpretation_zh non-empty" % aid)
    fams = (res.get("multiple_comparisons") or {}).get("families") or {}
    for fname, fam in fams.items():
        items = fam.get("items") or []
        ck.check(len(items) == fam.get("k"), "family %s k == len(items)" % fname)
        for it in items:
            _check_mult_adj(ck, it.get("p_raw"), it.get("p_holm"), it.get("p_bh"), "family %s/%s" % (fname, it.get("label")))
            ck.check(it.get("reject_holm_0.05") == (it.get("p_holm") is not None and it["p_holm"] < 0.05),
                     "family %s/%s reject flag" % (fname, it.get("label")))
    ms = res.get("method_selection")
    if isinstance(ms, dict):
        by = ms.get("by_analysis") or {}
        ck.check(isinstance(by, dict) and {str(k) for k in by} == {str(a.get("id")) for a in analyses},
                 "method_selection.by_analysis covers every analysis id",
                 "%d vs %d" % (len(by), len(analyses)))
        sel_types = ("group_comparison", "correlation", "paired_comparison", "categorical_association", "proportion_test")
        for a in analyses:
            ent = by.get(a.get("id")) or {}
            pm = (a.get("primary") or {}).get("method") or (a.get("model") or {}).get("method")
            if ent and pm is not None:
                ck.check(ent.get("primary_method") == pm, "method_selection primary_method matches (%s)" % a.get("id"),
                         "%r vs %r" % (ent.get("primary_method"), pm))
            if a.get("type") in sel_types:
                ck.check(isinstance(ent.get("method_selection"), dict)
                         and bool((ent.get("method_selection") or {}).get("reason_zh")),
                         "method_selection reason_zh present (%s)" % a.get("id"))
    interp = res.get("interpretation_zh") or {}
    for k in ("summary", "findings", "ci_meaning", "statistical_vs_practical", "caveats", "manual_review"):
        ck.check(k in interp, "interpretation_zh.%s present" % k)
    ck.check(isinstance(interp.get("summary"), str) and len(interp["summary"]) >= 20, "interpretation summary non-empty")
    ck.check(isinstance(interp.get("ci_meaning"), str) and "95%" in interp["ci_meaning"], "CI meaning explained in Chinese")
    return analyses


# -------------------------------------------------------------------- charts
def check_charts(ck, res, result_dir):
    charts = res.get("charts") or []
    plan = res.get("chart_plan") or []
    art = res.get("artifacts") if isinstance(res.get("artifacts"), dict) else None
    art_by_file = {c["file"]: c for c in (art.get("charts") or [])} if art else {}
    if art:
        ck.check([c["file"] for c in art.get("charts") or []] == [c["file"] for c in charts],
                 "artifacts.charts match charts list")
    for c in charts:
        f = result_dir / c["file"]
        ok = f.is_file()
        ck.check(ok, "chart file exists: %s" % c["file"])
        if ok:
            head = f.read_text("utf-8", errors="replace")[:200].lstrip()
            ck.check(head.startswith("<svg"), "chart is SVG: %s" % c["file"])
            ck.check(c.get("reason") and c.get("chart_type"), "chart has type+reason: %s" % c["file"])
            a = art_by_file.get(c["file"])
            if a is not None:
                ck.check(a.get("bytes") == f.stat().st_size, "artifact bytes match file: %s" % c["file"])
                ck.check(a.get("sha256") == _sha256(f), "artifact sha256 match file: %s" % c["file"])
    ck.check(len(charts) == sum(1 for p in plan if p.get("generated")), "every generated chart is listed in charts")
    for p in plan:
        if p.get("generated"):
            ck.check(bool(p.get("file")), "generated chart_plan entry has file", str(p.get("purpose")))


# ---------------------------------------------------------- output contract
def check_contract(ck, res, case=None):
    oc = res.get("output_contract") or {}
    fields = oc.get("fields_required")
    mapped = oc.get("mapped") or {}
    unmapped = oc.get("unmapped") or []
    ck.check(isinstance(fields, list), "output_contract.fields_required is list")
    if isinstance(fields, list):
        ck.check(sorted(mapped.keys()) + sorted(unmapped) == sorted(fields) or
                 sorted(list(mapped.keys()) + list(unmapped)) == sorted(fields),
                 "every contract field is either mapped or unmapped")
        for f in fields:
            ck.check(f in res, "contract field present at top level: %s" % f)
    for f, info in mapped.items():
        src = info.get("source")
        ck.check(src in res, "mapped contract field source exists: %s -> %s" % (f, src))
        if src in res:
            ck.check(res.get(f) == res.get(src), "mapped contract field equals source: %s" % f)
    for f in unmapped:
        v = res.get(f)
        ck.check(isinstance(v, dict) and v.get("status") == "not_auto_mapped",
                 "unmapped contract field is honest placeholder: %s" % f)
    if unmapped:
        ck.check(res.get("status") in ("partial", "failed"), "status downgraded when contract fields unmapped")
    if case is not None:
        try:
            import contract_fill as CF
            expected = CF.extract_contract_fields(case)
            ck.check(sorted(expected) == sorted(fields or []), "contract fields match case.json",
                     "%r vs %r" % (expected, fields))
        except Exception as exc:  # noqa: BLE001
            ck.check(False, "contract fields match case.json", str(exc))


# --------------------------------------------------------------- crosscheck
def _records_by_table(res):
    out = {}
    for tbl in res.get("cleaned_data") or []:
        out[tbl.get("table")] = tbl.get("records") or []
    return out


def _group_vals(records, factor, outcome, labels):
    g = {lab: [] for lab in labels}
    for rec in records:
        f = rec.get(factor)
        v = rec.get(outcome)
        if f is None or v is None:
            continue
        fs = str(int(round(f))) if isinstance(f, float) and abs(f - round(f)) < 1e-9 else str(f)
        if fs in g:
            g[fs].append(float(v))
    return [g[lab] for lab in labels]


def _recompute(method, gl):
    if method in ("student_t", "welch_t"):
        x, y = gl[0], gl[1]
        n1, n2 = len(x), len(y)
        if n1 < 1 or n2 < 1:
            return None
        m1, m2 = S.mean(x), S.mean(y)
        v1, v2 = S.variance(x), S.variance(y)
        if method == "student_t":
            sp = S.pooled_sd(x, y)
            if sp is None or sp <= 0:
                return None
            se = sp * math.sqrt(1.0 / n1 + 1.0 / n2)
            t = (m1 - m2) / se
            df = n1 + n2 - 2
        else:
            if n1 < 2 or n2 < 2 or not v1 or not v2 or v1 <= 0 or v2 <= 0:
                return None
            a, b = v1 / n1, v2 / n2
            se = math.sqrt(a + b)
            t = (m1 - m2) / se
            df = (a + b) ** 2 / (a * a / (n1 - 1) + b * b / (n2 - 1))
        return {"p_value": S.t_two_sided(t, df), "t": t, "df": df}
    if method == "mann_whitney":
        r = S.mann_whitney(gl[0], gl[1]) or {}
        return {"p_value": r.get("p_value"), "U1": r.get("U1"), "rank_biserial_r": r.get("rank_biserial_r")}
    if method == "oneway_anova":
        r = S.anova_oneway(gl)
        return {"p_value": r["p_value"], "F": r["F"], "eta_squared": r.get("eta_squared")}
    if method == "welch_anova":
        r = S.welch_anova(gl)
        return {"p_value": r["p_value"], "F": r["F"]}
    if method == "kruskal_wallis":
        r = S.kruskal(gl)
        return {"p_value": r["p_value"], "H": r["H"], "epsilon_squared": r.get("epsilon_squared")}
    return None


def _stat_close(ck, got, exp, name, keys):
    for k in keys:
        if k in exp and k in got:
            ck.close(got.get(k), exp.get(k), "%s [%s]" % (name, k))


def check_crosscheck(ck, res):
    """Recompute every analysis from the stored cleaned_data records."""
    tables = _records_by_table(res)
    n_checked = 0
    for a in res.get("analyses") or []:
        aid = a["id"]
        recs = tables.get(a.get("table"))
        if recs is None:
            ck.check(False, "%s crosscheck: table records available (%s)" % (aid, a.get("table")))
            continue
        t = a["type"]
        if t == "group_comparison":
            labels = [g["group"] for g in a["group_summary"]]
            gl = _group_vals(recs, a["factor"], a["outcome"], labels)
            ck.check([len(x) for x in gl] == [g["n"] for g in a["group_summary"]],
                     "%s crosscheck: group n from cleaned_data" % aid, "%r vs %r" % ([len(x) for x in gl], [g["n"] for g in a["group_summary"]]))
            if [len(x) for x in gl] != [g["n"] for g in a["group_summary"]]:
                continue
            for g, x in zip(a["group_summary"], gl):
                ck.close(g["mean"], S.mean(x), "%s crosscheck: mean [%s]" % (aid, g["group"]))
                ck.close(g["sd"], S.stdev(x), "%s crosscheck: sd [%s]" % (aid, g["group"]))
                ck.close(g["median"], S.quantile(sorted(x), 0.5), "%s crosscheck: median [%s]" % (aid, g["group"]))
            tests = [(a["primary"]["method"], a["primary"].get("p_value"), "primary")]
            tests += [(s["method"], s.get("p_value"), "secondary") for s in a.get("secondary") or []]
            for method, p_stored, role in tests:
                exp = _recompute(method, gl)
                if exp is None:
                    continue
                ck.close(p_stored, exp["p_value"], "%s crosscheck: %s %s p" % (aid, role, method))
            prim_m = a["primary"]["method"]
            exp = _recompute(prim_m, gl)
            if exp and prim_m in ("student_t", "welch_t", "oneway_anova", "welch_anova", "kruskal_wallis", "mann_whitney"):
                keys = [k for k in ("t", "F", "H", "U1", "eta_squared", "epsilon_squared", "rank_biserial_r") if k in exp]
                _stat_close(ck, a["primary"].get("statistic") or {}, exp, "%s crosscheck primary stat" % aid, keys)
            if a.get("posthoc"):
                pm = a["posthoc"]["method"]
                for e in a["posthoc"]["pairs"]:
                    sub = _group_vals(recs, a["factor"], a["outcome"], e["pair"])
                    if all(len(x) >= 2 for x in sub):
                        exp = _recompute(pm, sub)
                        if exp:
                            ck.close(e["p_raw"], exp["p_value"], "%s crosscheck posthoc %s-%s p_raw" % (aid, e["pair"][0], e["pair"][1]))
                            ck.close(e["mean_diff"], S.mean(sub[0]) - S.mean(sub[1]), "%s crosscheck posthoc %s-%s mean_diff" % (aid, e["pair"][0], e["pair"][1]))
            n_checked += 1
        elif t == "correlation":
            x, y = a["variables"]
            xs, ys = [], []
            for rec in recs:
                if rec.get(x) is not None and rec.get(y) is not None:
                    xs.append(float(rec[x]))
                    ys.append(float(rec[y]))
            ck.check(len(xs) == a["n_used"], "%s crosscheck: correlation n" % aid, "%r vs %r" % (len(xs), a["n_used"]))
            pm = a["primary"]["method"]
            r = S.pearson(xs, ys) if pm == "pearson" else S.spearman(xs, ys)
            ck.close(a["primary"]["estimate"], r["r"] if pm == "pearson" else r["rho"], "%s crosscheck: %s estimate" % (aid, pm))
            ck.close(a["primary"]["p_value"], r["p_value"], "%s crosscheck: %s p" % (aid, pm))
            for sec in a.get("secondary") or []:
                m = sec["method"]
                if m == "pearson":
                    rr = S.pearson(xs, ys)
                    ck.close(sec["estimate"], rr["r"], "%s crosscheck secondary pearson r" % aid)
                elif m == "spearman":
                    rr = S.spearman(xs, ys)
                    ck.close(sec["estimate"], rr["rho"], "%s crosscheck secondary spearman rho" % aid)
                elif m == "kendall_tau_b":
                    rr = S.kendall_tau_b(xs, ys)
                    ck.close(sec["estimate"], rr["tau"], "%s crosscheck secondary kendall tau" % aid)
            n_checked += 1
        elif t == "regression":
            if a.get("status") == "failed":
                continue
            preds = a["predictors"]
            rows = [rec for rec in recs if rec.get(a["outcome"]) is not None and all(rec.get(p) is not None for p in preds)]
            ck.check(len(rows) == a["n_used"], "%s crosscheck: regression n" % aid, "%r vs %r" % (len(rows), a["n_used"]))
            y = [float(r[a["outcome"]]) for r in rows]
            xc = [[float(r[p]) for r in rows] for p in preds]
            rr = S.ols(y, xc, preds)
            if "error" in rr:
                ck.check(False, "%s crosscheck: ols recompute" % aid, rr["error"])
            else:
                ck.close(a["model"]["r_squared"], rr["r_squared"], "%s crosscheck: R^2" % aid)
                ck.close(a["model"]["adj_r_squared"], rr["adj_r_squared"], "%s crosscheck: adj R^2" % aid)
                ck.close(a["model"]["f"], rr["f"], "%s crosscheck: model F" % aid)
                ck.close(a["model"]["f_p_value"], rr["f_p_value"], "%s crosscheck: model F p" % aid)
                for c, est, se in zip(a["coefficients"], rr["coefficients"], rr["se"]):
                    ck.close(c["estimate"], est, "%s crosscheck: coef %s" % (aid, c["term"]))
                    ck.close(c["se"], se, "%s crosscheck: se %s" % (aid, c["term"]))
                n_checked += 1
        elif t == "paired_comparison":
            pre, post = a["variables"]
            d = [float(rec[post]) - float(rec[pre]) for rec in recs if rec.get(pre) is not None and rec.get(post) is not None]
            ck.check(len(d) == a["n_used"], "%s crosscheck: paired n" % aid, "%r vs %r" % (len(d), a["n_used"]))
            m, sd, n = S.mean(d), S.stdev(d), len(d)
            tstat = m / (sd / math.sqrt(n))
            p_t = S.t_two_sided(tstat, n - 1)
            w = S.wilcoxon_signed_rank(d)
            if a["primary"]["method"] == "paired_t":
                ck.close(a["primary"]["p_value"], p_t, "%s crosscheck: paired t p" % aid)
                ck.close(a["primary"]["statistic"].get("t"), tstat, "%s crosscheck: paired t" % aid)
            else:
                ck.close(a["primary"]["p_value"], w["p_value"], "%s crosscheck: wilcoxon p" % aid)
                ck.close(a["primary"]["statistic"].get("W_plus"), w["W_plus"], "%s crosscheck: wilcoxon W+" % aid)
            ck.close(a["ci"]["mean_diff"], m, "%s crosscheck: mean diff" % aid)
            pe = S.paired_effect(d)
            ck.close(a["effect_size"].get("cohens_dz"), pe["d_z"], "%s crosscheck: dz" % aid)
            n_checked += 1
        elif t == "categorical_association":
            x, y = a["variables"]
            ct = a["contingency_table"]
            R, C = ct["row_levels"], ct["col_levels"]
            ridx = {v: i for i, v in enumerate(R)}
            cidx = {v: i for i, v in enumerate(C)}
            tab = [[0] * len(C) for _ in R]
            for rec in recs:
                if rec.get(x) is None or rec.get(y) is None:
                    continue
                sx, sy = str(rec[x]), str(rec[y])
                if sx in ridx and sy in cidx:
                    tab[ridx[sx]][cidx[sy]] += 1
            ck.check(tab == ct["counts"], "%s crosscheck: contingency table rebuilt from cleaned_data" % aid)
            chi = S.chi2_contingency(tab, yates=False)
            ck.close(a["effect_size"]["cramers_v"], chi["cramers_v"], "%s crosscheck: Cramer's V" % aid)
            pm = a["primary"]["method"]
            if pm == "chi_square":
                ck.close(a["primary"]["p_value"], chi["p_value"], "%s crosscheck: chi-square p" % aid)
            elif pm == "chi_square_yates":
                ck.close(a["primary"]["p_value"], S.chi2_contingency(tab, yates=True)["p_value"], "%s crosscheck: Yates p" % aid)
            elif pm == "fisher_exact" and len(R) == 2 and len(C) == 2:
                fe = S.fisher_exact_2x2(tab[0][0], tab[0][1], tab[1][0], tab[1][1])
                ck.close(a["primary"]["p_value"], fe["p_value"], "%s crosscheck: Fisher p" % aid)
            n_checked += 1
        elif t == "proportion_test":
            v = a["variable"]
            vals = [int(round(rec[v])) for rec in recs if rec.get(v) in (0.0, 1.0)]
            ck.check(len(vals) == a["n_used"] and sum(vals) == a["events"], "%s crosscheck: proportion k/n" % aid,
                     "%d/%d vs %r/%r" % (sum(vals), len(vals), a["events"], a["n_used"]))
            p0 = a["primary"]["statistic"].get("p0", 0.5)
            ck.close(a["primary"]["p_value"], S.binom_test_two_sided(sum(vals), len(vals), p0), "%s crosscheck: binomial p" % aid)
            w = S.wilson_interval(sum(vals), len(vals))
            ck.close(a["ci"]["wilson_95"][0], w[0], "%s crosscheck: Wilson lo" % aid)
            ck.close(a["ci"]["wilson_95"][1], w[1], "%s crosscheck: Wilson hi" % aid)
            n_checked += 1
    ck.check(n_checked > 0 or not (res.get("analyses") or []), "crosscheck recomputed at least one analysis", "n=%d" % n_checked)
    return n_checked


# -------------------------------------------------------------------- rerun
def check_rerun(ck, res, result_path, case_path, task_path=None, alpha=None, boot=None):
    import analyze as A
    alpha = alpha if alpha is not None else (res.get("environment") or {}).get("alpha", 0.05)
    boot = boot if boot is not None else (res.get("environment") or {}).get("bootstrap_reps", 1000)
    tmp = Path(tempfile.mkdtemp(prefix="verify-rerun-"))
    out_dir = tmp / "output"
    try:
        res2, out2, _, _, _ = A.run_pipeline(case_path, task_path, None, tmp, out_dir / "result.json", alpha, boot)
    except Exception as exc:  # noqa: BLE001
        ck.check(False, "rerun completed", "%s: %s" % (type(exc).__name__, exc))
        return
    ck.check(True, "rerun completed")
    a = json.loads(json.dumps(res, sort_keys=True))
    b = json.loads(json.dumps(res2, sort_keys=True))
    for sec in ("analyses", "cleaning", "descriptive_stats", "interpretation_zh", "multiple_comparisons",
                "accounting", "charts", "chart_plan", "output_contract", "assumptions", "manual_review", "status",
                "artifacts", "self_check"):
        same = a.get(sec) == b.get(sec)
        ck.check(same, "rerun deterministic: section '%s' identical" % sec,
                 "" if same else "section differs between stored result and rerun")
    if a != b:
        diff_keys = sorted(k_ for k_ in set(a) | set(b) if a.get(k_) != b.get(k_))
    else:
        diff_keys = []
    ck.check(a == b, "rerun deterministic: full result identical", "differing top-level keys: %s" % diff_keys)
    for c in res.get("charts") or []:
        f1 = Path(result_path).resolve().parent / c["file"]
        f2 = out_dir / c["file"]
        if f1.is_file() and f2.is_file():
            ck.check(f1.read_bytes() == f2.read_bytes(), "rerun deterministic: chart bytes identical (%s)" % c["file"])
        else:
            ck.check(False, "rerun chart comparable (%s)" % c["file"])


# ---------------------------------------------------------------------- CLI
def verify(result_path, case_path=None, do_crosscheck=False, do_rerun=False, task_path=None):
    result_path = Path(result_path)
    ck = Checker()
    res = json.loads(result_path.read_text("utf-8"))
    case = None
    if case_path:
        case = json.loads(Path(case_path).read_text("utf-8-sig"))
    check_structure(ck, res, case)
    check_accounting(ck, res)
    check_analyses(ck, res)
    check_charts(ck, res, result_path.resolve().parent)
    check_contract(ck, res, case)
    n_cc = 0
    if do_crosscheck:
        n_cc = check_crosscheck(ck, res)
    if do_rerun:
        if not case_path:
            ck.check(False, "rerun requires --case")
        else:
            check_rerun(ck, res, result_path, case_path, task_path)
    return {"file": str(result_path).replace("\\", "/"), "case_id": res.get("case_id"),
            "status": res.get("status"), "passed": len(ck.passed), "failed": ck.failed,
            "n_failed": len(ck.failed), "crosschecked_analyses": n_cc, "ok": not ck.failed}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="verify_result.py", description="verify statreport/1.0 result.json")
    ap.add_argument("--result", required=True)
    ap.add_argument("--case", default=None)
    ap.add_argument("--task", default=None)
    ap.add_argument("--crosscheck", action="store_true")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    out = verify(args.result, args.case, args.crosscheck, args.rerun, args.task)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print("[verify] %s case_id=%s status=%s passed=%d failed=%d crosschecked=%d" % (
            out["file"], out["case_id"], out["status"], out["passed"], out["n_failed"], out["crosschecked_analyses"]))
        for f in out["failed"][:40]:
            print("  FAIL:", f["check"], "|", f["detail"])
        if len(out["failed"]) > 40:
            print("  ... %d more failures (use --json for full list)" % (len(out["failed"]) - 40))
        print("[verify]", "PASS" if out["ok"] else "FAIL")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
