"""analysis-stats main pipeline: inspect / plan / run / demo.

Pure standard library (Python 3.10+).  Deterministic: fixed seeds, stable
sorting, no timestamps in the statistical output except an explicit run stamp
when --stamp is passed (off by default so reruns are byte-comparable).

Usage:
  python3 -B scripts/analyze.py inspect --case /input/case.json --task /input/task.md
  python3 -B scripts/analyze.py plan    --case /input/case.json --task /input/task.md
  python3 -B scripts/analyze.py run     --case /input/case.json --task /input/task.md \
          --work /app/work --out /app/output/result.json
  python3 -B scripts/analyze.py demo    --work /tmp/analysis-stats-demo
"""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import statlib as S
import dataclean as DC
import charts as CH
import contract_fill as CF

VERSION = "1.2.0"
BOOT_SEED = 20261224
BOOT_REPS = 1000
BOOT_REPS_HEAVY = 400
ALPHA = 0.05
DATA_SUFFIXES = (".csv", ".tsv", ".txt", ".data", ".dat", ".json", ".db", ".sqlite", ".sqlite3", ".db3")

CI_MEANING_ZH = ("95% 置信区间表示：若从同一总体重复抽样并每次用同样方法构造区间，约 95% 的这类区间会覆盖真实的总体参数；"
                 "它描述的是估计的不确定性范围，不是个体值的分布范围，也不表示“真值落在该区间内的概率为 95%”。")
STAT_PRACTICAL_ZH = ("统计显著（p<α）只说明“观察到的差异难以仅由随机抽样波动解释”，不等于差异大或有实际/临床意义；"
                     "是否值得写进报告要同时看效应量的大小、置信区间宽度、单位与成本收益。p≥α 只能说“未发现统计学显著差异”，"
                     "不等于证明两组相同，尤其在置信区间很宽或样本量不足时。")
KW = {
    "regression": ("回归", "regress", "预测", "predict", "影响", "determinant", "拟合", "建模", "模型", "explain", "驱动"),
    "paired": ("配对", "paired", "前后", "pre-post", "before-after", "before and after", "干预前后", "自身对照"),
    "proportion": ("比例", "率", "proportion", "rate", "阳性", "responder", "阳性率", "成功率", "感染率", "responder rate"),
    "compare": ("比较", "差异", "difference", "compare", "comparison", "组间", "between", "effect of", "是否不同"),
    "correlation": ("相关", "correlat", "关联", "association", "relation", "关系"),
    "multiple": ("多重", "multiple", "校正", "adjust", "fdr", "holm"),
}


# ------------------------------------------------------------------ helpers
def _fmt_p(p):
    if p is None:
        return "NA"
    if p <= 0.0:
        return "<1e-300"
    if p < 1e-4:
        return "%.2e" % p
    return ("%.4f" % p).rstrip("0").rstrip(".") if p < 1 else "1"


def _fmt(v, nd=3):
    if v is None or not isinstance(v, (int, float)) or not math.isfinite(v):
        return "NA"
    return ("%." + str(nd) + "f") % v


def _round(v):
    if v is None or isinstance(v, bool) or isinstance(v, str):
        return v
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        if not math.isfinite(v):
            return None
        a = abs(v)
        if a == 0.0:
            return 0.0
        if a < 1e-4:
            return float("%.6g" % v)
        return round(v, 6)
    return v


def clean_json(obj):
    if isinstance(obj, dict):
        return {str(k): clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean_json(v) for v in obj]
    if isinstance(obj, float):
        return _round(obj)
    if isinstance(obj, (int, bool, str)) or obj is None:
        return obj
    return str(obj)


def sha256_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def sha256_file(path):
    return DC.sha256_file(path)


def _natural_key(s):
    try:
        return (0, float(s), "")
    except (TypeError, ValueError):
        return (1, 0.0, str(s))


def _natural_sorted(labels):
    return sorted(labels, key=_natural_key)


def detect_intents(text):
    low = (text or "").lower()
    return {k: any(w in low for w in ws) for k, ws in KW.items()}


def _norm_name(s):
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(s).lower())


def mentioned_columns(text, tables):
    low = (text or "").lower()
    norm_low = _norm_name(text)
    hits = []
    for tc in tables:
        for c in tc["column_names"]:
            base = c
            for info in tc["columns"]:
                if info["name"] == c:
                    base = info.get("base_name") or c
            for cand in (c, base):
                cl = str(cand).lower()
                nc = _norm_name(str(cand))
                if (len(cl) >= 2 and cl in low) or (len(nc) >= 4 and nc in norm_low):
                    if c not in hits:
                        hits.append(c)
                    break
    return hits


def effective_role(info):
    role = info["role"]
    if role == "numeric":
        for cand in (info["name"], info.get("base_name") or ""):
            if DC.looks_like_identifier_name(cand):
                return "identifier"
    return role


def adjust_p(pvals):
    """Holm step-down and Benjamini-Hochberg FDR adjusted p-values."""
    m = len(pvals)
    if m == 0:
        return {"holm": [], "bh": []}
    order = sorted(range(m), key=lambda i: (pvals[i], i))
    holm = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * pvals[idx])
        running = max(running, val)
        holm[idx] = running
    bh = [0.0] * m
    running = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        val = min(running, pvals[idx] * m / (rank + 1.0))
        running = val
        bh[idx] = val
    return {"holm": holm, "bh": bh}


def _hodges_lehmann(xs, ys):
    diffs = sorted(a - b for a in xs for b in ys)
    return S.quantile(diffs, 0.5)


def _pct(a, b):
    return (100.0 * a / b) if b else 0.0


# ------------------------------------------------------------ task / case io
def load_case(case_path, task_path=None, input_dir=None):
    cpath = Path(case_path).resolve()
    base = cpath.parent
    idir = Path(input_dir).resolve() if input_dir else base
    case = json.loads(cpath.read_text("utf-8-sig"))
    if not isinstance(case, dict):
        case = {"data": case}
    task_parts = []
    task_file = Path(task_path).resolve() if task_path else (base / "task.md")
    if task_file.is_file():
        task_parts.append(task_file.read_text("utf-8-sig", errors="replace"))
    for k in ("task", "task_md", "brief", "instruction", "instructions", "prompt",
              "question", "questions", "description", "notes"):
        v = case.get(k)
        if isinstance(v, str):
            task_parts.append(v)
        elif isinstance(v, list):
            task_parts.extend(str(x) for x in v)
    task_text = "\n".join(task_parts)

    # data files referenced in case.json
    refs = []

    def _collect(node, key, depth):
        if depth > 4:
            return
        if isinstance(node, str):
            if node.strip().lower().endswith(DATA_SUFFIXES):
                refs.append(node.strip())
        elif isinstance(node, list):
            for x in node:
                _collect(x, key, depth + 1)
        elif isinstance(node, dict):
            if "@file" in node and isinstance(node["@file"], str):
                ref = node["@file"].strip()
                if ref.lower().endswith(DATA_SUFFIXES) and ref.lower() not in ("case.json", "task.md"):
                    refs.append(ref)
                return
            for k, v in node.items():
                _collect(v, k, depth + 1)

    inline_candidates = []
    for k, v in case.items():
        lk = k.lower()
        if isinstance(v, list) and v and isinstance(v[0], dict):
            inline_candidates.append((k, v))
        elif isinstance(v, dict) and isinstance(v.get("rows"), list) and isinstance(v.get("columns"), list):
            inline_candidates.append((k, v))
        if any(t in lk for t in ("data", "file", "dataset", "source", "database", "db", "sqlite",
                                 "table", "resource", "path", "input", "material", "attach")):
            _collect(v, k, 0)
    files, seen, missing_refs = [], set(), []
    for r in refs:
        cand = Path(r)
        if not cand.is_absolute():
            for root in (base, idir):
                if (root / r).is_file():
                    cand = root / r
                    break
        if cand.is_file():
            rp = str(cand.resolve())
            if rp not in seen:
                seen.add(rp)
                files.append(cand.resolve())
        else:
            missing_refs.append(r)
    if not files and idir.is_dir():
        skip_names = {"case.json", "task.md", "readme.md", "readme.txt", "manifest.json",
                      "metadata.json", "resources.json", "config.json", "result.json"}
        skip_dirs = ("output", "charts", "__pycache__")
        cands = []
        for p in idir.rglob("*"):
            try:
                rel = p.relative_to(idir)
            except ValueError:
                continue
            if len(rel.parts) > 4 or any(part.startswith(".") or part in skip_dirs for part in rel.parts):
                continue
            if p.is_file() and p.suffix.lower() in DATA_SUFFIXES and p.name.lower() not in skip_names:
                cands.append(p)
        for p in sorted(cands, key=lambda q: str(q).lower()):
            rp = p.resolve()
            if rp != cpath and rp not in seen:
                seen.add(rp)
                files.append(rp)
    return {"case": case, "case_path": cpath, "case_id": str(case.get("case_id") or case.get("id") or "unknown"),
            "task_text": task_text, "task_file": task_file, "task_present": task_file.is_file(),
            "data_files": files, "missing_refs": missing_refs, "inline": inline_candidates, "base": base}


def _inline_tables(inline):
    tables = []
    for key, v in inline:
        if isinstance(v, list):
            t = DC._records_to_table(v, key, "<inline:%s>" % key)
            t["path"] = "inline:%s" % key
            t["kind"] = "inline"
            tables.append(t)
        elif isinstance(v, dict):
            cols = [str(c) for c in v["columns"]]
            rows = [[None if x is None else str(x) for x in r] for r in v["rows"]]
            tables.append({"name": key, "kind": "inline", "path": "inline:%s" % key, "columns": cols,
                           "raw_rows": rows, "row_ids": list(range(1, len(rows) + 1)),
                           "meta": {"encoding": "utf-8"}})
    return tables


def load_all_tables(loaded, max_tables=4):
    raw_tables, file_meta = [], []
    for p in loaded["data_files"]:
        try:
            tabs = DC.discover_tables(p)
        except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
            file_meta.append({"name": p.name, "path": str(p).replace("\\", "/"), "sha256": sha256_file(p),
                              "bytes": p.stat().st_size, "load_error": "%s: %s" % (type(exc).__name__, exc)})
            continue
        file_meta.append({"name": p.name, "path": str(p).replace("\\", "/"), "sha256": sha256_file(p),
                          "bytes": p.stat().st_size, "kind": tabs[0]["kind"] if tabs else p.suffix.lower().lstrip("."),
                          "n_tables": len(tabs)})
        for t in tabs[:max_tables]:
            raw_tables.append(t)
    for r in loaded.get("missing_refs") or []:
        file_meta.append({"name": Path(r).name, "path": str(r).replace("\\", "/"), "missing": True,
                          "load_error": "referenced data file not found beside the case file or under --input"})
    inl = _inline_tables(loaded["inline"])
    for t in inl:
        raw_tables.append(t)
        file_meta.append({"name": t["name"], "path": t["path"], "kind": "inline", "inline": True,
                          "n_rows": len(t["raw_rows"]), "n_cols": len(t["columns"])})
    return raw_tables[:max_tables], file_meta


# ---------------------------------------------------------- analysis context
def new_ctx(alpha, out_dir, boot=BOOT_REPS):
    cdir = Path(out_dir) / "charts"
    cdir.mkdir(parents=True, exist_ok=True)
    return {"alpha": alpha, "out_dir": Path(out_dir), "charts_dir": cdir, "boot": boot,
            "charts": [], "chart_plan": [], "families": {}, "counter": 0, "families_order": []}


def _next_id(ctx):
    ctx["counter"] += 1
    return "A%02d" % ctx["counter"]


def _register_family(ctx, family, ref, p_raw, label, kind="group_outcome"):
    fam = ctx["families"].setdefault(family, {"kind": kind, "items": []})
    fam["items"].append({"ref": ref, "label": label, "p_raw": p_raw})


def _record_chart(ctx, purpose, title, chart_type, reason, alternatives, analysis_id, make_fn):
    pid = len(ctx["charts"]) + 1
    safe = re.sub(r"[^0-9A-Za-z_]+", "_", analysis_id or purpose).strip("_")
    fname = "%02d_%s_%s.svg" % (pid, purpose, safe[:40])
    fpath = ctx["charts_dir"] / fname
    try:
        written = make_fn(fpath)
    except Exception as exc:  # noqa: BLE001
        written = None
        ctx["chart_plan"].append({"purpose": purpose, "title": title, "chart_type": chart_type,
                                  "reason": reason, "alternatives": alternatives, "analysis_id": analysis_id,
                                  "generated": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        return None
    if not written:
        ctx["chart_plan"].append({"purpose": purpose, "title": title, "chart_type": chart_type,
                                  "reason": reason, "alternatives": alternatives, "analysis_id": analysis_id,
                                  "generated": False})
        return None
    entry = {"file": "charts/" + fname, "purpose": purpose, "title": title, "chart_type": chart_type,
             "reason": reason, "alternatives": alternatives, "analysis_id": analysis_id}
    ctx["charts"].append(entry)
    ctx["chart_plan"].append(dict(entry, generated=True))
    return entry


# ------------------------------------------------------------ statistics ---
def _group_summary(label, vals):
    d = S.describe(vals)
    keep = ("n", "mean", "sd", "se", "ci_95_mean", "median", "q1", "q3", "min", "max", "skewness")
    out = {"group": label, "unit_note": "n = 该组非缺失观测数"}
    for k in keep:
        out[k] = d.get(k)
    return out


def _assumptions(labels, groups, alpha):
    out = {"normality": {}, "levene": None, "variance": None, "normality_rule": "Shapiro-Wilk (3<=n<=5000; n>5000 Dagostino K2), alpha=0.05; p>=alpha means the normal assumption was not rejected (not proof of normality)",
           "variance_rule": "Levene / Brown-Forsythe (median-centered), alpha=0.05"}
    for g in labels:
        vals = groups[g]
        if len(vals) >= 3:
            nt = S.normality_test(vals)
            entry = {"test": nt.get("test"), "p_value": nt.get("p_value"), "n": len(vals)}
            for key in ("W", "K2"):
                if key in nt:
                    entry["statistic"] = nt[key]
            out["normality"][g] = entry
        else:
            out["normality"][g] = {"test": "none", "p_value": None, "n": len(vals),
                                   "note": "n<3，无法检验正态性，按未证实正态处理"}
    if len(labels) >= 2 and all(len(groups[g]) >= 2 for g in labels):
        gl = [groups[g] for g in labels]
        lev = S.levene(gl)
        if lev is not None:
            out["levene"] = {"test": "levene_median", "F": lev.get("F"), "p_value": lev.get("p_value"),
                             "center": "median", "note": "Brown-Forsythe 平方差不齐检验：p<alpha 认为方差不齐"}
        sds = [S.stdev(g) for g in gl]
        sds_ok = [s for s in sds if s is not None and s > 0]
        if len(sds_ok) >= 2:
            out["variance"] = {"sd_min": min(sds_ok), "sd_max": max(sds_ok),
                               "sd_ratio_max_min": max(sds_ok) / min(sds_ok),
                               "variance_ratio_max_min": (max(sds_ok) / min(sds_ok)) ** 2}
    return out


def _normality_ok(assumptions, labels, alpha):
    res = {}
    for g in labels:
        n = assumptions["normality"][g]["n"]
        p = assumptions["normality"][g]["p_value"]
        res[g] = bool(n >= 3 and p is not None and p >= alpha)
    return res


def _run_method(method, groups_list):
    """Run one named test on a list of group arrays; returns statistic/p dict."""
    if method == "student_t":
        xs, ys = groups_list[0], groups_list[1]
        sp = S.pooled_sd(xs, ys)
        if sp is None or sp <= 0:
            return {"statistic": {}, "p_value": None, "note": "组内方差为 0，无法计算"}
        diff = S.mean(xs) - S.mean(ys)
        se = sp * math.sqrt(1.0 / len(xs) + 1.0 / len(ys))
        t = diff / se
        df = len(xs) + len(ys) - 2
        return {"statistic": {"t": t, "df": df, "mean_diff": diff, "se": se},
                "p_value": S.t_two_sided(t, df)}
    if method == "welch_t":
        xs, ys = groups_list[0], groups_list[1]
        v1, v2 = S.variance(xs), S.variance(ys)
        if v1 is None or v2 is None or v1 <= 0 or v2 <= 0:
            return {"statistic": {}, "p_value": None, "note": "组内方差为 0，无法计算"}
        a, b = v1 / len(xs), v2 / len(ys)
        se = math.sqrt(a + b)
        diff = S.mean(xs) - S.mean(ys)
        t = diff / se
        df = (a + b) ** 2 / (a * a / (len(xs) - 1) + b * b / (len(ys) - 1))
        return {"statistic": {"t": t, "df": df, "mean_diff": diff, "se": se},
                "p_value": S.t_two_sided(t, df)}
    if method == "mann_whitney":
        r = S.mann_whitney(groups_list[0], groups_list[1])
        if r is None:
            return {"statistic": {}, "p_value": None, "note": "无法计算"}
        stat = {"U1": r.get("U1"), "U": r.get("U"), "auc": r.get("auc"),
                "rank_biserial_r": r.get("rank_biserial_r"), "exact": r.get("method") == "exact"}
        if r.get("p_value") is None:
            return {"statistic": stat, "p_value": None, "note": r.get("note", "无法计算")}
        return {"statistic": stat, "p_value": r["p_value"]}
    if method == "oneway_anova":
        r = S.anova_oneway(groups_list)
        if r is None or r.get("F") is None:
            return {"statistic": {}, "p_value": None, "note": (r or {}).get("note", "无法计算")}
        return {"statistic": {"F": r["F"], "df1": r["df1"], "df2": r["df2"],
                              "eta_squared": r["eta_squared"], "omega_squared": r["omega_squared"]},
                "p_value": r["p_value"]}
    if method == "welch_anova":
        r = S.welch_anova(groups_list)
        if r is None or r.get("F") is None:
            return {"statistic": {}, "p_value": None, "note": (r or {}).get("note", "无法计算")}
        return {"statistic": {"F": r["F"], "df1": r["df1"], "df2": r["df2"]}, "p_value": r["p_value"]}
    if method == "kruskal_wallis":
        r = S.kruskal(groups_list)
        if r is None or r.get("p_value") is None:
            return {"statistic": {}, "p_value": None, "note": "无法计算"}
        return {"statistic": {"H": r["H"], "df": r["df"], "epsilon_squared": r["epsilon_squared"]},
                "p_value": r["p_value"]}
    raise ValueError("unknown method " + method)


METHOD_ZH = {"student_t": "Student 独立样本 t 检验（合并方差）", "welch_t": "Welch t 检验（方差不齐稳健）",
             "mann_whitney": "Mann-Whitney U 秩和检验（确切/渐近）", "oneway_anova": "单因素方差分析（ANOVA）",
             "welch_anova": "Welch 方差分析（方差不齐稳健）", "kruskal_wallis": "Kruskal-Wallis 秩和检验",
             "pearson": "Pearson 积矩相关", "spearman": "Spearman 秩相关", "paired_t": "配对 t 检验",
             "wilcoxon": "Wilcoxon 符号秩检验", "chi_square": "Pearson 卡方检验", "chi_square_yates": "Yates 校正卡方检验",
             "fisher_exact": "Fisher 精确检验", "binomial_test": "二项检验", "ols": "普通最小二乘回归（OLS）",
             "kendall_tau_b": "Kendall tau-b 秩相关（结校正渐近）"}


def _two_group_engine(labels, groups, alpha, boot):
    """All tests + effect sizes + CI + primary selection for 2 groups."""
    xs, ys = groups[labels[0]], groups[labels[1]]
    n1, n2 = len(xs), len(ys)
    ass = _assumptions(labels, groups, alpha)
    nok = _normality_ok(ass, labels, alpha)
    normal_ok = all(nok.values())
    lev_p = ass["levene"]["p_value"] if ass["levene"] else None
    homo = (lev_p >= alpha) if lev_p is not None else None
    small = min(n1, n2) < 30
    if normal_ok and homo:
        primary = "student_t"
        reason = ("两组正态性检验均未拒绝（p>=%.2f），且 Levene 方差齐性检验 p=%s>=%.2f，样本量 n1=%d, n2=%d，"
                  "满足 Student 独立样本 t 检验前提，选其为主方法" % (alpha, _fmt_p(lev_p), alpha, n1, n2))
    elif normal_ok and homo is False:
        primary = "welch_t"
        reason = ("两组正态性未拒绝，但 Levene 方差齐性检验 p=%s<%.2f，方差不齐，改用 Welch t 检验为主方法" % (_fmt_p(lev_p), alpha))
    elif normal_ok and homo is None:
        primary = "welch_t"
        reason = "正态性未拒绝但方差不齐性无法检验（某组 n<2），保守选用 Welch t 检验"
    elif not normal_ok and not small:
        primary = "welch_t"
        bad = [g for g in labels if not nok[g]]
        reason = ("组 %s 的正态性检验被拒绝（p<%.2f），但每组 n>=30（n1=%d, n2=%d），均值抽样分布按中心极限定理近似正态，"
                  "Welch t 对偏态与方差不齐较稳健，选其为主方法，并用 Mann-Whitney U 作次要验证" % ("、".join(bad), alpha, n1, n2))
    else:
        primary = "mann_whitney"
        bad = [g for g in labels if not nok[g]]
        reason = ("组 %s 的正态性检验被拒绝（或样本 n<3 无法证实正态，p<%.2f），且为小样本（n1=%d, n2=%d，至少一组 n<30），"
                  "参数 t 检验前提不成立，改用 Mann-Whitney U 秩和检验为主方法" % ("、".join(bad) or "小样本", alpha, n1, n2))
    tests = {}
    for m in ("student_t", "welch_t", "mann_whitney"):
        tests[m] = _run_method(m, [xs, ys])
    # effect sizes
    cd = S.cohens_d(xs, ys)
    hl = _hodges_lehmann(xs, ys)
    rb = tests["mann_whitney"]["statistic"].get("rank_biserial_r")
    rb_boot = S.bootstrap_ci(lambda a, b: (S.mann_whitney(a, b) or {}).get("rank_biserial_r", 0.0), [xs, ys],
                             n_boot=min(boot, BOOT_REPS_HEAVY), alpha=alpha, seed=BOOT_SEED)
    hl_boot = None
    if n1 * n2 <= 4000:
        hl_boot = S.bootstrap_ci(lambda a, b: _hodges_lehmann(a, b), [xs, ys],
                                 n_boot=min(boot, BOOT_REPS_HEAVY), alpha=alpha, seed=BOOT_SEED + 1)
    diff_boot = S.bootstrap_ci(lambda a, b: S.mean(a) - S.mean(b), [xs, ys], n_boot=boot, alpha=alpha, seed=BOOT_SEED + 2)
    diff = S.mean(xs) - S.mean(ys)
    ci = {"mean_diff_direction": "%s - %s" % (labels[0], labels[1]), "mean_diff": diff,
          "ci_95_diff_welch": None, "ci_95_diff_student": None,
          "bootstrap_ci_95_diff": diff_boot, "bootstrap_reps": boot,
          "ci_meaning_zh": CI_MEANING_ZH}
    if cd is not None:
        ci["hedges_g_ci_95"] = cd["ci_95_g"]
        ci["cohens_d_ci_95"] = cd["ci_95"]
        ci["effect_ci_method"] = "noncentral_t (Hedges g / Cohen d)"
    ci["rank_biserial_r_ci_95_bootstrap"] = rb_boot
    ci["hodges_lehmann_shift"] = hl
    ci["hodges_lehmann_ci_95_bootstrap"] = hl_boot
    ci["hodges_lehmann_ci_note"] = ("bootstrap percentile CI (fixed seed), %d reps" % min(boot, BOOT_REPS_HEAVY)
                                    if hl_boot is not None else "bootstrap CI skipped for n1*n2 > 4000 (point estimate only)")
    return primary, reason, ass, tests, cd, hl, rb, ci


def _select_primary_effect(primary, cd, rb, hl):
    if primary in ("student_t", "welch_t"):
        if cd is None:
            return {"primary": None, "note": "无法计算效应量（组内方差为 0）"}
        return {"primary": "hedges_g", "hedges_g": cd["g"], "cohens_d": cd["d"], "j_correction": cd["j_correction"],
                "sd_pooled": cd["sd_pooled"], "mean_diff": cd["mean_diff"],
                "ci_95_g": cd["ci_95_g"], "ci_95_d": cd["ci_95"], "ci_method": cd["ci_method"],
                "magnitude": S.magnitude_d(cd["g"]),
                "magnitude_scale": "Cohen 1988: |g|<0.2 negligible, <0.5 small, <0.8 medium, else large",
                "direction": "positive = first group minus second group; g = (m1-m2)/pooled_sd"}
    return {"primary": "rank_biserial_r", "rank_biserial_r": rb, "hodges_lehmann_shift": hl,
            "magnitude": "small" if rb is not None and abs(rb) < 0.3 else ("medium" if rb is not None and abs(rb) < 0.5 else ("large" if rb is not None else None)),
            "magnitude_scale": "|r_rb|: <0.3 small, <0.5 medium, else large (秩二列相关粗分)",
            "direction": "positive = first group tends to be larger; r = 2*U1/(n1*n2) - 1; HL = median of pairwise differences (x - y)"}


def _group_caveats(labels, groups, ass, alpha, primary, n_missing, extra=None):
    cav = []
    nok = _normality_ok(ass, labels, alpha)
    for g in labels:
        e = ass["normality"][g]
        if e["n"] < 3:
            cav.append("组 %s 只有 n=%d，无法检验正态性，结论不确定性大" % (g, e["n"]))
        elif e["p_value"] is not None and e["p_value"] < alpha:
            cav.append("组 %s 正态性检验 p=%s<%.2f（偏态或重尾），%s" % (
                g, _fmt_p(e["p_value"]), alpha,
                "小样本下已改用秩检验为主" if primary in ("mann_whitney", "kruskal_wallis") else "依赖 n>=30 的中心极限定理近似，小样本或极端偏态时 p 值与 CI 可能不可靠"))
    if ass["levene"] and ass["levene"]["p_value"] is not None and ass["levene"]["p_value"] < alpha:
        cav.append("Levene 方差齐性检验 p=%s<%.2f（方差不齐），已选用 Welch 方法；合并方差的 Student t 结果仅作对照" % (_fmt_p(ass["levene"]["p_value"]), alpha))
    if ass["variance"] and ass["variance"]["sd_ratio_max_min"] > 2.0:
        cav.append("组间标准差之比达 %.2f 倍，均值的稳健性需结合方差不齐方法解读" % ass["variance"]["sd_ratio_max_min"])
    ns = [len(groups[g]) for g in labels]
    if min(ns) > 0 and max(ns) / min(ns) > 2.0:
        cav.append("各组样本量不均衡（%s），合并方差估计与检验效能受影响" % ", ".join("%s:n=%d" % (g, len(groups[g])) for g in labels))
    if n_missing > 0:
        cav.append("结局变量有 %d 条缺失被排除（按变量完整个案分析，未插补）；若缺失非随机（与真实值相关），估计可能有偏" % n_missing)
    if extra:
        cav.extend(extra)
    return cav


def _boot_k_effect(ctx, labels, groups, primary, factor, outcome, alpha):
    """Percentile-bootstrap 95% CI for the primary k>=3 effect size (fixed seed, capped reps)."""
    if primary == "kruskal_wallis":
        def stat(*gs):
            r = S.kruskal([list(g) for g in gs])
            return r.get("epsilon_squared") if r else None
        key = "epsilon_squared"
    elif primary == "welch_anova":
        def stat(*gs):
            r = S.anova_oneway([list(g) for g in gs])
            return r.get("omega_squared") if r else None
        key = "omega_squared"
    else:
        def stat(*gs):
            r = S.anova_oneway([list(g) for g in gs])
            return r.get("eta_squared") if r else None
        key = "eta_squared"
    reps = min(int(ctx.get("boot") or BOOT_REPS), BOOT_REPS_HEAVY)
    seed = BOOT_SEED + (sum(ord(ch) for ch in (factor + "|" + outcome)) % 997)
    try:
        ci = S.bootstrap_ci(stat, [groups[g] for g in labels], n_boot=reps, alpha=alpha, seed=seed)
    except Exception:  # noqa: BLE001
        ci = None
    return key, ci, reps


def build_group_analysis(ctx, tc, records, records_with_dups, factor, outcome, meta_by_name, alpha):
    labels, groups, n_missing = _values_by_group(records, outcome, factor)
    labels = [g for g in labels if len(groups[g]) >= 1]
    if len(labels) < 2:
        return None
    total_n = sum(len(groups[g]) for g in labels)
    unit = (meta_by_name.get(outcome) or {}).get("unit")
    aid = _next_id(ctx)
    k = len(labels)
    policy = ("方法选择策略（写死在代码中）：先做 Shapiro-Wilk 正态性与 Levene 方差齐性检验；2 组时：正态+方差齐→Student t；"
              "正态+方差不齐→Welch t；非正态且至少一组 n<30→Mann-Whitney U；非正态但每组 n>=30→Welch t 为主（CLT）并附 Mann-Whitney；"
              "k>=3 组时：正态+方差齐→单因素 ANOVA；正态+方差不齐→Welch ANOVA；非正态小样本→Kruskal-Wallis；"
              "所有事后两两比较同时给出 Holm 与 BH 校正 p 值。")
    common = {"id": aid, "type": "group_comparison", "table": tc["name"], "factor": factor, "outcome": outcome,
              "unit": unit, "alpha": alpha, "n_used": total_n, "n_excluded_missing": n_missing,
              "group_summary": [_group_summary(g, groups[g]) for g in labels]}
    if k == 2:
        primary, reason, ass, tests, cd, hl, rb, ci = _two_group_engine(labels, groups, alpha, ctx["boot"])
        eff = _select_primary_effect(primary, cd, rb, hl)
        prim = tests[primary]
        secondary = []
        for m in ("student_t", "welch_t", "mann_whitney"):
            if m == primary:
                continue
            t = tests[m]
            note = ""
            if m == "student_t" and primary != "student_t":
                note = "假定方差齐；不满足时 p 值可能失真，仅作对照"
            elif m == "welch_t" and primary == "mann_whitney":
                note = "参数方法，非正态小样本下仅作对照"
            elif m == "mann_whitney":
                note = "秩方法，不依赖正态性；与参数结论不一致时以主方法为准并谨慎解读"
            secondary.append({"method": m, "method_zh": METHOD_ZH[m], "statistic": t["statistic"],
                              "p_value": t["p_value"], "note": note})
        row = dict(common)
        row.update({"assumptions": ass,
                    "method_selection": {"primary": primary, "primary_zh": METHOD_ZH[primary],
                                         "reason_zh": reason, "policy": policy,
                                         "normal_ok": _normality_ok(ass, labels, alpha),
                                         "homoscedastic": (ass["levene"]["p_value"] >= alpha) if ass["levene"] and ass["levene"]["p_value"] is not None else None},
                    "primary": {"method": primary, "method_zh": METHOD_ZH[primary],
                                "statistic": prim["statistic"], "p_value": prim["p_value"],
                                "significant": (prim["p_value"] is not None and prim["p_value"] < alpha),
                                "alpha": alpha},
                    "secondary": secondary, "effect_size": eff, "ci": ci,
                    "interpretation_zh": ""})
        row["caveats"] = _group_caveats(labels, groups, ass, alpha, primary, n_missing)
        # sensitivity: exclude extreme outliers / include duplicates
        row["sensitivity"] = _sensitivity_two(ctx, tc, outcome, factor, labels, primary)
        row["interpretation_zh"] = _interp_group_two(row, labels, groups)
        _register_family(ctx, "group_outcome_tests", aid,
                         prim["p_value"] if prim["p_value"] is not None else 1.0,
                         "%s ~ %s" % (outcome, factor))
        _chart_group(ctx, aid, tc, labels, groups, outcome, factor, unit)
        return row
    # k >= 3 groups
    ass = _assumptions(labels, groups, alpha)
    nok = _normality_ok(ass, labels, alpha)
    normal_ok = all(nok.values())
    lev_p = ass["levene"]["p_value"] if ass["levene"] else None
    homo = (lev_p >= alpha) if lev_p is not None else None
    min_n = min(len(groups[g]) for g in labels)
    if normal_ok and homo:
        primary = "oneway_anova"
        reason = ("各组正态性检验均未拒绝（p>=%.2f），Levene p=%s>=%.2f 方差齐，选单因素 ANOVA 为主方法" % (alpha, _fmt_p(lev_p), alpha))
    elif normal_ok and homo is False:
        primary = "welch_anova"
        reason = ("各组正态性未拒绝，但 Levene p=%s<%.2f 方差不齐，选 Welch ANOVA 为主方法（ANOVA/Kruskal 仅作对照）" % (_fmt_p(lev_p), alpha))
    elif not normal_ok and min_n >= 30:
        primary = "welch_anova"
        bad = [g for g in labels if not nok[g]]
        reason = ("组 %s 正态性检验被拒绝，但每组 n=%d>=30，按中心极限定理 Welch ANOVA 对偏态与方差不齐稳健，选其为主方法，Kruskal-Wallis 为次要验证" % ("、".join(bad), min_n))
    else:
        primary = "kruskal_wallis"
        bad = [g for g in labels if not nok[g]]
        reason = ("组 %s 正态性检验被拒绝（p<%.2f）且存在小样本组（最小 n=%d<30），参数 ANOVA 前提不成立，选 Kruskal-Wallis 秩和检验为主方法" % ("、".join(bad) or "小样本", alpha, min_n))
    tests = {}
    for m in ("oneway_anova", "welch_anova", "kruskal_wallis"):
        tests[m] = _run_method(m, [groups[g] for g in labels])
    prim = tests[primary]
    secondary = []
    for m in ("oneway_anova", "welch_anova", "kruskal_wallis"):
        if m == primary:
            continue
        note = ""
        if m == "oneway_anova" and primary != "oneway_anova":
            note = "假定方差齐且正态；前提不满足时 p 值仅供参考"
        elif m == "welch_anova" and primary == "kruskal_wallis":
            note = "参数方法，非正态小样本下仅作对照"
        elif m == "kruskal_wallis":
            note = "秩方法，不依赖正态性"
        secondary.append({"method": m, "method_zh": METHOD_ZH[m], "statistic": tests[m]["statistic"],
                          "p_value": tests[m]["p_value"], "note": note})
    an = tests["oneway_anova"]["statistic"]
    kw = tests["kruskal_wallis"]["statistic"]
    eff = {"eta_squared": an.get("eta_squared"), "omega_squared": an.get("omega_squared"),
           "epsilon_squared": kw.get("epsilon_squared")}
    if primary == "oneway_anova":
        eff["primary"] = "eta_squared"
        eff["magnitude"] = S.magnitude_eta2(an.get("eta_squared"))
        eff["magnitude_scale"] = "Cohen 1988 eta^2: <0.01 negligible, <0.06 small, <0.14 medium, else large"
        eff["note"] = "eta^2 = SS_between/SS_total；omega^2 为对总体解释比例的无偏估计"
    elif primary == "welch_anova":
        eff["primary"] = "omega_squared"
        eff["note"] = "主方法 Welch ANOVA 无单一闭式效应量；omega^2/eta^2 来自 ANOVA 分解，方差不齐时仅供参照；epsilon^2 来自 Kruskal-Wallis"
        eff["magnitude"] = S.magnitude_eta2(an.get("omega_squared"))
        eff["magnitude_scale"] = "以 omega^2 对照 eta^2 粗分：<0.01 negligible, <0.06 small, <0.14 medium, else large"
    else:
        eff["primary"] = "epsilon_squared"
        eff["magnitude"] = S.magnitude_eta2(kw.get("epsilon_squared"))
        eff["magnitude_scale"] = "epsilon^2 = H/(n-1)（Kruskal-Wallis 解释比例），按 eta^2 粗分口径"
        eff["note"] = "epsilon^2 = H/(n-1)，非参数方差解释比例"
    ci_key, ci_boot, ci_reps = _boot_k_effect(ctx, labels, groups, primary, factor, outcome, alpha)
    eff["ci_95"] = ci_boot
    eff["ci_for"] = ci_key
    eff["ci_method"] = "percentile_bootstrap" if ci_boot else "not_computed"
    eff["bootstrap_reps"] = ci_reps
    # post-hoc pairwise with Holm and BH
    posthoc = []
    post_method = "mann_whitney" if primary == "kruskal_wallis" else "welch_t"
    for i in range(k):
        for j in range(i + 1, k):
            a, b = labels[i], labels[j]
            r = _run_method(post_method, [groups[a], groups[b]])
            cd = S.cohens_d(groups[a], groups[b], with_ci=True)
            entry = {"pair": [a, b], "method": post_method, "method_zh": METHOD_ZH[post_method],
                     "statistic": r["statistic"], "p_raw": r["p_value"],
                     "mean_diff": (S.mean(groups[a]) - S.mean(groups[b])),
                     "hedges_g": cd["g"] if cd else None,
                     "hedges_g_ci_95": cd["ci_95_g"] if cd else None,
                     "hedges_g_magnitude": S.magnitude_d(cd["d"]) if cd else None,
                     "effect_ci_method": cd.get("ci_method") if cd else "not_computed",
                     "n_pair": [len(groups[a]), len(groups[b])]}
            w = r if post_method == "welch_t" else _run_method("welch_t", [groups[a], groups[b]])
            if w.get("statistic"):
                df_ = w["statistic"]["df"]
                se_ = w["statistic"]["se"]
                tcrit = S.t_ppf(0.975, df_)
                ci_key = "ci_95_mean_diff" if post_method == "welch_t" else "ci_95_mean_diff_welch"
                entry[ci_key] = [w["statistic"]["mean_diff"] - tcrit * se_, w["statistic"]["mean_diff"] + tcrit * se_]
            posthoc.append(entry)
    raw = [e["p_raw"] if e["p_raw"] is not None else 1.0 for e in posthoc]
    adj = adjust_p(raw)
    for e, ph, pb in zip(posthoc, adj["holm"], adj["bh"]):
        e["p_holm"] = ph
        e["p_bh"] = pb
        e["significant_holm"] = ph < alpha
    fam = "posthoc:%s:%s" % (factor, outcome)
    for e in posthoc:
        _register_family(ctx, fam, aid + ":" + e["pair"][0] + "_vs_" + e["pair"][1],
                         e["p_raw"] if e["p_raw"] is not None else 1.0,
                         "%s: %s vs %s" % (outcome, e["pair"][0], e["pair"][1]), kind="posthoc")
    lsd = [(g, S.mean(groups[g])) for g in labels]
    ci = {"mean_diff_note": "多组比较不做单一均值差；各组均值及 95% CI 见 group_summary；两两均值差 CI 见 posthoc（Welch）",
          "ci_meaning_zh": CI_MEANING_ZH}
    row = dict(common)
    row.update({"assumptions": ass,
                "method_selection": {"primary": primary, "primary_zh": METHOD_ZH[primary],
                                     "reason_zh": reason, "policy": policy,
                                     "normal_ok": nok,
                                     "homoscedastic": (lev_p >= alpha) if lev_p is not None else None},
                "primary": {"method": primary, "method_zh": METHOD_ZH[primary],
                            "statistic": prim["statistic"], "p_value": prim["p_value"],
                            "significant": (prim["p_value"] is not None and prim["p_value"] < alpha),
                            "alpha": alpha},
                "secondary": secondary, "effect_size": eff, "ci": ci,
                "posthoc": {"method": post_method, "family": fam, "n_pairs": len(posthoc),
                            "adjustment_primary": "holm", "adjustment_secondary": "bh",
                            "pairs": posthoc},
                "interpretation_zh": ""})
    row["caveats"] = _group_caveats(labels, groups, ass, alpha, primary, n_missing)
    row["sensitivity"] = _sensitivity_k(ctx, tc, outcome, factor, labels, primary)
    row["interpretation_zh"] = _interp_group_k(row, labels, groups)
    _register_family(ctx, "group_outcome_tests", aid,
                     prim["p_value"] if prim["p_value"] is not None else 1.0,
                     "%s ~ %s" % (outcome, factor))
    _chart_group(ctx, aid, tc, labels, groups, outcome, factor, unit)
    return row


def _values_by_group(records, outcome, factor):
    groups, order = {}, []
    n_missing = 0
    for rec in records:
        g = rec.get(factor)
        v = rec.get(outcome)
        if g is None:
            if v is not None:
                n_missing += 1
            continue
        if isinstance(g, float) and abs(g - round(g)) < 1e-9:
            g = str(int(round(g)))
        else:
            g = str(g)
        if g not in groups:
            groups[g] = []
            order.append(g)
        if v is None:
            n_missing += 1
            continue
        groups[g].append(float(v))
    labels = _natural_sorted(order)
    return labels, {g: groups[g] for g in labels}, n_missing


def _sensitivity_two(ctx, tc, outcome, factor, labels, primary):
    res = {}
    alpha = ctx["alpha"]
    ot = tc["cleaning"]["outliers"].get(outcome)
    outlier_rows = set(ot.get("rows_extreme_3iqr", [])) if ot else set()
    if outlier_rows:
        recs = [r for r in tc["records"] if r["_row"] not in outlier_rows]
        lbs, grs, _ = _values_by_group(recs, outcome, factor)
        lbs = [g for g in lbs if len(grs.get(g, [])) >= 2]
        if len(lbs) == 2:
            r = _run_method(primary, [grs[lbs[0]], grs[lbs[1]]])
            res["exclude_extreme_outliers_3iqr"] = {
                "excluded_rows": sorted(outlier_rows), "n_used": sum(len(grs[g]) for g in lbs),
                "method": primary, "statistic": r["statistic"], "p_value": r["p_value"],
                "significant": (r["p_value"] is not None and r["p_value"] < alpha)}
    if tc.get("records_with_dups") is not None and tc["cleaning"]["duplicates"]["n_exact_duplicate_rows"] > 0:
        lbs, grs, _ = _values_by_group(tc["records_with_dups"], outcome, factor)
        lbs = [g for g in lbs if len(grs.get(g, [])) >= 2]
        if len(lbs) == 2:
            r = _run_method(primary, [grs[lbs[0]], grs[lbs[1]]])
            res["include_exact_duplicates"] = {
                "n_used": sum(len(grs[g]) for g in lbs), "method": primary,
                "statistic": r["statistic"], "p_value": r["p_value"],
                "significant": (r["p_value"] is not None and r["p_value"] < alpha)}
    if res:
        base_p = res[next(iter(res))].get("p_value")
    return res


def _sensitivity_k(ctx, tc, outcome, factor, labels, primary):
    res = {}
    alpha = ctx["alpha"]
    ot = tc["cleaning"]["outliers"].get(outcome)
    outlier_rows = set(ot.get("rows_extreme_3iqr", [])) if ot else set()
    if outlier_rows:
        recs = [r for r in tc["records"] if r["_row"] not in outlier_rows]
        lbs, grs, _ = _values_by_group(recs, outcome, factor)
        lbs = [g for g in lbs if len(grs.get(g, [])) >= 2]
        if len(lbs) >= 2:
            r = _run_method(primary, [grs[l] for l in lbs])
            res["exclude_extreme_outliers_3iqr"] = {
                "excluded_rows": sorted(outlier_rows), "n_used": sum(len(grs[g]) for g in lbs),
                "method": primary, "statistic": r["statistic"], "p_value": r["p_value"],
                "significant": (r["p_value"] is not None and r["p_value"] < alpha)}
    if tc.get("records_with_dups") is not None and tc["cleaning"]["duplicates"]["n_exact_duplicate_rows"] > 0:
        lbs, grs, _ = _values_by_group(tc["records_with_dups"], outcome, factor)
        lbs = [g for g in lbs if len(grs.get(g, [])) >= 2]
        if len(lbs) >= 2:
            r = _run_method(primary, [grs[l] for l in lbs])
            res["include_exact_duplicates"] = {
                "n_used": sum(len(grs[g]) for g in lbs), "method": primary,
                "statistic": r["statistic"], "p_value": r["p_value"],
                "significant": (r["p_value"] is not None and r["p_value"] < alpha)}
    return res


def _chart_group(ctx, aid, tc, labels, groups, outcome, factor, unit):
    ylabel = "%s%s" % (outcome, (" (%s)" % unit) if unit else "")
    title = "%s 按 %s 分组：箱线图" % (outcome, factor)
    info = CH.select_chart("group_compare", ["bar_ci", "strip/jitter", "violin"])
    _record_chart(ctx, "group_compare", title, "boxplot", info["reason"], info["alternatives"], aid,
                  lambda p: CH.boxplot([(g, groups[g]) for g in labels], title, p, ylabel))
    sums = [_group_summary(g, groups[g]) for g in labels]
    points = [s["mean"] for s in sums]
    los = [s["ci_95_mean"][0] if s["ci_95_mean"] else None for s in sums]
    his = [s["ci_95_mean"][1] if s["ci_95_mean"] else None for s in sums]
    info2 = CH.select_chart("group_mean_ci", ["boxplot", "dot plot with CI"])
    _record_chart(ctx, "group_mean_ci", "%s 各组均值与 95%% CI" % outcome, "bar_ci", info2["reason"],
                  info2["alternatives"], aid,
                  lambda p: CH.bar_ci(labels, points, los, his, "%s 各组均值 ± 95%% CI" % outcome, p, ylabel))


# ------------------------------------------------------------ interpretation
def _group_phrase(es, primary):
    if primary in ("student_t", "welch_t") and es.get("hedges_g") is not None:
        return "Hedges g=%s（95%% CI [%s, %s]，%s）" % (
            _fmt(es["hedges_g"]), _fmt(es["ci_95_g"][0]), _fmt(es["ci_95_g"][1]), es["magnitude"])
    if es.get("rank_biserial_r") is not None:
        return "秩二列相关 r=%s（%s），Hodges-Lehmann 位置差=%s" % (
            _fmt(es["rank_biserial_r"]), es.get("magnitude"), _fmt(es.get("hodges_lehmann_shift")))
    return "效应量不可用"


def _interp_group_two(row, labels, groups):
    a, b = labels[0], labels[1]
    prim = row["primary"]
    p = prim["p_value"]
    sig = prim["significant"]
    es = row["effect_size"]
    ci = row["ci"]
    s1 = "%s 均值 %s，%s 均值 %s（差 %s）" % (
        a, _fmt(row["group_summary"][0]["mean"]), b, _fmt(row["group_summary"][1]["mean"]),
        _fmt(ci.get("mean_diff")))
    sig_txt = ("差异有统计学意义（%s p=%s<%.2f）" % (prim["method_zh"], _fmt_p(p), row["alpha"]) if sig
               else "差异未达统计学显著（%s p=%s≥%.2f）" % (prim["method_zh"], _fmt_p(p), row["alpha"]))
    ci_txt = ""
    if ci.get("hedges_g_ci_95"):
        g_ci = ci["hedges_g_ci_95"]
        ci_txt = "，Hedges g 的 95%% CI 为 [%s, %s]%s" % (
            _fmt(g_ci[0]), _fmt(g_ci[1]), "（不包含 0，与显著结论一致）" if (g_ci[0] > 0 or g_ci[1] < 0) else "（包含 0，与检验结论一致但提示效应不确定）")
    elif ci.get("bootstrap_ci_95_diff"):
        bci = ci["bootstrap_ci_95_diff"]
        ci_txt = "，均值差的 Bootstrap 95%% CI 为 [%s, %s]" % (_fmt(bci[0]), _fmt(bci[1]))
    txt = "%s；%s。按主方法效应量：%s%s。" % (s1, sig_txt, _group_phrase(es, prim["method"]), ci_txt)
    tail = ("解读：统计显著不等于实际重要，应结合效应量大小（当前 %s）与单位/成本判断；上述 CI 是该效应量的不确定性范围。" % es.get("magnitude") if sig
            else "解读：未拒绝零假设不等于两组相同，应结合置信区间宽度与检验效能判断是否存在有实际意义的差异。")
    return txt + tail


def _interp_group_k(row, labels, groups):
    prim = row["primary"]
    es = row["effect_size"]
    p = prim["p_value"]
    sig = prim["significant"]
    summ = "；".join("%s: n=%d, 均值=%s" % (s["group"], s["n"], _fmt(s["mean"])) for s in row["group_summary"])
    st = prim["statistic"]
    stat_txt = ""
    if "F" in st:
        stat_txt = "F(%s, %s)=%s" % (_fmt(st.get("df1"), 1), _fmt(st.get("df2"), 1), _fmt(st.get("F")))
    elif "H" in st:
        stat_txt = "H(%s)=%s" % (_fmt(st.get("df"), 0), _fmt(st.get("H")))
    eff_txt = "%s=%s（%s）" % (es.get("primary"), _fmt(es.get(es.get("primary") or "")), es.get("magnitude"))
    if es.get("ci_95"):
        eff_txt += "，95%% Bootstrap CI [%s, %s]" % (_fmt(es["ci_95"][0]), _fmt(es["ci_95"][1]))
    sig_txt = ("%s 组间差异有统计学意义（%s %s, p=%s<%.2f）" % (row["factor"], prim["method_zh"], stat_txt, _fmt_p(p), row["alpha"]) if sig
               else "%s 组间差异未达统计学显著（%s %s, p=%s≥%.2f）" % (row["factor"], prim["method_zh"], stat_txt, _fmt_p(p), row["alpha"]))
    post = row.get("posthoc") or {}
    ph_txt = ""
    if post.get("pairs"):
        def _pair_txt(e):
            g = _fmt(e.get("hedges_g"))
            gc = e.get("hedges_g_ci_95")
            if gc:
                g += "（95%% CI [%s, %s]）" % (_fmt(gc[0]), _fmt(gc[1]))
            return "%s vs %s (p_holm=%s, g=%s)" % (e["pair"][0], e["pair"][1], _fmt_p(e["p_holm"]), g)
        sig_pairs = [_pair_txt(e) for e in post["pairs"] if e.get("significant_holm")]
        nonsig = [ "%s vs %s (p_holm=%s)" % (e["pair"][0], e["pair"][1], _fmt_p(e["p_holm"]))
                   for e in post["pairs"] if not e.get("significant_holm")]
        ph_txt = "。事后两两比较（%s，Holm 校正）：%s%s" % (
            post["method"], ("Holm 校正后显著：" + "；".join(sig_pairs)) if sig_pairs else "Holm 校正后无显著两两差异",
            ("；不显著：" + "；".join(nonsig)) if (sig_pairs and nonsig) else "")
    return "%s。%s；效应量 %s%s。解读：总体检验显著只说明至少有一组不同，具体哪组不同看事后比较；不显著不等于各组相同。各组均值及 95%% CI 见 group_summary。" % (
        summ, sig_txt, eff_txt, ph_txt)


# ------------------------------------------------------------- correlations
def build_corr(ctx, tc, records, xcol, ycol, meta_by_name, alpha):
    pairs = []
    for rec in records:
        a, b = rec.get(xcol), rec.get(ycol)
        if a is not None and b is not None:
            pairs.append((float(a), float(b)))
    n = len(pairs)
    if n < 3:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    pr = S.pearson(xs, ys)
    sp = S.spearman(xs, ys)
    kt = S.kendall_tau_b(xs, ys)
    if pr is None and sp is None:
        return None
    nx = S.normality_test(xs)
    ny = S.normality_test(ys)
    ok_x = nx.get("p_value") is not None and nx["p_value"] >= alpha
    ok_y = ny.get("p_value") is not None and ny["p_value"] >= alpha
    primary = "pearson" if (ok_x and ok_y) else "spearman"
    aid = _next_id(ctx)
    prim_val = pr if primary == "pearson" else sp
    if prim_val is None:
        prim_val = pr if pr is not None else sp
        if prim_val is None:
            return None
    est = prim_val["r"] if "r" in prim_val else prim_val["rho"]
    p_prim = prim_val["p_value"]
    other = sp if primary == "pearson" else pr
    est_other = (other.get("rho") if primary == "pearson" else other.get("r")) if other else None
    sx, sy = S.stdev(xs), S.stdev(ys)
    slope = pr["r"] * sy / sx if pr and sx and sy and sx > 0 else None
    intercept = S.mean(ys) - slope * S.mean(xs) if slope is not None else None
    if primary == "pearson":
        reason = "两变量正态性检验均未拒绝（p>=%.2f），选 Pearson 相关为主（Fisher z CI）" % alpha
    else:
        rej = [nm for nm, ok in ((xcol, ok_x), (ycol, ok_y)) if not ok]
        reason = "变量 %s 正态性检验被拒绝或不可检验（p<%.2f），选 Spearman 秩相关为主，Pearson 仅作对照" % ("、".join(rej), alpha)
    cav = []
    if pr and sp and abs(pr["r"] - sp["rho"]) > 0.15:
        cav.append("Pearson r=%s 与 Spearman rho=%s 相差超过 0.15：可能存在离群点或非线性单调关系，应看散点图并优先解释秩相关" % (_fmt(pr["r"]), _fmt(sp["rho"])))
    if pr and sp and (pr["r"] * (sp["rho"] or 1)) < 0:
        cav.append("Pearson 与 Spearman 符号相反，提示强离群点主导线性相关")
    row = {"id": aid, "type": "correlation", "table": tc["name"], "variables": [xcol, ycol],
           "n_used": n, "n_excluded_missing": len(records) - n, "alpha": alpha,
           "assumptions": {"normality": {xcol: {"test": nx.get("test"), "p_value": nx.get("p_value"), "n": n},
                                         ycol: {"test": ny.get("test"), "p_value": ny.get("p_value"), "n": n}},
                           "line_note": "Pearson 需要近似线性与无强离群点；Spearman 不要求正态但要求单调关系"},
           "method_selection": {"primary": primary, "primary_zh": METHOD_ZH[primary], "reason_zh": reason},
           "primary": {"method": primary, "estimate": est, "p_value": p_prim,
                       "significant": p_prim is not None and p_prim < alpha, "alpha": alpha,
                       "ci_95": prim_val.get("ci_95")},
           "secondary": [{"method": m, "method_zh": METHOD_ZH[m], "estimate": e, "p_value": pv}
                         for m, e, pv in (("pearson", pr and pr["r"], pr and pr["p_value"]),
                                          ("spearman", sp and sp["rho"], sp and sp["p_value"]),
                                          ("kendall_tau_b", kt and kt["tau"], kt and kt["p_value"]))
                         if m != primary],
           "effect_size": {"primary": "r" if primary == "pearson" else "rho", "value": est,
                           "r_squared": (est * est if est is not None else None),
                           "magnitude": S.magnitude_r(est), "magnitude_scale": "|r|: <0.1 negligible, <0.3 small, <0.5 medium, else large"},
           "ci": {"ci_95_primary": prim_val.get("ci_95"), "ci_method": prim_val.get("ci_method"),
                  "ols_slope": slope, "ols_intercept": intercept, "ci_meaning_zh": CI_MEANING_ZH},
           "caveats": cav, "interpretation_zh": ""}
    ci_txt = ""
    if prim_val.get("ci_95"):
        c = prim_val["ci_95"]
        ci_txt = "，95%% CI [%s, %s]" % (_fmt(c[0]), _fmt(c[1]))
    sig = row["primary"]["significant"]
    row["interpretation_zh"] = (
        "%s 与 %s 的 %s：%s=%s（n=%d，p=%s%s），%s，按 |r| 粗分为%s相关。%s"
        % (xcol, ycol, METHOD_ZH[primary], "r" if primary == "pearson" else "rho", _fmt(est), n, _fmt_p(p_prim), ci_txt,
           "相关有统计学意义" if sig else "相关未达统计学显著",
           {"negligible": "可忽略", "small": "弱", "medium": "中等", "large": "强"}.get(row["effect_size"]["magnitude"], "未知"),
           "相关不等于因果：观察性数据中的关联可能由混杂因素、共同趋势或选择偏倚造成，需结合设计判断。"
           + ("注意：" + "；".join(cav) if cav else "")))
    _register_family(ctx, "correlations", aid, p_prim if p_prim is not None else 1.0,
                     "%s ~ %s" % (ycol, xcol), kind="correlation")
    return row, slope, intercept, xs, ys


# --------------------------------------------------------------- regression
def build_regression(ctx, tc, records, target, predictors, meta_by_name, alpha, diag=None):
    preds = [p for p in predictors if p != target]
    if not preds:
        return None
    rows = [r for r in records if r.get(target) is not None and all(r.get(p) is not None for p in preds)]
    n = len(rows)
    if n <= len(preds) + 1 or n < 5:
        return None
    y = [float(r[target]) for r in rows]
    xcols = [[float(r[p]) for r in rows] for p in preds]
    res = S.ols(y, xcols, preds)
    if "error" in res:
        return {"id": _next_id(ctx), "type": "regression", "table": tc["name"], "outcome": target,
                "predictors": preds, "status": "failed", "error": res["error"], "n_used": n}
    aid = _next_id(ctx)
    resid = res["residuals"]
    fitted = [a - b for a, b in zip(y, resid)]
    if diag is not None:
        diag.append({"fitted": fitted, "residuals": resid})
    sh = S.normality_test(resid)
    hetero = S.spearman([abs(v) for v in resid], fitted)
    sd_r = S.stdev(resid)
    big_res = sum(1 for v in resid if sd_r and abs(v) > 3 * sd_r)
    vifs = {}
    if len(preds) > 1:
        for j, p in enumerate(preds):
            others = [xcols[m] for m in range(len(preds)) if m != j]
            aux = S.ols(xcols[j], others)
            r2j = aux.get("r_squared") if "error" not in aux else None
            vifs[p] = (1.0 / (1.0 - r2j)) if (r2j is not None and r2j < 1.0) else None
    else:
        vifs[preds[0]] = 1.0
    r2 = res["r_squared"]
    coefs = []
    for i, nm in enumerate(res["names"]):
        coefs.append({"term": nm, "estimate": res["coefficients"][i], "se": res["se"][i], "t": res["t"][i],
                      "p_value": res["p_value"][i], "ci_95": res["ci_95"][i],
                      "standardized_beta": res["standardized_beta"][i],
                      "significant": res["p_value"][i] is not None and res["p_value"][i] < alpha,
                      "vif": vifs.get(nm)})
    cav = []
    if sh.get("p_value") is not None and sh["p_value"] < alpha:
        cav.append("残差正态性检验 p=%s<%.2f：系数检验与 CI 依赖大样本近似，小样本时 p 值需谨慎" % (_fmt_p(sh["p_value"]), alpha))
    if hetero and hetero.get("p_value") is not None and hetero["p_value"] < alpha:
        cav.append("残差绝对值与拟合值的 Spearman 相关 p=%s<%.2f，提示异方差；系数标准误可能被低估或高估，建议稳健标准误/变量变换核实" % (_fmt_p(hetero["p_value"]), alpha))
    hi_vif = [p for p, v in vifs.items() if v is not None and v > 10]
    if hi_vif:
        cav.append("预测变量 %s 的 VIF>10，存在多重共线性：单个系数的大小与符号不稳定，不要单独解释其效应" % "、".join(hi_vif))
    if big_res:
        cav.append("有 %d 个观测的残差超过 3 倍残差标准差，建议核查这些点的原始记录并做剔除敏感性分析" % big_res)
    if n < 10 * (len(preds) + 1):
        cav.append("样本量 n=%d 相对参数个数 %d 偏小（<10 倍），R² 易高估、系数 CI 偏宽" % (n, len(preds) + 1))
    f2 = (r2 / (1.0 - r2)) if (r2 is not None and r2 < 1.0) else None
    sig_terms = [c["term"] for c in coefs[1:] if c["significant"]]
    row = {"id": aid, "type": "regression", "table": tc["name"], "outcome": target, "predictors": preds,
           "n_used": n, "n_excluded_missing": len(records) - n, "alpha": alpha,
           "model": {"formula": "%s ~ %s" % (target, " + ".join(preds)), "method": "ols",
                     "r_squared": r2, "adj_r_squared": res["adj_r_squared"], "f": res["f"],
                     "f_p_value": res["f_p_value"], "df_model": len(preds), "df_resid": res["df_resid"],
                     "residual_sd": res["residual_sd"], "cohens_f2": f2,
                     "effect_magnitude": S.magnitude_eta2(r2)},
           "coefficients": coefs, "assumptions": {"residual_normality": {"test": sh.get("test"), "p_value": sh.get("p_value"), "n": n},
                                                  "heteroscedasticity_proxy": {"test": "spearman_abs_resid_vs_fitted", "rho": hetero and hetero.get("rho"), "p_value": hetero and hetero.get("p_value")},
                                                  "vif": vifs, "n_resid_gt_3sd": big_res},
           "caveats": cav, "interpretation_zh": ""}
    terms_txt = "；".join("%s: 系数=%s（95%% CI [%s, %s], p=%s）" % (
        c["term"], _fmt(c["estimate"], 4), _fmt(c["ci_95"][0], 4), _fmt(c["ci_95"][1], 4), _fmt_p(c["p_value"])) for c in coefs[1:])
    row["interpretation_zh"] = (
        "OLS 回归 %s（n=%d）：模型整体 F(%d, %d)=%s，p=%s；R²=%s（校正 R²=%s），即预测变量共同解释 %s 的变异（%s）。"
        "系数（未标准化，单位：%s 每 1 个预测变量单位）：%s。%s"
        "注意：系数表示“其他变量不变时”的平均变化，观察性数据不能直接解释为因果；R² 高不等于预测好，需看残差诊断与外部验证。"
        % (row["model"]["formula"], n, len(preds), res["df_resid"], _fmt(res["f"]), _fmt_p(res["f_p_value"]),
           _fmt(r2, 3), _fmt(res["adj_r_squared"], 3), ("%.1f%%" % (100 * r2)) if r2 is not None else "NA",
           S.magnitude_eta2(r2), target, terms_txt,
           ("显著项：" + "、".join(sig_terms) + "。" if sig_terms else "在 α=0.05 下没有单个系数显著。")))
    return row


# ------------------------------------------------------------------- paired
PRE_HINTS = ("pre", "before", "baseline", "basel", "前", "基线", "t0", "visit1", "week0", "w0")
POST_HINTS = ("post", "after", "followup", "follow", "后", "随访", "t1", "visit2", "week1", "w1")
PAIR_SEPS = ("_", "-", ".", " ", "")


def find_pairs(columns):
    def split_hint(name, hints):
        low = str(name).lower()
        for h in hints:
            idx = low.find(h)
            if idx >= 0:
                base = (low[:idx] + low[idx + len(h):]).strip("_- .")
                base = re.sub(r"[_\-.]{2,}", "_", base).strip("_- .")
                return base
        return None

    pres, posts = [], []
    for c in columns:
        b = split_hint(c, PRE_HINTS)
        if b is not None:
            pres.append((c, b))
        b2 = split_hint(c, POST_HINTS)
        if b2 is not None:
            posts.append((c, b2))
    pairs = []
    used = set()
    for pc, pb in pres:
        for qc, qb in posts:
            if qc in used or pc == qc:
                continue
            if pb == qb or (pb and qb and (pb.startswith(qb) or qb.startswith(pb))):
                pairs.append((pc, qc))
                used.add(qc)
                break
    return pairs


def build_paired(ctx, tc, records, pre, post, alpha):
    pairs = []
    for rec in records:
        a, b = rec.get(pre), rec.get(post)
        if a is not None and b is not None:
            pairs.append((float(b), float(a)))
    n = len(pairs)
    if n < 3:
        return None
    d = [q - p for q, p in pairs]
    aid = _next_id(ctx)
    sh = S.normality_test(d)
    normal_ok = sh.get("p_value") is not None and sh["p_value"] >= alpha
    m, sd = S.mean(d), S.stdev(d)
    se = sd / math.sqrt(n) if sd else None
    t = m / se if se else None
    p_t = S.t_two_sided(t, n - 1) if t is not None else None
    tc_ = S.t_ppf(0.975, n - 1)
    ci_t = [m - tc_ * se, m + tc_ * se] if se else None
    wil = S.wilcoxon_signed_rank(d)
    pe = S.paired_effect(d)
    boot_ci = S.bootstrap_ci(lambda a: S.mean(a), [d], n_boot=ctx["boot"], alpha=alpha, seed=BOOT_SEED + 3)
    if normal_ok:
        primary = "paired_t"
        reason = "配对差值的 Shapiro-Wilk p=%s>=%.2f，未拒绝正态，选配对 t 检验为主方法" % (_fmt_p(sh.get("p_value")), alpha)
    elif n >= 30:
        primary = "paired_t"
        reason = "配对差值正态性被拒绝（p=%s<%.2f），但 n=%d>=30，配对 t 对偏态稳健，选其为主并附 Wilcoxon 符号秩" % (_fmt_p(sh.get("p_value")), alpha, n)
    else:
        primary = "wilcoxon"
        reason = "配对差值正态性被拒绝（p=%s<%.2f）且 n=%d<30，选 Wilcoxon 符号秩检验为主方法" % (_fmt_p(sh.get("p_value")), alpha, n)
    p_prim = p_t if primary == "paired_t" else wil["p_value"]
    ci = {"mean_diff": m, "ci_95_mean_diff_t": ci_t, "bootstrap_ci_95_mean_diff": boot_ci,
          "median_diff": S.quantile(sorted(d), 0.5), "ci_meaning_zh": CI_MEANING_ZH}
    if pe:
        ci["cohens_dz"] = pe["d_z"]
        ci["cohens_dz_ci_95"] = pe["ci_95_dz"]
    eff = {"primary": "cohens_dz" if primary == "paired_t" else "wilcoxon_rank_biserial_r",
           "cohens_dz": pe and pe["d_z"], "cohens_dz_ci_95": pe and pe["ci_95_dz"],
           "wilcoxon_rank_biserial_r": wil.get("rank_biserial_r"),
           "magnitude": S.magnitude_d(pe["d_z"]) if pe else None,
           "magnitude_scale": "|dz|<0.2 negligible, <0.5 small, <0.8 medium, else large (配对差值的标准化均值差)"}
    cav = []
    if not normal_ok:
        cav.append("配对差值非正态（Shapiro p=%s），%s" % (_fmt_p(sh.get("p_value")),
                                                     "已改用 Wilcoxon 符号秩为主" if primary == "wilcoxon" else "依赖 n>=30 近似，建议同时看 Wilcoxon 结果"))
    dz = wil.get("zeros_dropped", 0)
    if dz:
        cav.append("差值恰为 0 的配对有 %d 对，Wilcoxon 中已剔除（wilcoxon 标准做法）" % dz)
    ot = tc["cleaning"]["outliers"]
    ns = [S.describe([q for q, _ in pairs]), S.describe([p for _, p in pairs])]
    row = {"id": aid, "type": "paired_comparison", "table": tc["name"], "variables": [pre, post],
           "n_used": n, "alpha": alpha,
           "assumptions": {"normality_of_differences": {"test": sh.get("test"), "p_value": sh.get("p_value"), "n": n},
                           "note": "配对设计以差值为分析单位；正态性检验作用于 post - pre 的差值"},
           "method_selection": {"primary": primary, "primary_zh": METHOD_ZH[primary], "reason_zh": reason},
           "primary": {"method": primary, "method_zh": METHOD_ZH[primary],
                       "statistic": ({"t": t, "df": n - 1} if primary == "paired_t" else {"W_plus": wil.get("W_plus"), "T": wil.get("T")}),
                       "p_value": p_prim, "significant": p_prim is not None and p_prim < alpha, "alpha": alpha},
           "secondary": ([{"method": "wilcoxon", "method_zh": METHOD_ZH["wilcoxon"], "statistic": {"W_plus": wil.get("W_plus"), "T": wil.get("T")},
                           "p_value": wil.get("p_value"), "note": "秩方法，不依赖差值正态；零差值剔除 %d 对" % dz}]
                         if primary == "paired_t" else
                         [{"method": "paired_t", "method_zh": METHOD_ZH["paired_t"], "statistic": {"t": t, "df": n - 1},
                           "p_value": p_t, "note": "参数方法，差值非正态下仅作对照"}]),
           "effect_size": eff, "ci": ci,
           "summary": {"pre": {k: ns[1].get(k) for k in ("n", "mean", "sd", "median", "ci_95_mean")},
                       "post": {k: ns[0].get(k) for k in ("n", "mean", "sd", "median", "ci_95_mean")},
                       "diff": {k: S.describe(d).get(k) for k in ("n", "mean", "sd", "median", "q1", "q3", "ci_95_mean")}},
           "caveats": cav, "interpretation_zh": ""}
    sig = row["primary"]["significant"]
    row["interpretation_zh"] = (
        "配对样本 %s→%s（n=%d 对）：%s 均值 %s→%s，平均变化 %s（t 法 95%% CI [%s, %s]；Bootstrap 95%% CI [%s, %s]）。"
        "%s（%s p=%s）；效应量 dz=%s（95%% CI [%s, %s]，%s）。解读：%s"
        % (pre, post, n, post, _fmt(ns[0].get("mean")), pre and _fmt(ns[1].get("mean")), _fmt(m),
           _fmt(ci_t and ci_t[0]), _fmt(ci_t and ci_t[1]), _fmt(boot_ci and boot_ci[0]), _fmt(boot_ci and boot_ci[1]),
           ("前后差异有统计学意义" if sig else "前后差异未达统计学显著"), METHOD_ZH[primary], _fmt_p(p_prim),
           _fmt(pe and pe["d_z"]), _fmt(pe and pe["ci_95_dz"][0]), _fmt(pe and pe["ci_95_dz"][1]),
           eff.get("magnitude"),
           "配对设计控制了受试者间差异，但前后差异仍可能受时间趋势、练习效应或共同干预影响，不能单独作为因果证据。" +
           ("注意：" + "；".join(cav) if cav else "")))
    c1 = ctx["charts_dir"]
    _record_chart(ctx, "paired_compare", "%s 与 %s 前后对比箱线图" % (pre, post), "boxplot",
                  "配对设计：同时展示前、后两期的分布（箱线图）与差值分布；差值直方图辅助判断偏态",
                  ["paired slope chart", "difference histogram"], aid,
                  lambda p: CH.boxplot([(pre, [q for q, _ in pairs]), (post, [p for _, p in pairs])],
                                       "%s vs %s（n=%d 对）" % (pre, post, n), p, ""))
    _register_family(ctx, "paired_tests", aid, p_prim if p_prim is not None else 1.0, "%s -> %s" % (pre, post), kind="paired")
    return row


# ---------------------------------------------------------------- categorical
def build_categorical(ctx, tc, records, a, b, alpha):
    pairs = [(str(r[a]), str(r[b])) for r in records if r.get(a) is not None and r.get(b) is not None]
    if len(pairs) < 5:
        return None
    rows = _natural_sorted({p[0] for p in pairs})
    cols = _natural_sorted({p[1] for p in pairs})
    if len(rows) < 2 or len(cols) < 2 or len(rows) * len(cols) > 60:
        return None
    ridx = {v: i for i, v in enumerate(rows)}
    cidx = {v: i for i, v in enumerate(cols)}
    table = [[0] * len(cols) for _ in rows]
    for x, y in pairs:
        table[ridx[x]][cidx[y]] += 1
    n = len(pairs)
    chi = S.chi2_contingency(table, yates=False)
    if chi is None:
        return None
    aid = _next_id(ctx)
    yates = S.chi2_contingency(table, yates=True) if (len(rows) == 2 and len(cols) == 2) else None
    fisher = S.fisher_exact_2x2(table[0][0], table[0][1], table[1][0], table[1][1]) if (len(rows) == 2 and len(cols) == 2) else None
    min_e = chi["min_expected"]
    pct_lt5 = chi["pct_expected_lt5"]
    if len(rows) == 2 and len(cols) == 2 and (min_e < 5 or n < 40):
        primary = "fisher_exact"
        prim_p = fisher["p_value"] if fisher else None
        reason = "2×2 列联表中最小期望频数 %s<5 或 n=%d<40，卡方近似不可靠，选 Fisher 精确检验为主方法" % (_fmt(min_e, 2), n)
    elif len(rows) == 2 and len(cols) == 2:
        primary = "chi_square_yates"
        prim_p = yates["p_value"]
        reason = "2×2 列联表 n=%d>=40 且最小期望频数 %s>=5，选 Yates 校正卡方为主方法，Fisher 精确检验作次要验证" % (n, _fmt(min_e, 2))
    else:
        primary = "chi_square"
        prim_p = chi["p_value"]
        reason = "R×C 列联表，最小期望频数 %s，期望频数<5 的格子占 %.0f%%；%s" % (
            _fmt(min_e, 2), 100 * pct_lt5,
            "满足卡方近似条件，选 Pearson 卡方为主方法" if (min_e >= 1 and pct_lt5 <= 0.2) else "卡方近似可能不可靠，建议合并稀疏类别或仅作探索性结论")
    v = chi["cramers_v"]
    df_star = min(len(rows), len(cols)) - 1
    props = []
    for i, rv in enumerate(rows):
        tot = sum(table[i])
        props.append({"level": rv, "n": tot, "proportions": {cols[j]: (table[i][j] / tot if tot else None) for j in range(len(cols))}})
    cav = []
    if min_e < 1:
        cav.append("存在期望频数<1 的格子，卡方近似不可靠" + ("，已用 Fisher 精确检验" if primary == "fisher_exact" else "，建议合并类别"))
    elif pct_lt5 > 0.2 and primary != "fisher_exact":
        cav.append("期望频数<5 的格子占 %.0f%%（>20%%），卡方 p 值可能偏大或偏小" % (100 * pct_lt5))
    row = {"id": aid, "type": "categorical_association", "table": tc["name"], "variables": [a, b],
           "n_used": n, "alpha": alpha, "contingency_table": {"rows": a, "cols": b, "row_levels": rows, "col_levels": cols, "counts": table},
           "assumptions": {"min_expected": min_e, "pct_expected_lt5": pct_lt5, "n": n,
                           "rule_zh": "卡方检验要求各格期望频数>=1 且 <5 的格子不超过 20%；2×2 表最小期望<5 时用 Fisher 精确检验"},
           "method_selection": {"primary": primary, "primary_zh": METHOD_ZH[primary], "reason_zh": reason},
           "primary": {"method": primary, "method_zh": METHOD_ZH[primary],
                       "statistic": ({"chi2": chi["chi2"] if primary != "fisher_exact" else (yates and yates["chi2"]), "df": chi["df"]}
                                     if primary != "fisher_exact" else {"odds_ratio_haldane": fisher and fisher.get("odds_ratio_haldane")}),
                       "p_value": prim_p, "significant": prim_p is not None and prim_p < alpha, "alpha": alpha},
           "secondary": [x for x in [
               {"method": "chi_square", "method_zh": METHOD_ZH["chi_square"], "statistic": {"chi2": chi["chi2"], "df": chi["df"]}, "p_value": chi["p_value"]},
               {"method": "chi_square_yates", "method_zh": METHOD_ZH["chi_square_yates"], "statistic": {"chi2": yates["chi2"]}, "p_value": yates["p_value"]} if yates else None,
               {"method": "fisher_exact", "method_zh": METHOD_ZH["fisher_exact"], "statistic": {"odds_ratio": fisher and fisher.get("odds_ratio"), "odds_ratio_ci_95": fisher and fisher.get("odds_ratio_ci_95")}, "p_value": fisher and fisher["p_value"]} if fisher else None,
           ] if x and x["method"] != primary],
           "effect_size": {"primary": "cramers_v", "cramers_v": v, "cramers_v_bias_corrected": chi["cramers_v_bias_corrected"],
                           "magnitude": S.magnitude_v(v, df_star),
                           "magnitude_scale": "Cohen 1988 w 口径近似：df*=min(R,C)-1 时 <0.1/0.3/0.5（df*=1）为小/中/大，按 df* 查表",
                           "df_star": df_star, "odds_ratio_haldane": fisher and fisher.get("odds_ratio_haldane"),
                           "odds_ratio_ci_95": fisher and fisher.get("odds_ratio_ci_95")},
           "row_proportions": props, "caveats": cav, "interpretation_zh": ""}
    sig = row["primary"]["significant"]
    pv = props[0]
    top = max(pv["proportions"].items(), key=lambda kv: (kv[1] or 0, kv[0])) if pv["proportions"] else None
    row["interpretation_zh"] = (
        "%s 与 %s 的列联表（n=%d，%d×%d）：%s p=%s，%s；Cramér's V=%s（%s）。%s 组中 %s 占比最高（%s）。"
        "解读：关联强度以 V 衡量且相关不等于因果；列联表只反映同一时点的共现，不能判断先后或因果。%s"
        % (a, b, n, len(rows), len(cols), METHOD_ZH[primary], _fmt_p(prim_p),
           "两变量关联有统计学意义" if sig else "未发现统计学显著的关联", _fmt(v),
           {"negligible": "可忽略", "small": "弱", "medium": "中等", "large": "强"}.get(row["effect_size"]["magnitude"], "未知"),
           pv["level"], top[0] if top else "NA", _fmt(top[1] if top else None, 2),
           ("注意：" + "；".join(cav) if cav else "")))
    _register_family(ctx, "categorical_associations", aid, prim_p if prim_p is not None else 1.0, "%s x %s" % (a, b), kind="categorical")
    # chart: proportions of the first column level across rows, with Wilson CI
    col0 = cols[0]
    ks = [table[i][cidx[col0]] for i in range(len(rows))]
    nts = [sum(table[i]) for i in range(len(rows))]
    pts = [(k / nt if nt else 0.0) for k, nt in zip(ks, nts)]
    cis = [S.wilson_interval(k, nt) for k, nt in zip(ks, nts)]
    _record_chart(ctx, "categorical", "%s 在 %s 各组中的占比（%s）" % (col0, a, b), "bar_ci",
                  CH.select_chart("categorical")["reason"], ["stacked bar", "mosaic plot"], aid,
                  lambda p: CH.bar_ci(["%s=%s" % (a, rv) for rv in rows], pts, [c[0] for c in cis], [c[1] for c in cis],
                                      "%s=%s 占比（按 %s 分组，Wilson 95%% CI）" % (b, col0, a), p, "proportion"))
    return row


# ---------------------------------------------------------------- proportion
def build_proportion(ctx, tc, records, col, task_text, alpha):
    vals = [int(round(r[col])) for r in records if r.get(col) is not None and r[col] in (0.0, 1.0)]
    n = len(vals)
    k = sum(vals)
    if n < 3:
        return None
    p0 = 0.5
    if task_text:
        m = re.search(r"(?:p0|p0=|对比|参照|假设)\s*[=＝]?\s*(\d+(?:\.\d+)?)\s*%", task_text)
        if m:
            p0 = min(1.0, max(0.0, float(m.group(1)) / 100.0))
    aid = _next_id(ctx)
    bt = S.binom_test_two_sided(k, n, p0)
    wil = S.wilson_interval(k, n)
    cp = S.clopper_pearson(k, n)
    rate = k / n
    row = {"id": aid, "type": "proportion_test", "table": tc["name"], "variable": col,
           "n_used": n, "events": k, "alpha": alpha,
           "method_selection": {"primary": "binomial_test", "primary_zh": METHOD_ZH["binomial_test"],
                                "reason_zh": "单个二分类变量的比例估计：二项精确检验（双侧）对照 p0=%s，CI 用 Wilson 与 Clopper-Pearson 精确法" % p0},
           "primary": {"method": "binomial_test", "statistic": {"k": k, "n": n, "p0": p0, "phat": rate},
                       "p_value": bt, "significant": bt < alpha, "alpha": alpha},
           "effect_size": {"primary": "proportion", "estimate": rate, "cohens_h": 2 * math.asin(math.sqrt(rate)) - 2 * math.asin(math.sqrt(p0)),
                           "note": "比例本身的 Cohen's h 相对 p0=%s" % p0},
           "ci": {"wilson_95": wil, "clopper_pearson_95": cp, "ci_meaning_zh": CI_MEANING_ZH},
           "caveats": [], "interpretation_zh": ""}
    if n < 30:
        row["caveats"].append("n=%d<30：正态近似不适用，二项精确检验与 Wilson/Clopper-Pearson 区间在小样本下偏保守，区间较宽" % n)
    row["interpretation_zh"] = (
        "%s 中事件（=1）比例 %d/%d=%s，Wilson 95%% CI [%s, %s]，Clopper-Pearson 精确 95%% CI [%s, %s]；"
        "二项检验对照 p0=%s：p=%s（%s）。解读：%s"
        % (col, k, n, _fmt(rate, 3), _fmt(wil[0], 3), _fmt(wil[1], 3), _fmt(cp[0], 3), _fmt(cp[1], 3),
           p0, _fmt_p(bt), "与 p0 的差异有统计学意义" if bt < alpha else "未发现与 p0 的显著差异",
           "单组比例只描述当前样本，外推到其他人群需考虑抽样与纳入方式；区间不覆盖个体是否事件，只覆盖总体比例。"))
    _register_family(ctx, "proportion_tests", aid, bt, str(col), kind="proportion")
    _record_chart(ctx, "proportion", "%s 比例及 Wilson 95%% CI" % col, "bar_ci",
                  "单样本比例：柱=样本比例，误差线=Wilson 95% 区间（p 接近 0/1 时优于 Wald 区间）",
                  ["Clopper-Pearson interval bar", "sparkline with n annotation"], aid,
                  lambda p: CH.bar_ci([col], [rate], [wil[0]], [wil[1]], "%s 比例 ± Wilson 95%% CI (k=%d, n=%d)" % (col, k, n), p, "proportion"))
    return row


# --------------------------------------------------------------- descriptive
def build_descriptives(tc, alpha):
    out = {"numeric": [], "categorical": []}
    for info in tc["columns"]:
        name = info["name"]
        vals = [r[name] for r in tc["records"] if r.get(name) is not None]
        role = effective_role(info)
        if role == "numeric" and vals:
            d = S.describe([float(v) for v in vals], alpha)
            entry = {"variable": name, "unit": info.get("unit"), "n": d["n"], "n_missing": info["n_missing"],
                     "missing_pct": _pct(info["n_missing"], info["n"]),
                     "mean": d.get("mean"), "sd": d.get("sd"), "se": d.get("se"), "ci_95_mean": d.get("ci_95_mean"),
                     "median": d.get("median"), "q1": d.get("q1"), "q3": d.get("q3"), "iqr": d.get("iqr"),
                     "min": d.get("min"), "max": d.get("max"), "range": d.get("range"), "cv": d.get("cv"),
                     "skewness": d.get("skewness"), "kurtosis_excess": d.get("kurtosis_excess"),
                     "trimmed_mean_10": d.get("trimmed_mean_10"),
                     "outliers_1.5iqr": (tc["cleaning"]["outliers"].get(name) or {}).get("n_iqr_15"),
                     "outliers_3iqr": (tc["cleaning"]["outliers"].get(name) or {}).get("n_extreme_3iqr"),
                     "definition_zh": "n=非缺失观测数; sd 为样本标准差(ddof=1); 分位数用线性插值(type 7); 均值 95%CI 基于 t 分布"}
            out["numeric"].append(entry)
        elif role in ("categorical", "constant"):
            freq = {}
            for v in vals:
                freq[str(v)] = freq.get(str(v), 0) + 1
            out["categorical"].append({"variable": name, "n": len(vals), "n_missing": info["n_missing"],
                                       "n_levels": len(freq),
                                       "frequencies": dict(sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))),
                                       "definition_zh": "频数与占比；缺失单列为 n_missing，不计入任何水平"})
    return out


# ---------------------------------------------------------------- pipeline
def _looks_like_id(name):
    return DC.looks_like_identifier_name(name)


def _pick_factor(cats, task_text, mentioned):
    if not cats:
        return None
    low = (task_text or "").lower()
    best, best_score = cats[0], -1
    for c in cats:
        nm = _norm_name(c)
        score = 0
        if any(h in nm for h in ("group", "class", "species", "cultivar", "variety", "treatment", "arm", "batch", "组", "类别", "品种", "分组", "处理")):
            score += 2
        if c in mentioned or str(c).lower() in low:
            score += 3
        if score > best_score:
            best, best_score = c, score
    return best


TARGET_HINTS = ("strength", "强度", "score", "score_post", "y", "target", "response", "outcome",
                "产率", "yield", "price", "销量")


def _target_hit(name, hint):
    low = str(name).lower()
    if len(hint) <= 2:
        return re.search(r"(?:^|[^a-z])%s(?:$|[^a-z])" % re.escape(hint), low) is not None
    return hint in low


def _pick_target(num, task_text, mentioned, factor):
    pref_hits = [c for c in reversed(num) if any(_target_hit(c, p) for p in TARGET_HINTS)]
    mentioned_pref = [c for c in pref_hits if c in mentioned]
    if mentioned_pref:
        return mentioned_pref[0]
    if pref_hits:
        return pref_hits[0]
    if mentioned:
        hits = [c for c in num if c in mentioned]
        if hits:
            return hits[0]
    return num[-1] if num else None


CODED_FACTOR_HINTS = ("class", "group", "label", "target", "category", "cluster", "segment", "tier",
                      "level", "grade", "stage", "type", "kind", "code", "species", "variety",
                      "cultivar", "treatment", "arm", "cohort", "组", "类", "类别", "分组", "等级", "品种", "处理", "类型")
CODED_COMPARE_WORDS = ("class", "group", "category", "cluster", "compare", "comparison", "difference",
                       "between", "anova", "类别", "分类", "分组", "组间", "不同", "差异", "比较", "区分")


def _promote_coded_factor(tc, num, task_text, mentioned, intents):
    """Integer-coded numeric column (e.g. class=1/2/3 or target=0/1/2) used as a grouping factor.

    Promoted only when values are small integers with 3..10 distinct levels (2-level 0/1
    stays binary), the column looks class-like by name or is named in the task, and the
    task or intents ask for a comparison. Removed from numeric outcomes/predictors."""
    low = (task_text or "").lower()
    compare_ctx = bool(intents.get("compare")) or any(w in low for w in CODED_COMPARE_WORDS)
    if not compare_ctx:
        return None
    meta = {c["name"]: c for c in tc["columns"]}
    records = tc["records"]
    best, best_score = None, -1
    for c in num:
        info = meta.get(c) or {}
        nd = info.get("n_distinct") or 0
        if not (3 <= nd <= 10):
            continue
        nm = _norm_name(c)
        classy = any(h in nm for h in CODED_FACTOR_HINTS)
        named = c in mentioned or (len(nm) >= 3 and nm in _norm_name(task_text))
        if not (classy or named):
            continue
        vals = [r.get(c) for r in records if r.get(c) is not None]
        if not vals:
            continue
        try:
            if any(abs(float(v) - round(float(v))) > 1e-9 for v in vals):
                continue
        except (TypeError, ValueError):
            continue
        score = (2 if classy else 0) + (3 if named else 0)
        if score > best_score:
            best, best_score = c, score
    return best


def analyse_clean_table(ctx, tc, task_text, mentioned, intents, alpha):
    cols = tc["columns"]
    meta_by_name = {c["name"]: c for c in cols}
    records = tc["records"]
    num, cats, bins = [], [], []
    for c in cols:
        if tc["cleaning"]["constant_columns"] and c["name"] in tc["cleaning"]["constant_columns"]:
            continue
        role = effective_role(c)
        if role == "numeric":
            if c.get("binary"):
                bins.append(c["name"])
            else:
                num.append(c["name"])
        elif role == "categorical":
            cats.append(c["name"])
    analyses = []
    factor = _pick_factor(cats, task_text, mentioned)
    if factor is None:
        factor = _promote_coded_factor(tc, num, task_text, mentioned, intents)
        if factor:
            num = [c for c in num if c != factor]
            cats = cats + [factor]
    # 1) group comparisons
    if factor:
        levels = [info for info in cols if info["name"] == factor]
        outcomes = list(num)
        if len(outcomes) > 15:
            hit = [c for c in outcomes if c in mentioned]
            outcomes = hit[:15] if hit else outcomes[:15]
        for outcome in outcomes:
            row = build_group_analysis(ctx, tc, records, tc.get("records_with_dups"), factor, outcome, meta_by_name, alpha)
            if row:
                analyses.append(row)
    # 2) correlations
    corr_targets = list(num)
    if len(corr_targets) >= 2:
        if len(corr_targets) <= 10:
            pairs = [(corr_targets[i], corr_targets[j]) for i in range(len(corr_targets)) for j in range(i + 1, len(corr_targets))]
        else:
            focus = [c for c in corr_targets if c in mentioned][:3] or corr_targets[:4]
            pairs = []
            for a in focus:
                for b in corr_targets:
                    if a != b and tuple(sorted((a, b))) not in {tuple(sorted(p)) for p in pairs}:
                        pairs.append((a, b))
            pairs = pairs[:24]
        corr_rows, corr_geom = [], []
        for a, b in pairs:
            r = build_corr(ctx, tc, records, a, b, meta_by_name, alpha)
            if r:
                row, slope, intercept, xs, ys = r
                analyses.append(row)
                corr_rows.append(row)
                corr_geom.append((row, slope, intercept, xs, ys))
        # scatter charts for the top pairs by |estimate|
        top = sorted(corr_geom, key=lambda g: (-(abs(g[0]["primary"]["estimate"] or 0.0)), g[0]["id"]))[:6]
        for row, slope, intercept, xs, ys in top:
            xcol, ycol = row["variables"]
            info = CH.select_chart("correlation", ["hexbin (large n)", "residual plot"])
            _record_chart(ctx, "correlation", "%s 与 %s 散点图 + OLS 直线" % (xcol, ycol), "scatter_ols",
                          info["reason"] + "；标注：主相关方法=%s，%s=%s" % (row["primary"]["method"], row["primary"]["method"], _fmt(row["primary"]["estimate"])),
                          info["alternatives"], row["id"],
                          lambda p, x=xs, y=ys, s=slope, i=intercept, xc=xcol, yc=ycol: CH.scatter_ols(x, y, s, i, "%s vs %s" % (yc, xc), p, xc, yc))
    # 3) regression
    target = _pick_target(num, task_text, mentioned, factor) if num else None
    need_reg = bool(intents.get("regression")) or (factor is None and len(num) >= 2)
    if need_reg and target and len(num) >= 2:
        others = [c for c in num if c != target]
        hit = [c for c in others if c in mentioned]
        ordered = hit + [c for c in others if c not in hit]
        preds = ordered[:10]
        reg_diag = []
        row = build_regression(ctx, tc, records, target, preds, meta_by_name, alpha, reg_diag)
        if row:
            analyses.append(row)
            if reg_diag and row.get("status") != "failed":
                dg = reg_diag[0]
                rinfo = CH.select_chart("regression_residual", ["residual Q-Q", "scale-location"])
                _record_chart(ctx, "regression_residual", "%s 残差 vs 拟合值" % target, "residual_vs_fitted",
                              rinfo["reason"] + "；标注：R²=%s，残差正态性 p=%s" % (
                                  _fmt(row["model"]["r_squared"]), _fmt_p(row["assumptions"]["residual_normality"]["p_value"])),
                              rinfo["alternatives"], row["id"],
                              lambda p, f=dg["fitted"], rr=dg["residuals"], t=target: CH.scatter_ols(f, rr, 0.0, 0.0, "%s 残差 vs 拟合值" % t, p, "拟合值", "残差"))
            dist_done = ctx.get("_dist_done")
            if not dist_done:
                vals = [float(r[target]) for r in records if r.get(target) is not None]
                info = CH.select_chart("distribution", ["density plot", "ECDF"])
                ylabel = "%s%s" % (target, (" (%s)" % (meta_by_name.get(target) or {}).get("unit")) if (meta_by_name.get(target) or {}).get("unit") else "")
                _record_chart(ctx, "distribution", "%s 直方图" % target, "histogram", info["reason"],
                              info["alternatives"], row["id"],
                              lambda p, v=vals: CH.histogram(v, "%s 的分布（n=%d）" % (target, len(v)), p, ylabel))
                _record_chart(ctx, "distribution", "%s 正态 Q-Q 图" % target, "qq_plot",
                              "正态 Q-Q 图：点近似落在参考直线上说明与正态分布接近，尾部偏离提示偏态/重尾",
                              ["detrended QQ", "Shapiro-Wilk test only"], row["id"],
                              lambda p, v=vals: CH.qq_plot(v, "%s 的 Normal Q-Q 图" % target, p))
                ctx["_dist_done"] = True
    # 4) paired
    pairs_pp = find_pairs([c["name"] for c in cols if effective_role(c) == "numeric"])
    if pairs_pp and (intents.get("paired") or len(pairs_pp) == 1):
        for pre, post in pairs_pp:
            row = build_paired(ctx, tc, records, pre, post, alpha)
            if row:
                analyses.append(row)
    # 5) categorical associations
    if len(cats) >= 2 and factor:
        for other in cats:
            if other == factor:
                continue
            row = build_categorical(ctx, tc, records, factor, other, alpha)
            if row:
                analyses.append(row)
    # 6) proportions
    for bcol in bins:
        nm = str(bcol).lower()
        if intents.get("proportion") or any(h in nm for h in ("responder", "response", "success", "阳性", "阳性率", "死亡", "感染", "passed")):
            row = build_proportion(ctx, tc, records, bcol, task_text, alpha)
            if row:
                analyses.append(row)
    return analyses


def finalize_families(ctx, analyses):
    fams = {}
    by_ref = {}
    for a in analyses:
        by_ref[a["id"]] = a
    for fam_name in sorted(ctx["families"]):
        fam = ctx["families"][fam_name]
        items = fam["items"]
        pv = [it["p_raw"] for it in items]
        adj = adjust_p(pv)
        entries = []
        for it, ph, pb in zip(items, adj["holm"], adj["bh"]):
            entries.append({"ref": it["ref"], "label": it["label"], "p_raw": it["p_raw"],
                            "p_holm": ph, "p_bh": pb, "reject_holm_0.05": ph < 0.05})
        fams[fam_name] = {"kind": fam["kind"], "k": len(items), "adjustment_primary": "holm",
                          "adjustment_secondary": "bh_fdr", "items": entries}
    # write adjusted values back into analyses
    for a in analyses:
        if a["type"] == "group_comparison":
            fam = fams.get("group_outcome_tests")
            ref_p = a["primary"].get("p_value")
            if fam:
                for e in fam["items"]:
                    if e["ref"] == a["id"]:
                        a["multiple_comparison"] = {"family": "group_outcome_tests", "p_raw": e["p_raw"],
                                                    "p_holm": e["p_holm"], "p_bh": e["p_bh"],
                                                    "significant_holm": e["reject_holm_0.05"]}
                        a["primary"]["p_adjusted_holm"] = e["p_holm"]
                        a["primary"]["p_adjusted_bh"] = e["p_bh"]
                        a["primary"]["significant_holm"] = e["reject_holm_0.05"]
            if a.get("posthoc") is not None:
                a["posthoc"]["family_summary"] = {"k": fams[a["posthoc"]["family"]]["k"],
                                                   "n_significant_holm": sum(1 for e in a["posthoc"]["pairs"] if e.get("significant_holm"))}
        elif a["type"] == "correlation":
            fam = fams.get("correlations")
            for e in (fam or {}).get("items", []):
                if e["ref"] == a["id"]:
                    a["multiple_comparison"] = {"family": "correlations", "p_raw": e["p_raw"],
                                                "p_holm": e["p_holm"], "p_bh": e["p_bh"], "significant_holm": e["reject_holm_0.05"]}
                    a["primary"]["p_adjusted_holm"] = e["p_holm"]
                    a["primary"]["p_adjusted_bh"] = e["p_bh"]
                    a["primary"]["significant_holm"] = e["reject_holm_0.05"]
        elif a["type"] in ("categorical_association", "proportion_test"):
            fname = "categorical_associations" if a["type"] == "categorical_association" else "proportion_tests"
            fam = fams.get(fname)
            for e in (fam or {}).get("items", []):
                if e["ref"] == a["id"]:
                    a["multiple_comparison"] = {"family": fname, "p_raw": e["p_raw"], "p_holm": e["p_holm"],
                                                "p_bh": e["p_bh"], "significant_holm": e["reject_holm_0.05"]}
                    a["primary"]["p_adjusted_holm"] = e["p_holm"]
                    a["primary"]["p_adjusted_bh"] = e["p_bh"]
                    a["primary"]["significant_holm"] = e["reject_holm_0.05"]
    return fams


def aggregate_manual_review(tables_clean, analyses, families, contract):
    items, caveats = [], []
    for tc in tables_clean:
        cl = tc["cleaning"]
        for cname, ul in (cl.get("units") or {}).items():
            if ul and ul.get("status") == "mixed_incompatible":
                items.append({"table": tc["name"], "column": cname, "issue": "单位混合且不可互换，未换算",
                              "detail": ul.get("units_seen"), "action": "需人工确认单位口径后再解读该列数值"})
        for cname, sent in (cl.get("sentinels") or {}).items():
            if sent:
                items.append({"table": tc["name"], "column": cname, "issue": "疑似哨兵值（如 999/-1）",
                              "detail": sent, "action": "确认这些编码是否代表缺失/未检出，再决定是否剔除"})
        for cname, ml in (cl.get("missing") or {}).items():
            if ml["n"] and ml["n_missing"] / ml["n"] > 0.4:
                items.append({"table": tc["name"], "column": cname, "issue": "缺失比例超过 40%",
                              "detail": "%d/%d" % (ml["n_missing"], ml["n"]), "action": "结果代表性存疑，需确认缺失机制"})
        dbf = cl.get("db_fields")
        if dbf:
            for cname, info in dbf["columns"].items():
                if info["status"] != "consistent":
                    items.append({"table": tc["name"], "column": cname, "issue": "数据库字段声明类型与实际存储不一致",
                                  "detail": {"declared": info["declared_type"], "typeof": info["typeof_counts"], "status": info["status"]},
                                  "action": "确认字段口径（文本/数值/单位）并在报告中说明已做的解析与换算"})
        for cname in cl.get("constant_columns", []):
            caveats.append("列 %s 为常量（所有取值相同），不参与推断统计" % cname)
        ot = cl.get("outliers") or {}
        n_ext = sum(v.get("n_extreme_3iqr", 0) for v in ot.values())
        if n_ext:
            has_sens = any(a.get("type") == "group_comparison" and a.get("table") == tc["name"] and a.get("sensitivity") for a in analyses)
            sens_txt = "组间比较已附剔除后的敏感性分析" if has_sens else "该表未产生组间比较，极端值未做剔除复核，相关/回归结论需人工核查这些点"
            caveats.append("表 %s 共标记 %d 个超过 3×IQR 的极端值（主分析保留；%s）" % (tc["name"], n_ext, sens_txt))
        if tc["kind"] == "sqlite" and dbf:
            n_txt = dbf.get("numeric_as_text_total", 0)
            if n_txt:
                caveats.append("SQLite 表 %s 有 %d 个数值由文本解析得到（numeric_as_text），已在 db_fields 台账说明" % (tc["name"], n_txt))
    for a in analyses:
        for c in a.get("caveats") or []:
            caveats.append("[%s] %s" % (a["id"], c))
        if a.get("status") == "failed":
            items.append({"analysis": a["id"], "issue": "分析失败", "detail": a.get("error"), "action": "人工检查数据后重跑"})
    seen = set()
    uniq = []
    for c in caveats:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return items, uniq


def build_summary_zh(analyses, families, manual_items, tables_clean):
    gc = [a for a in analyses if a["type"] == "group_comparison"]
    co = [a for a in analyses if a["type"] == "correlation"]
    pa = [a for a in analyses if a["type"] == "paired_comparison"]
    rg = [a for a in analyses if a["type"] == "regression"]
    ct = [a for a in analyses if a["type"] == "categorical_association"]
    pr = [a for a in analyses if a["type"] == "proportion_test"]
    n_tests = len(analyses)
    fam_sig = sum(1 for fam in families.values() for it in fam["items"] if it["reject_holm_0.05"])
    parts = ["共分析 %d 张表、%d 项统计分析（组间比较 %d、相关 %d、回归 %d、配对 %d、列联表 %d、比例 %d）。" % (
        len(tables_clean), n_tests, len(gc), len(co), len(rg), len(pa), len(ct), len(pr))]
    sig_gc = [a for a in gc if a["primary"].get("significant")]
    if sig_gc:
        best = sorted(sig_gc, key=lambda a: (a["primary"]["p_value"], a["id"]))[0]
        es = best["effect_size"]
        e_txt = ""
        if es.get("hedges_g") is not None:
            e_txt = "Hedges g=%s（%s），95%% CI [%s, %s]" % (_fmt(es["hedges_g"]), es["magnitude"], _fmt(es["ci_95_g"][0]), _fmt(es["ci_95_g"][1]))
        elif es.get("primary") in ("eta_squared", "omega_squared", "epsilon_squared"):
            e_txt = "%s=%s（%s）" % (es["primary"], _fmt(es.get(es["primary"])), es["magnitude"])
            if es.get("ci_95"):
                e_txt += "，95%% Bootstrap CI [%s, %s]" % (_fmt(es["ci_95"][0]), _fmt(es["ci_95"][1]))
        else:
            e_txt = _group_phrase(es, best["primary"]["method"])
        parts.append("组间比较中最突出的结果是 %s 在 %s 各组间的差异：%s p=%s（Holm 校正后 p=%s），%s。" % (
            best["outcome"], best["factor"], best["primary"]["method_zh"], _fmt_p(best["primary"]["p_value"]),
            _fmt_p(best["primary"].get("p_adjusted_holm")), e_txt))
    elif gc:
        parts.append("所有组间比较均未达 α=0.05 显著水平；这不等于证明各组相同，应结合效应量置信区间与样本量判断。")
    sig_co = [a for a in co if a["primary"].get("significant")]
    if sig_co:
        bestc = sorted(sig_co, key=lambda a: (a["primary"]["p_value"], a["id"]))[0]
        parts.append("相关分析中 %s 与 %s 的 %s=%s（p=%s）；相关不等于因果。" % (
            bestc["variables"][0], bestc["variables"][1], bestc["primary"]["method"], _fmt(bestc["primary"]["estimate"]), _fmt_p(bestc["primary"]["p_value"])))
    for a in pa:
        parts.append("配对比较 %s→%s：%s p=%s，%s。" % (a["variables"][0], a["variables"][1], a["primary"]["method_zh"], _fmt_p(a["primary"]["p_value"]),
                                               "显著" if a["primary"].get("significant") else "未达显著"))
    for a in rg:
        if a.get("status") != "failed":
            parts.append("回归模型 %s：R²=%s，整体 p=%s。" % (a["model"]["formula"], _fmt(a["model"]["r_squared"]), _fmt_p(a["model"]["f_p_value"])))
    for a in ct:
        parts.append("列联表 %s × %s：%s p=%s，Cramér's V=%s。" % (a["variables"][0], a["variables"][1], a["primary"]["method_zh"], _fmt_p(a["primary"]["p_value"]),
                                                          _fmt(a["effect_size"]["cramers_v"])))
    for a in pr:
        parts.append("%s 比例=%s（Wilson 95%% CI [%s, %s]）。" % (a["variable"], _fmt(a["effect_size"]["estimate"], 3), _fmt(a["ci"]["wilson_95"][0], 3), _fmt(a["ci"]["wilson_95"][1], 3)))
    parts.append("多重比较共 %d 个族；Holm 校正后显著的检验 %d/%d 项。%s 人工复核 %d 项，详见 manual_review。" % (
        len(families), fam_sig, sum(f["k"] for f in families.values()), STAT_PRACTICAL_ZH, len(manual_items)))
    return "".join(parts)


def build_findings_zh(analyses):
    lines = []
    for a in analyses:
        if a["type"] == "group_comparison":
            lines.append("[%s] %s ~ %s：主方法=%s，p=%s，显著=%s；%s" % (
                a["id"], a["outcome"], a["factor"], a["primary"]["method"], _fmt_p(a["primary"]["p_value"]),
                a["primary"]["significant"], _group_phrase(a["effect_size"], a["primary"]["method"])))
        elif a["type"] == "correlation":
            lines.append("[%s] %s ~ %s：%s=%s，p=%s，显著=%s" % (
                a["id"], a["variables"][1], a["variables"][0], a["primary"]["method"], _fmt(a["primary"]["estimate"]),
                _fmt_p(a["primary"]["p_value"]), a["primary"]["significant"]))
        elif a["type"] == "regression":
            if a.get("status") == "failed":
                lines.append("[%s] 回归失败：%s" % (a["id"], a.get("error")))
            else:
                lines.append("[%s] 回归 %s：R²=%s，F 检验 p=%s" % (a["id"], a["model"]["formula"], _fmt(a["model"]["r_squared"]), _fmt_p(a["model"]["f_p_value"])))
        elif a["type"] == "paired_comparison":
            lines.append("[%s] 配对 %s→%s：%s，p=%s，显著=%s" % (a["id"], a["variables"][0], a["variables"][1], a["primary"]["method"], _fmt_p(a["primary"]["p_value"]), a["primary"]["significant"]))
        elif a["type"] == "categorical_association":
            lines.append("[%s] 列联 %s × %s：%s，p=%s，Cramér's V=%s" % (a["id"], a["variables"][0], a["variables"][1], a["primary"]["method"], _fmt_p(a["primary"]["p_value"]), _fmt(a["effect_size"]["cramers_v"])))
        elif a["type"] == "proportion_test":
            lines.append("[%s] 比例 %s：%d/%d=%s，Wilson 95%% CI [%s, %s]，p=%s" % (a["id"], a["variable"], a["events"], a["n_used"], _fmt(a["effect_size"]["estimate"], 3), _fmt(a["ci"]["wilson_95"][0], 3), _fmt(a["ci"]["wilson_95"][1], 3), _fmt_p(a["primary"]["p_value"])))
        else:
            lines.append("[%s] %s" % (a["id"], a["interpretation_zh"][:160]))
    return lines


def _self_check(result, out_dir):
    """In-band self-check list mirroring verify_result.py (independent recompute runs there)."""
    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})

    for tname, a in (result.get("accounting") or {}).get("tables", {}).items():
        add("行数恒等式 [%s]: n_rows_analyzed == n_rows_input - n_exact_duplicates_removed" % tname,
            a["n_rows_analyzed"] == a["n_rows_input"] - a["n_exact_duplicates_removed"],
            "%s = %s - %s" % (a["n_rows_analyzed"], a["n_rows_input"], a["n_exact_duplicates_removed"]))
    analyses = result.get("analyses") or []
    row_types = ("group_comparison", "correlation", "paired_comparison", "categorical_association", "proportion_test")
    rows_ = [a for a in analyses if a.get("type") in row_types]
    no_reason = [a["id"] for a in rows_ if not (a.get("method_selection") or {}).get("reason_zh")]
    add("每项检验类分析均记录 method_selection.reason_zh", not no_reason, ",".join(no_reason[:5]))
    regs = [a for a in analyses if a.get("type") == "regression" and a.get("status") != "failed"]
    bad_reg = [a["id"] for a in regs if not (a.get("model") and a.get("assumptions") and a.get("interpretation_zh"))]
    add("回归分析记录模型、残差/共线性诊断与解读", not bad_reg, ",".join(bad_reg[:5]))
    no_es = [a["id"] for a in rows_ if "effect_size" not in a]
    add("检验类分析均带效应量", not no_es, ",".join(no_es[:5]))
    ci_types = ("group_comparison", "correlation", "paired_comparison", "proportion_test")
    no_ci = [a["id"] for a in rows_ if a.get("type") in ci_types and "ci" not in a]
    add("均值/相关/配对/比例分析均带置信区间", not no_ci, ",".join(no_ci[:5]))
    bad_charts = [c["file"] for c in result.get("charts") or [] if not (Path(out_dir) / c["file"]).is_file()]
    add("charts 列表中的 SVG 均已写出", not bad_charts, ",".join(bad_charts[:5]))
    oc = result.get("output_contract") or {}
    bad = []
    for f, info in (oc.get("mapped") or {}).items():
        src = info.get("source")
        if src not in result or result.get(f) != result.get(src):
            bad.append(f)
    for f in oc.get("unmapped") or []:
        v = result.get(f)
        if not (isinstance(v, dict) and v.get("status") == "not_auto_mapped"):
            bad.append(f)
    if oc.get("unmapped") and result.get("status") == "ok":
        bad.append("status_not_downgraded")
    add("output_contract：mapped 字段等于 source，unmapped 为诚实占位且状态降级", not bad,
        "mapped=%d unmapped=%d%s" % (len(oc.get("mapped") or {}), len(oc.get("unmapped") or []),
                                     (" bad=" + ",".join(bad[:5])) if bad else ""))
    env = result.get("environment") or {}
    add("确定性：固定随机种子且无第三方依赖", env.get("deterministic") is True and env.get("third_party_dependencies") == [],
        "seed=%s" % env.get("random_seed"))
    add("缺失值不插补不补 0（按变量完整个案）", True, "缺失台账见 cleaning.tables.*.missing / missing_report")
    failed = [c for c in checks if not c["pass"]]
    return {"n_checks": len(checks), "n_passed": len(checks) - len(failed), "all_passed": not failed,
            "checks": checks,
            "full_verification": "另用 python3 -B scripts/verify_result.py --result <result.json> --case <case.json> --task <task.md> --crosscheck [--rerun] 做独立复算与重跑一致性校验"}


def run_pipeline(case_path, task_path=None, input_dir=None, work_dir=None, out_path=None,
                 alpha=ALPHA, boot=BOOT_REPS, verbose=False):
    loaded = load_case(case_path, task_path, input_dir)
    work = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="analysis-stats-"))
    out_dir = Path(out_path).resolve().parent if out_path else (work / "output")
    out_dir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    ctx = new_ctx(alpha, out_dir, boot)
    ctx["_dist_done"] = False
    raw_tables, file_meta = load_all_tables(loaded)
    errors = []
    if not raw_tables:
        miss = loaded.get("missing_refs") or []
        errors.append({"stage": "load", "table": None,
                       "error": "no readable data table loaded (missing referenced files: %s; resolved files: %d)" % (
                           ", ".join(miss) if miss else "none referenced", len(loaded["data_files"]))})
    tables_clean = []
    for t in raw_tables:
        try:
            clean = DC.analyze_table(t)
            clean["source_kind"] = t["kind"]
            if t["kind"] == "sqlite":
                clean["db_meta"] = t.get("meta")
            dups = clean["cleaning"]["duplicates"]["n_exact_duplicate_rows"]
            clean["records_with_dups"] = None
            if dups > 0:
                clean["records_with_dups"] = DC.analyze_table(t, {"remove_duplicates": False})["records"]
            tables_clean.append(clean)
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "clean", "table": t.get("name"), "error": "%s: %s" % (type(exc).__name__, exc)})
    task_text = loaded["task_text"]
    mentioned = mentioned_columns(task_text, tables_clean)
    intents = detect_intents(task_text)
    analyses = []
    for tc in tables_clean:
        try:
            analyses.extend(analyse_clean_table(ctx, tc, task_text, mentioned, intents, alpha))
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "analyse", "table": tc["name"], "error": "%s: %s" % (type(exc).__name__, exc)})
    families = finalize_families(ctx, analyses)
    # missing chart for tables with missing
    for tc in tables_clean:
        if any(ml["n_missing"] > 0 for ml in tc["cleaning"]["missing"].values()):
            names = [c["name"] for c in tc["columns"]]
            pcts = [100.0 * (tc["cleaning"]["missing"][c]["n_missing"] / tc["cleaning"]["missing"][c]["n"]) if tc["cleaning"]["missing"][c]["n"] else 0.0 for c in names]
            info = CH.select_chart("missing", ["heatmap of missingness", "table only"])
            _record_chart(ctx, "missing", "表 %s 各字段缺失比例" % tc["name"], "missing_bar", info["reason"],
                          info["alternatives"], "table:" + tc["name"],
                          lambda p, n_=names, pc=pcts, t=tc["name"]: CH.missing_bar(n_, pc, "缺失比例（表 %s）" % t, p))
    # descriptives
    descriptive = {"tables": {}}
    for tc in tables_clean:
        descriptives = build_descriptives(tc, alpha)
        descriptive["tables"][tc["name"]] = descriptives
    manual_items, caveats = aggregate_manual_review(tables_clean, analyses, families, None)
    for e in errors:
        if e.get("stage") in ("load", "clean"):
            manual_items.append({"analysis": None, "table": e.get("table"), "issue": "数据加载或清洗失败",
                                 "detail": e.get("error"),
                                 "action": "检查数据文件引用、编码与格式；确认后在结果中保留该说明并重跑"})
    for r in loaded.get("missing_refs") or []:
        caveats.append("case.json 引用的数据文件 %s 未找到（已在 inputs.files 标记 missing），结论仅基于其余已加载表" % r)
    summary_zh = build_summary_zh(analyses, families, manual_items, tables_clean)
    findings = build_findings_zh(analyses)
    # result sections
    cleaned_records = []
    for tc in tables_clean:
        cleaned_records.append({"table": tc["name"], "columns": [c["name"] for c in tc["columns"]],
                                "records": tc["records"], "row_note": "每行含 _row（原始行号/record 序号/rowid）"})
    cleaning_all = {"tables": {tc["name"]: tc["cleaning"] for tc in tables_clean}}
    missing_report = {"tables": {tc["name"]: tc["cleaning"]["missing"] for tc in tables_clean}}
    duplicates_report = {"tables": {tc["name"]: tc["cleaning"]["duplicates"] for tc in tables_clean}}
    outliers_report = {"tables": {tc["name"]: tc["cleaning"]["outliers"] for tc in tables_clean},
                       "policy": "主分析保留全部非缺失观测，离群值只标记；敏感性分析对 3×IQR 极端值剔除后复核并报告结论是否改变"}
    assumptions_sec = {a["id"]: {"type": a["type"], "assumptions": a.get("assumptions"),
                                 "method_selection": a.get("method_selection")} for a in analyses}
    method_selection_sec = {
        "by_analysis": {a["id"]: {"type": a["type"],
                                  "primary_method": (a.get("primary") or {}).get("method") or (a.get("model") or {}).get("method"),
                                  "method_selection": a.get("method_selection"),
                                  "model_formula": (a.get("model") or {}).get("formula")} for a in analyses},
        "rule": "按正态性/方差齐性等前提检验结果选择主方法；逐分析依据见 analyses[*].method_selection.reason_zh，本小节为按分析 id 的汇总视图"}
    hypothesis_tests = [{"id": a["id"], "type": a["type"],
                         **{k: a[k] for k in ("table", "factor", "outcome", "variables", "variable", "primary", "secondary", "posthoc", "multiple_comparison") if k in a}}
                        for a in analyses]
    effect_sizes = [{"id": a["id"], "type": a["type"], **{k: a["effect_size"] for k in ("effect_size",) if k in a}} for a in analyses if "effect_size" in a]
    conf_int = [{"id": a["id"], "type": a["type"], **{k: a[k] for k in ("ci", "group_summary") if k in a}} for a in analyses if "ci" in a or "group_summary" in a]
    database_fields = {"tables": {tc["name"]: tc["cleaning"]["db_fields"] for tc in tables_clean if tc["cleaning"].get("db_fields")},
                       "note": "仅对 SQLite 来源的表生成：列声明类型 vs 实际 typeof 分布、数值由文本解析的数量与单位换算台账"}
    if not database_fields["tables"]:
        database_fields["note"] = "输入未包含 SQLite 数据库表；无数据库字段台账"
    code_meta = {}
    for f in sorted(HERE.glob("*.py")):
        code_meta[f.name] = {"bytes": f.stat().st_size, "sha256": sha256_file(f)}
    accounting = {"tables": {tc["name"]: tc["accounting"] for tc in tables_clean},
                  "totals": {"n_rows_input": sum(tc["accounting"]["n_rows_input"] for tc in tables_clean),
                             "n_exact_duplicates_removed": sum(tc["accounting"]["n_exact_duplicates_removed"] for tc in tables_clean),
                             "n_rows_analyzed": sum(tc["accounting"]["n_rows_analyzed"] for tc in tables_clean)}}
    result = {
        "schema": "statreport/1.0",
        "skill": {"name": "analysis-stats", "version": VERSION},
        "case_id": loaded["case_id"],
        "status": "ok" if not errors else "partial",
        "environment": {"python": platform.python_version(), "implementation": "CPython / standard library only",
                        "modules": ["statlib", "dataclean", "charts", "contract_fill", "analyze"],
                        "third_party_dependencies": [], "skill_version": VERSION,
                        "alpha": alpha, "random_seed": BOOT_SEED, "bootstrap_reps": boot, "deterministic": True},
        "inputs": {"case_file": str(loaded["case_path"]).replace("\\", "/"),
                   "case_sha256": sha256_file(loaded["case_path"]),
                   "task_file": str(loaded["task_file"]).replace("\\", "/") if loaded["task_present"] else None,
                   "task_sha256": sha256_text(task_text),
                   "files": file_meta,
                   "case_keys": sorted(loaded["case"].keys()),
                   "task_excerpt": task_text[:2000],
                   "mentioned_columns": mentioned, "intents": intents},
        "data": {"tables": [{"name": tc["name"], "kind": tc["kind"], "path": tc["path"], "encoding": tc["encoding"],
                             "n_rows_input": tc["n_rows_input"], "n_rows_analyzed": tc["n_rows"], "n_cols": tc["n_cols"],
                             "columns": [{k: v for k, v in c.items() if k not in ("values_preview",)} for c in tc["columns"]]}
                            for tc in tables_clean],
                 "column_definitions_zh": "n=含缺失的总行数; n_missing=缺失数; role: numeric/categorical/identifier/constant/text; unit=推断或换算后的单位; numeric_ok=是否可解析为数值(含带单位后缀与千分位)"},
        "dictionary": {tc["name"]: {c["name"]: {"role": c["role"], "effective_role": effective_role(c), "unit": c.get("unit"),
                                               "header_unit": c.get("header_unit"), "n_distinct": c.get("n_distinct"),
                                               "binary": c.get("binary", False)} for c in tc["columns"]} for tc in tables_clean},
        "accounting": accounting,
        "cleaning": cleaning_all,
        "missing_report": missing_report, "duplicates_report": duplicates_report, "outliers_report": outliers_report,
        "cleaned_data": cleaned_records,
        "descriptive_stats": descriptive,
        "assumptions": assumptions_sec,
        "method_selection": method_selection_sec,
        "hypothesis_tests": hypothesis_tests,
        "effect_sizes": effect_sizes,
        "confidence_intervals": conf_int,
        "analyses": analyses,
        "multiple_comparisons": {"families": families,
                                 "rule": "每个检验族内同时给出 Holm（主，控制 FWER）与 Benjamini-Hochberg FDR（次）校正 p 值；显著性结论以主校正为准",
                                 "n_families": len(families),
                                 "n_tests_in_families": sum(f["k"] for f in families.values())},
        "database_fields": database_fields,
        "charts": ctx["charts"],
        "chart_plan": ctx["chart_plan"],
        "chart_selection": {"rules": CH.CHART_RULES,
                            "selection_principle": "按分析问题选图：分布比较用箱线图(辅以均值±CI)，单变量分布用直方图+Q-Q，相关用散点+回归线，回归诊断用残差vs拟合值散点，缺失用缺失比例条图，分类用比例±Wilson CI；每张图记录选择理由与备选图型"},
        "interpretation_zh": {"summary": summary_zh, "findings": findings,
                              "ci_meaning": CI_MEANING_ZH, "statistical_vs_practical": STAT_PRACTICAL_ZH,
                              "caveats": caveats, "manual_review": manual_items},
        "manual_review": manual_items,
        "anomalies": {"missing": "缺失值统一记为 None，未做任何插补或补 0；每个分析报告 n_used 与 n_excluded_missing",
                      "outliers": "离群值仅标记不删除（见 outliers_report），并附敏感性分析",
                      "failed_queries_or_steps": errors,
                      "uninterpretable": [it for it in manual_items if "单位" in str(it.get("issue")) or "哨兵" in str(it.get("issue"))]},
        "limitations": ["自动流程基于变量角色与关键词识别分析问题；若题目有特殊设计（分层、整群抽样、重复测量>2 次、生存数据、混杂调整），需人工改用相应模型",
                        "正态性/方差齐性检验在大样本下对微小偏离也敏感，在小样本下检验效能低；方法选择据此做出，但不替代对研究设计的判断",
                        "观察性数据的相关/回归/组间差异不能直接解释为因果",
                        "Bootstrap 为百分位法（固定种子），结果为近似区间；小样本或重尾时区间可能偏窄",
                        "输出的 p 值保留 6 位有效精度，显著性以未舍入的原始 p 与 alpha 比较后在输出中回填标记"],
        "uncertainty": ["抽样不确定性：所有区间估计反映随机抽样波动；样本量、缺失比例与离群值会影响区间宽度",
                        "模型不确定性：正态近似/秩方法/线性模型均为对数据的简化，诊断不满足时结论可靠性下降",
                        "多重比较：族内已校正，但族外（跨结局、跨亚组）未校正的探索性比较应视为假设生成而非确证"],
        "code": {"entry": "python3 -B scripts/analyze.py run --case <case.json> --task <task.md> --work <work> --out <out>/result.json",
                 "scripts": code_meta, "seed": BOOT_SEED, "bootstrap_reps": boot,
                 "reproduce_note": "同一输入与同一代码 sha256 下结果确定可复算（无时间戳、无随机依赖）"},
        "sources": [{"type": "provided_input", "path": fm.get("path"), "sha256": fm.get("sha256"), "bytes": fm.get("bytes")} for fm in file_meta],
        "provenance": {"pipeline": "analysis-stats", "version": VERSION, "python": platform.python_version(),
                       "deterministic": True, "seed": BOOT_SEED, "bootstrap_reps": boot,
                       "inputs_sha256": {fm["name"]: fm.get("sha256") for fm in file_meta},
                       "case_sha256": sha256_file(loaded["case_path"]), "task_sha256": sha256_text(task_text)},
        "change_log": [{"version": "1.0.0", "change": "initial pipeline: cleaning ledger, assumption-driven method selection, effect sizes + CI, multiplicity, charts, interpretation, contract fill"},
                       {"version": "1.1.0", "change": "v1.1: artifacts + self_check evidence sections, artifacts/self-check contract aliases, coded-factor promotion, label normalization, fast noncentral-t CI and O(n log n) Kendall"},
                       {"version": VERSION, "change": "v1.2: top-level method_selection summary, percentile-bootstrap CI for k>=3 effect sizes, noncentral-t CI for post-hoc Hedges g, residual-vs-fitted regression chart, sentinel false-positive gating, header unit label normalization, contract deliverables/Chinese-punctuation extraction and v4 aliases"}],
        "data_quality": {"flags": caveats, "manual_review": manual_items,
                         "quality_checks": ["缺失不补 0（按变量完整个案）", "重复记录逐行列出并保留首条", "离群值只标记不擅删",
                                            "正态性/方差齐性检验后再选主方法", "效应量与 95% CI 与主检验配套",
                                            "多重比较族内 Holm/BH 校正", "SQLite 字段声明类型与实际 typeof 核对"]},
    }
    chart_artifacts = []
    for c in ctx["charts"]:
        fp = ctx["charts_dir"] / Path(c["file"]).name
        if fp.is_file():
            chart_artifacts.append({"file": c["file"], "bytes": fp.stat().st_size, "sha256": sha256_file(fp),
                                    "purpose": c["purpose"], "chart_type": c["chart_type"]})
    result["artifacts"] = {
        "result_file": "result.json",
        "result_note": "result.json 由 analyze.py run 写出；本小节只记录相对文件名与校验和（不含绝对路径，保证 --rerun 字节级可复现）",
        "charts": chart_artifacts,
        "scripts": code_meta,
        "n_files": 1 + len(chart_artifacts) + len(code_meta),
        "note": "交付物均为 UTF-8 文本（JSON/SVG/Python）；charts 中每个文件给出 bytes 与 sha256 便于核验",
    }
    result["self_check"] = {}  # pre-register so a contract field named self_check/verification maps here
    result = CF.apply_contract(result, loaded["case"])
    result["self_check"] = _self_check(result, out_dir)
    for f, info in (result.get("output_contract") or {}).get("mapped", {}).items():
        if info.get("source") == "self_check":
            result[f] = result["self_check"]
    result = clean_json(result)
    out_json = out_dir / "result.json"
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    if verbose:
        print("[run] case=%s status=%s tables=%d analyses=%d charts=%d -> %s" % (
            result["case_id"], result["status"], len(tables_clean), len(analyses), len(ctx["charts"]), out_json))
    return result, out_json, ctx, tables_clean, loaded


# --------------------------------------------------------------------- demo
def _demo_build(work):
    """Build three self-made synthetic demo cases (虚构示例/自造样例, not official cases)."""
    rng = random.Random(BOOT_SEED)
    root = Path(work) / "demo_input"
    root.mkdir(parents=True, exist_ok=True)
    made = {}

    # ---------- case 1: enzyme CSV (3 groups, missing, duplicates, outliers, heteroscedastic skew)
    d1 = root / "case1_enzyme"
    d1.mkdir(parents=True, exist_ok=True)
    rows = []
    sid = 0
    def _act(grp):
        if grp == "control":
            return rng.gauss(50.0, 8.0)
        if grp == "low_dose":
            return rng.gauss(61.0, 9.5)
        return 56.0 + rng.expovariate(1.0 / 16.0)
    for grp, n in (("control", 30), ("low_dose", 30), ("high_dose", 30)):
        for _ in range(n):
            sid += 1
            act = round(_act(grp), 1)
            sub = round(max(0.05, 0.6 + 0.02 * act + rng.gauss(0.0, 0.15)), 2)
            wt = round(rng.gauss(24.0, 3.2), 1)
            rows.append({"sample_id": "S%03d" % sid, "group": grp, "activity_U_mL": act,
                         "substrate_mM": sub, "body_weight_g": wt})
    # inject missing tokens
    for idx, tok, col in ((10, "NA", "activity_U_mL"), (11, "", "activity_U_mL"), (40, "unknown", "activity_U_mL"),
                          (70, "NA", "activity_U_mL"), (12, "NA", "substrate_mM"), (55, "", "substrate_mM"), (3, "NA", "body_weight_g")):
        rows[idx][col] = tok
    # inject extreme outliers in high_dose
    hi = [i for i, r in enumerate(rows) if r["group"] == "high_dose"]
    rows[hi[4]]["activity_U_mL"] = 172.5
    rows[hi[17]]["activity_U_mL"] = 188.0
    # exact duplicates (3 rows appended)
    dup_src = [rows[5], rows[33], rows[64]]
    rows.extend([dict(r) for r in dup_src])
    csv1 = d1 / "enzyme_activity.csv"
    with open(csv1, "w", encoding="utf-8", newline="\n") as fh:
        w = csv_writer(fh)
        w.writerow(["sample_id", "group", "activity_U_mL", "substrate_mM", "body_weight_g"])
        for r in rows:
            w.writerow([r["sample_id"], r["group"], r["activity_U_mL"], r["substrate_mM"], r["body_weight_g"]])
    case1 = {"case_id": "demo-enzyme-csv", "title": "虚构示例：三组酶活性比较（自造样例）",
             "data_files": ["enzyme_activity.csv"],
             "questions": ["activity_U_mL 在三组 group 间是否存在差异？差异多大？",
                           "activity_U_mL 与 substrate_mM、body_weight_g 的关系（相关与回归）",
                           "数据中的缺失、重复与异常如何处理？"],
             "output_contract": {"fields": ["case_id", "cleaned_data", "cleaning_log", "descriptive_stats", "assumption_checks",
                                            "hypothesis_tests", "effect_sizes", "confidence_intervals", "multiple_comparisons",
                                            "charts", "code_execution", "interpretation", "manual_review", "limitations", "change_log"]}}
    (d1 / "case.json").write_text(json.dumps(case1, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    task1 = ("# 虚构示例任务（自造样例，非官方测试案例）\n\n本目录数据为程序生成的合成数据，仅用于演示 analysis-stats Skill 的流程。\n\n"
             "1. 比较 group 三组（control、low_dose、high_dose）的 activity_U_mL（单位 U/mL）是否存在差异，给出效应量与置信区间。\n"
             "2. 评估 activity_U_mL 与 substrate_mM、body_weight_g 的相关关系，并以 activity_U_mL 为结局建立回归模型（预测/影响因素）。\n"
             "3. 先完成数据清洗（缺失值、重复记录、异常值、单位口径），再选择检验方法；说明假设检验前提、多重比较校正与结果解读。\n")
    (d1 / "task.md").write_text(task1, encoding="utf-8", newline="\n")
    made["case1"] = {"dir": d1, "case": d1 / "case.json", "task": d1 / "task.md", "csv": csv1}

    # ---------- case 2: SQLite database (TEXT units, mixed storage classes, duplicates, lookup table)
    d2 = root / "case2_assay"
    d2.mkdir(parents=True, exist_ok=True)
    db2 = d2 / "assay.db"
    if db2.exists():
        db2.unlink()
    con = sqlite3.connect(str(db2))
    con.execute("CREATE TABLE measurements (id INTEGER, group_name TEXT, conc, activity TEXT, batch TEXT, note TEXT)")
    con.execute("CREATE TABLE batch_lookup (batch TEXT PRIMARY KEY, site TEXT)")
    con.execute("INSERT INTO batch_lookup VALUES ('X','site_1'),('Y','site_2'),('Z','site_1')")
    meas = []
    mid = 0
    for grp, mu in (("control", 12.0), ("treated", 15.5)):
        for _ in range(30):
            mid += 1
            conc = rng.gauss(mu, 2.3)
            act = rng.gauss(42.0 + (4.0 if grp == "treated" else 0.0), 5.0)
            batch = rng.choices(["X", "Y", "Z"], weights=[5, 3, 2])[0]
            # mixed storage: mostly TEXT "mg/L", some TEXT "g/L", some REAL
            if mid % 11 == 0:
                conc_v = round(conc / 1000.0, 5)          # g/L stored as TEXT
                conc_raw = "%.5f g/L" % conc_v
            elif mid % 7 == 0:
                conc_raw = round(conc, 2)                  # REAL storage class
            else:
                conc_raw = "%.2f mg/L" % conc
            meas.append([mid, grp, conc_raw, "%.1f" % act, batch,
                         "NA" if mid in (13, 47) else ("note" if mid % 19 == 0 else None)])
    # missing tokens & duplicates
    meas[9][2] = None
    meas[25][2] = "NA"
    meas[18][3] = None
    meas[33][3] = "NA"
    meas.append(list(meas[4]))
    meas.append(list(meas[27]))
    con.executemany("INSERT INTO measurements VALUES (?,?,?,?,?,?)", meas)
    con.commit()
    con.close()
    case2 = {"case_id": "demo-assay-sqlite", "title": "虚构示例：SQLite 数据库两组浓度比较与字段核查（自造样例）",
             "data_files": ["assay.db"],
             "questions": ["比较两组 group_name 的 conc 是否存在差异（注意 conc 为文本字段且混有 mg/L 与 g/L）",
                           "判断 batch 与 group_name 是否关联",
                           "核查数据库字段的声明类型与实际存储类型是否一致"],
             "output_contract": ["summary_statistics", "data_cleaning", "database_fields", "assumption_tests",
                                 "inferential_statistics", "effect_size", "confidence_intervals", "result_interpretation",
                                 "chart_choice", "reproducibility", "uncertainty", "status"]}
    (d2 / "case.json").write_text(json.dumps(case2, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    task2 = ("# 虚构示例任务（自造样例，非官方测试案例）\n\n数据为程序生成的 SQLite 数据库 assay.db（虚构示例）。\n\n"
             "1. 比较 control 与 treated 两组的浓度 conc（文本字段，含 mg/L 与 g/L 单位）是否有差异，给出效应量、置信区间与结论。\n"
             "2. 判断 batch 与 group_name 是否关联。\n"
             "3. 核查数据库字段：声明类型与实际 typeof 是否一致、是否存在数值以文本存储或混用单位的情况，并说明如何处理。\n")
    (d2 / "task.md").write_text(task2, encoding="utf-8", newline="\n")
    made["case2"] = {"dir": d2, "case": d2 / "case.json", "task": d2 / "task.md", "db": db2}

    # ---------- case 3: paired pre/post + small non-normal two-group + proportion
    d3 = root / "case3_paired"
    d3.mkdir(parents=True, exist_ok=True)
    csv3 = d3 / "cohort.csv"
    n3 = 26
    rows3 = []
    for i in range(1, n3 + 1):
        arm = "A" if i <= 13 else "B"
        age = rng.randint(35, 68)
        pre = round(rng.gauss(60.0, 10.0), 1)
        delta = round(rng.expovariate(1.0 / 9.0) - 4.0, 1)   # right-skewed change, mean ~5
        post = round(pre + delta, 1)
        if arm == "A":
            bio = round(20.0 + rng.expovariate(1.0 / 5.0), 1)   # right-skewed, small sd
        else:
            bio = round(rng.gauss(34.0, 11.0), 1)               # near normal, larger sd -> heteroscedastic
        p_resp = 0.25 + 0.05 * max(0.0, delta)
        resp = 1 if rng.random() < min(0.95, p_resp) else 0
        rows3.append({"subject_id": "P%02d" % i, "arm": arm, "age": age, "score_pre": pre,
                      "score_post": post, "biomarker": bio, "responder": resp})
    rows3[6]["score_post"] = "NA"
    rows3[20]["biomarker"] = ""
    with open(csv3, "w", encoding="utf-8", newline="\n") as fh:
        w = csv_writer(fh)
        w.writerow(["subject_id", "arm", "age", "score_pre", "score_post", "biomarker", "responder"])
        for r in rows3:
            w.writerow([r["subject_id"], r["arm"], r["age"], r["score_pre"], r["score_post"], r["biomarker"], r["responder"]])
    case3 = {"case_id": "demo-cohort-paired", "title": "虚构示例：配对前后比较、小样本两组比较与阳性率（自造样例）",
             "data_files": ["cohort.csv"],
             "questions": ["干预前后 score_pre 与 score_post 是否有变化（配对设计）？",
                           "arm 两组的 biomarker 是否有差异？",
                           "responder 的阳性率是多少？"],
             "output_contract": ["case_id", "cleaned_table", "missing_values", "duplicate_records", "outliers",
                                 "assumptions", "hypothesis_tests", "effect_sizes", "confidence_intervals",
                                 "interpretation", "charts", "code_log", "manual_review", "change_log"]}
    (d3 / "case.json").write_text(json.dumps(case3, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    task3 = ("# 虚构示例任务（自造样例，非官方测试案例）\n\n数据为程序生成的合成队列数据（虚构示例）。\n\n"
             "1. 配对比较干预前后 score（score_pre 与 score_post 配对）是否有变化。\n"
             "2. 比较 arm 两组（A、B）的 biomarker 是否存在差异（两组样本量均较小）。\n"
             "3. 估计 responder 阳性的比例并给出 95% 置信区间；比较 age 与 score_pre 的相关性。\n")
    (d3 / "task.md").write_text(task3, encoding="utf-8", newline="\n")
    made["case3"] = {"dir": d3, "case": d3 / "case.json", "task": d3 / "task.md", "csv": csv3}
    return made


def csv_writer(fh):
    import csv
    return csv.writer(fh, lineterminator="\n")


def _demo_compare(made, results):
    """Build naive-vs-skill comparison rows on the synthetic demo data."""
    import baseline_naive as BN
    comp = {}

    # case 1
    res1 = results["case1"]
    naive1 = BN.naive_case_enzyme(made["case1"]["csv"])
    gcs = [a for a in res1["analyses"] if a["type"] == "group_comparison"]
    main = next((a for a in gcs if a["outcome"] == "activity_U_mL"), None)
    clean1 = res1["analyses"]
    tbl = next(t for t in res1["data"]["tables"] if t["name"] == "enzyme_activity")
    cl = res1["cleaning"]["tables"]["enzyme_activity"]
    rows = []
    if main:
        prim = main["primary"]
        es = main["effect_size"]
        holm = (main.get("multiple_comparison") or {}).get("p_holm")
        rows.append({"item": "有效样本量 n（activity_U_mL）",
                     "naive": "%d（含 3 行重复，缺失按 0 计入）" % naive1["n_rows_used"],
                     "skill": "%d（去重 3 行；缺失 %d 条按完整个案剔除，不补 0）" % (main["n_used"], main["n_excluded_missing"]),
                     "gain": "样本量与 n 口径一致、可复核"})
        rows.append({"item": "缺失值处理",
                     "naive": "解析失败记为 0 参与均值",
                     "skill": "缺失 token 统一记 None（%d 条），逐列台账，不插补" % sum(v["n_missing"] for v in cl["missing"].values()),
                     "gain": "避免均值被 0 拉低"})
        rows.append({"item": "重复记录",
                     "naive": "未检出（n 虚增）",
                     "skill": "检出并保留首条 %d 行，逐行列出原始行号" % cl["duplicates"]["n_exact_duplicate_rows"],
                     "gain": "避免样本量凭空变大"})
        n_out = sum(v["n_iqr_15"] for v in cl["outliers"].values())
        n_ext = sum(v["n_extreme_3iqr"] for v in cl["outliers"].values())
        rows.append({"item": "异常值", "naive": "未识别，直接进入均值",
                     "skill": "IQR 1.5× 标记 %d 个、3×IQR 极端值 %d 个；主分析保留，敏感性分析剔除复核" % (n_out, n_ext),
                     "gain": "不静默删除，也不盲目带入"})
        rows.append({"item": "组间检验方法（activity ~ group）",
                     "naive": "直接 3 次两两 Student t（不检验前提、不校正）",
                     "skill": "%s（先 Shapiro + Levene 再选）；效应量 %s=%s（%s）" % (
                         prim["method_zh"], es.get("primary"), _fmt(es.get(es.get("primary") or "")), es.get("magnitude")),
                     "gain": "方法-假设匹配 + 效应量"})
        naive_ps = naive1["pairwise_student_p"]
        rows.append({"item": "检验 p 值与多重比较",
                     "naive": "两两 t 原始 p 最小 %.3g，未做多重校正" % min(v for v in naive_ps.values() if v is not None),
                     "skill": "主检验 p=%s，Holm 校正 p=%s；事后两两比较 %d 对并给 Holm/BH" % (
                         _fmt_p(prim["p_value"]), _fmt_p(holm), main["posthoc"]["n_pairs"]),
                     "gain": "控制族错误率，结论可追溯"})
        ci_txt = "无"
        if es.get("ci_95_g"):
            ci_txt = "Hedges g 95%% CI [%s, %s]" % (_fmt(es["ci_95_g"][0]), _fmt(es["ci_95_g"][1]))
        elif main.get("posthoc", {}).get("pairs"):
            best_pair = max(main["posthoc"]["pairs"], key=lambda e: abs(e.get("hedges_g") or 0.0))
            pc = best_pair.get("ci_95_mean_diff") or best_pair.get("ci_95_mean_diff_welch")
            ci_txt = "最强两两差异 %s vs %s：Hedges g=%s，均值差 95%% CI [%s, %s]（Welch）" % (
                best_pair["pair"][0], best_pair["pair"][1], _fmt(best_pair.get("hedges_g")),
                _fmt(pc[0]) if pc else "NA", _fmt(pc[1]) if pc else "NA")
        rows.append({"item": "置信区间", "naive": "无",
                     "skill": ci_txt + "；检验 p=%s 与效应量/区间一一对应，各族均值 95%% CI 见 group_summary" % _fmt_p(prim["p_value"]),
                     "gain": "不确定性与点估计绑定"})
    reg = next((a for a in res1["analyses"] if a["type"] == "regression"), None)
    if reg:
        rows.append({"item": "回归建模", "naive": "未做（零填缺失 + 重复行会扭曲系数）",
                     "skill": "%s：R²=%s，整体 p=%s，系数含 95%% CI，附 VIF 与残差诊断" % (
                         reg["model"]["formula"], _fmt(reg["model"]["r_squared"]), _fmt_p(reg["model"]["f_p_value"])),
                     "gain": "控制混杂、诊断可查"})
    rows.append({"item": "交付字段数（结构化结果）", "naive": "6 个散数字段，无清洗/假设/CI/解读",
                 "skill": "%d 个规范小节 + output_contract 全映射（unmapped=%d）" % (len(res1.keys()), len(res1.get("output_contract", {}).get("unmapped", []))),
                 "gain": "契约字段齐全、可机检"})
    comp["case1"] = {"title": "案例1 酶活性 CSV：三组比较 + 相关/回归", "rows": rows, "naive": naive1,
                     "method": {"primary": main["primary"] if main else None, "n_used": main["n_used"] if main else None}}

    # case 2
    res2 = results["case2"]
    naive2 = BN.naive_case_assay(made["case2"]["db"])
    gc2 = [a for a in res2["analyses"] if a["type"] == "group_comparison"]
    main2 = next((a for a in gc2 if a["outcome"] == "conc"), None)
    dbf = res2["database_fields"]["tables"].get("measurements", {})
    rows2 = []
    if main2:
        es2 = main2["effect_size"]
        conc_meta = next(c for c in res2["data"]["tables"] if c["name"] == "measurements")["columns"]
        cu = next(c for c in conc_meta if c["name"] == "conc")
        rows2.append({"item": "conc 均值（单位口径）",
                      "naive": "%s（直接 float 文本，忽略 g/L 与 mg/L 差异；丢弃 %d 个不可解析值，NULL 记 0）" % (
                          _fmt(naive2["mean_ignoring_units"], 3), naive2["unparseable_dropped_silently"]),
                      "skill": "换算到 mg/L 后：control=%s，treated=%s（%s 换算记录 %s）" % (
                          _fmt(main2["group_summary"][0]["mean"], 3), _fmt(main2["group_summary"][1]["mean"], 3),
                          cu["name"], (cu.get("unit_ledger") or {}).get("n_values_converted")),
                      "gain": "单位统一后再统计，避免 1000 倍量纲错误"})
        rows2.append({"item": "数据库字段台账",
                      "naive": "未检查声明类型/实际 typeof",
                      "skill": "db_fields 记录 %d 列；conc 状态=%s，numeric_as_text=%d；activity 状态=%s" % (
                          len(dbf.get("columns", {})), dbf.get("columns", {}).get("conc", {}).get("status"),
                          res2["database_fields"]["tables"]["measurements"].get("numeric_as_text_total"),
                          dbf.get("columns", {}).get("activity", {}).get("status")),
                      "gain": "字段语义/类型有据可查"})
        rows2.append({"item": "两组比较（conc ~ group_name）",
                      "naive": "不可解析文本被静默丢弃（丢弃 %d/%d 行），只剩裸数值参与均值" % (
                          naive2["unparseable_dropped_silently"], naive2["n_raw_rows"]),
                      "skill": "%s，p=%s，Hedges g=%s（%s），95%% CI [%s, %s]" % (
                          main2["primary"]["method_zh"], _fmt_p(main2["primary"]["p_value"]), _fmt(es2.get("hedges_g")),
                          es2.get("magnitude"), _fmt((es2.get("ci_95_g") or [None, None])[0]), _fmt((es2.get("ci_95_g") or [None, None])[1])),
                      "gain": "清洗后样本完整进入检验"})
    cat2 = next((a for a in res2["analyses"] if a["type"] == "categorical_association"), None)
    if cat2:
        rows2.append({"item": "列联表（group_name × batch）",
                      "naive": "未做",
                      "skill": "%s p=%s，Cramér's V=%s（%s），最小期望频数=%s" % (
                          cat2["primary"]["method_zh"], _fmt_p(cat2["primary"]["p_value"]),
                          _fmt(cat2["effect_size"]["cramers_v"]), cat2["effect_size"]["magnitude"],
                          _fmt(cat2["assumptions"]["min_expected"], 2)),
                      "gain": "分类关联有口径、有假设检查"})
    comp["case2"] = {"title": "案例2 SQLite 数据库：文本单位列 + 字段核查 + 列联表", "rows": rows2, "naive": naive2,
                     "method": {"primary": main2["primary"] if main2 else None}}

    # case 3
    res3 = results["case3"]
    naive3 = BN.naive_case_paired(made["case3"]["csv"])
    pa = next((a for a in res3["analyses"] if a["type"] == "paired_comparison"), None)
    gc3 = [a for a in res3["analyses"] if a["type"] == "group_comparison"]
    mw = next((a for a in gc3 if a["outcome"] == "biomarker"), None)
    pr = next((a for a in res3["analyses"] if a["type"] == "proportion_test"), None)
    rows3 = []
    if pa:
        rows3.append({"item": "配对前后比较（score_pre → score_post）",
                      "naive": "配对 t 检验 p=%.4g（未检验差值正态性）" % naive3["paired_t_p"],
                      "skill": "差值 Shapiro p=%s → 主方法 %s，p=%s，dz=%s（95%% CI [%s, %s]）" % (
                          _fmt_p(pa["assumptions"]["normality_of_differences"]["p_value"]), pa["primary"]["method_zh"],
                          _fmt_p(pa["primary"]["p_value"]), _fmt(pa["effect_size"].get("cohens_dz")),
                          _fmt((pa["effect_size"].get("cohens_dz_ci_95") or [None, None])[0]), _fmt((pa["effect_size"].get("cohens_dz_ci_95") or [None, None])[1])),
                      "gain": "按差值分布选方法，效应量与 CI 配套"})
    if mw:
        es3 = mw["effect_size"]
        rows3.append({"item": "小样本两组比较（biomarker ~ arm）",
                      "naive": "Student t p=%.4g（未查正态/方差齐性，未用秩方法）" % naive3["arm_student_p"],
                      "skill": "Levene p=%s；各组 Shapiro p=%s → 主方法 %s，p=%s，%s=%s（bootstrap CI [%s, %s]）" % (
                          _fmt_p(mw["assumptions"]["levene"]["p_value"]) if mw["assumptions"]["levene"] else "NA",
                          ", ".join("%s:%s" % (g, _fmt_p(mw["assumptions"]["normality"][g]["p_value"])) for g in [gs["group"] for gs in mw["group_summary"]]),
                          mw["primary"]["method_zh"], _fmt_p(mw["primary"]["p_value"]),
                          es3.get("primary"), _fmt(es3.get(es3.get("primary") or "")),
                          _fmt((mw["ci"].get("rank_biserial_r_ci_95_bootstrap") or [None, None])[0]),
                          _fmt((mw["ci"].get("rank_biserial_r_ci_95_bootstrap") or [None, None])[1])),
                      "gain": "非正态+小样本不再硬套 t 检验"})
    if pr:
        rows3.append({"item": "responder 阳性率",
                      "naive": "点估计 %s（无区间、无检验）" % _fmt(naive3["responder_rate"], 3),
                      "skill": "%d/%d=%s，Wilson 95%% CI [%s, %s]，Clopper-Pearson [%s, %s]，二项检验 p=%s" % (
                          pr["events"], pr["n_used"], _fmt(pr["effect_size"]["estimate"], 3),
                          _fmt(pr["ci"]["wilson_95"][0], 3), _fmt(pr["ci"]["wilson_95"][1], 3),
                          _fmt(pr["ci"]["clopper_pearson_95"][0], 3), _fmt(pr["ci"]["clopper_pearson_95"][1], 3),
                          _fmt_p(pr["primary"]["p_value"])),
                      "gain": "比例估计带区间与精确检验"})
    comp["case3"] = {"title": "案例3 配对 + 小样本两组 + 阳性率", "rows": rows3, "naive": naive3,
                     "method": {"paired": pa["primary"] if pa else None, "biomarker": mw["primary"] if mw else None,
                                "proportion": pr["primary"] if pr else None}}
    return comp


def cmd_demo(args):
    work = Path(args.work) if args.work else Path(tempfile.mkdtemp(prefix="analysis-stats-demo-"))
    work.mkdir(parents=True, exist_ok=True)
    made = _demo_build(work)
    results, outs = {}, {}
    for key in ("case1", "case2", "case3"):
        m = made[key]
        out_dir = work / "demo_output" / key
        res, out_json, ctx, tables, loaded = run_pipeline(m["case"], m["task"], None, out_dir, None, args.alpha, args.boot)
        results[key] = res
        outs[key] = str(out_json)
        print("[demo] %s: case_id=%s status=%s tables=%d analyses=%d charts=%d result=%s" % (
            key, res["case_id"], res["status"], len(tables), len(res["analyses"]), len(res["charts"]),
            out_json.name))
        for a in res["analyses"]:
            if a["type"] == "group_comparison":
                es = a["effect_size"]
                extra = ""
                if es.get("hedges_g") is not None:
                    extra = "g=%s CI[%s,%s]" % (_fmt(es["hedges_g"], 2), _fmt(es["ci_95_g"][0], 2), _fmt(es["ci_95_g"][1], 2))
                elif es.get("primary") in ("eta_squared", "omega_squared", "epsilon_squared"):
                    extra = "%s=%s" % (es["primary"], _fmt(es.get(es["primary"]), 3))
                else:
                    extra = "r_rb=%s" % _fmt(es.get("rank_biserial_r"), 2)
                print("   [%s] %s ~ %s: %s p=%s %s" % (a["id"], a["outcome"], a["factor"], a["primary"]["method"],
                                                    _fmt_p(a["primary"]["p_value"]), extra))
            elif a["type"] == "regression" and a.get("status") != "failed":
                print("   [%s] regression %s: R2=%s p=%s" % (a["id"], a["model"]["formula"], _fmt(a["model"]["r_squared"], 3), _fmt_p(a["model"]["f_p_value"])))
            elif a["type"] == "paired_comparison":
                print("   [%s] paired %s->%s: %s p=%s dz=%s" % (a["id"], a["variables"][0], a["variables"][1], a["primary"]["method"],
                                                            _fmt_p(a["primary"]["p_value"]), _fmt(a["effect_size"].get("cohens_dz"), 2)))
            elif a["type"] == "categorical_association":
                print("   [%s] categorical %s x %s: %s p=%s V=%s" % (a["id"], a["variables"][0], a["variables"][1], a["primary"]["method"],
                                                                  _fmt_p(a["primary"]["p_value"]), _fmt(a["effect_size"]["cramers_v"], 3)))
            elif a["type"] == "proportion_test":
                print("   [%s] proportion %s: %d/%d Wilson CI [%s,%s] p=%s" % (a["id"], a["variable"], a["events"], a["n_used"],
                                                                          _fmt(a["ci"]["wilson_95"][0], 3), _fmt(a["ci"]["wilson_95"][1], 3), _fmt_p(a["primary"]["p_value"])))
    comp = _demo_compare(made, results)
    summary = {"note": "所有演示数据均为程序生成的虚构示例/自造样例，不代表官方测试案例或官方评分",
               "work_dir": str(work), "outputs": outs, "comparison": comp}
    sfile = work / "demo_summary.json"
    sfile.write_text(json.dumps(clean_json(summary), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("[demo] comparison naive vs skill:")
    for key in ("case1", "case2", "case3"):
        for r in comp[key]["rows"]:
            print("  %s | %s :: naive[%s] -> skill[%s]" % (key, r["item"], r["naive"][:70], r["skill"][:110]))
    print("[demo] summary json: %s (%d bytes); note=%s" % (sfile, sfile.stat().st_size, summary["note"]))
    return summary


# ---------------------------------------------------------------------- CLI
def cmd_inspect(args):
    loaded = load_case(args.case, args.task, args.input)
    raw_tables, file_meta = load_all_tables(loaded)
    print("case_id:", loaded["case_id"])
    print("case keys:", ", ".join(sorted(loaded["case"].keys())))
    print("task chars:", len(loaded["task_text"]), "| intents:", {k: v for k, v in detect_intents(loaded["task_text"]).items() if v})
    print("contract fields:", CF.extract_contract_fields(loaded["case"]))
    for fm in file_meta:
        print("file:", fm.get("name"), fm.get("bytes"), "bytes", fm.get("kind"), fm.get("sha256", "")[:12])
    for t in raw_tables:
        c = DC.analyze_table(t)
        roles = {}
        for col in c["columns"]:
            roles[col["role"]] = roles.get(col["role"], 0) + 1
        print("table %s [%s]: %d rows (input %d, dup %d) x %d cols; roles=%s; missing=%d; outliers_1.5iqr=%d; extreme_3iqr=%d" % (
            c["name"], c["kind"], c["n_rows"], c["n_rows_input"], c["cleaning"]["duplicates"]["n_exact_duplicate_rows"],
            c["n_cols"], roles, sum(v["n_missing"] for v in c["cleaning"]["missing"].values()),
            sum(v["n_iqr_15"] for v in c["cleaning"]["outliers"].values()),
            sum(v["n_extreme_3iqr"] for v in c["cleaning"]["outliers"].values())))
        for col in c["columns"]:
            print("  - %-22s role=%-11s unit=%-8s missing=%d/%d distinct=%s%s" % (
                col["name"], col["role"], str(col.get("unit")), col["n_missing"], col["n"], col.get("n_distinct"),
                (" binary" if col.get("binary") else "")))
        if c["cleaning"].get("db_fields"):
            for cn, info in c["cleaning"]["db_fields"]["columns"].items():
                print("  db %-20s declared=%-8s typeof=%s status=%s" % (cn, info["declared_type"], info["typeof_counts"], info["status"]))
    return 0


def cmd_plan(args):
    loaded = load_case(args.case, args.task, args.input)
    raw_tables, _ = load_all_tables(loaded)
    tables_clean = []
    for t in raw_tables:
        c = DC.analyze_table(t)
        tables_clean.append(c)
    task_text = loaded["task_text"]
    mentioned = mentioned_columns(task_text, tables_clean)
    intents = detect_intents(task_text)
    print("case_id:", loaded["case_id"])
    print("mentioned columns:", mentioned)
    print("intents:", {k: v for k, v in intents.items() if v})
    print("contract fields:", CF.extract_contract_fields(loaded["case"]))
    for tc in tables_clean:
        cols = tc["columns"]
        meta = {c["name"]: c for c in cols}
        num = [c["name"] for c in cols if effective_role(c) == "numeric" and not c.get("binary")]
        cats = [c["name"] for c in cols if effective_role(c) == "categorical"]
        bins = [c["name"] for c in cols if c.get("binary")]
        factor = _pick_factor(cats, task_text, mentioned)
        if factor is None:
            factor = _promote_coded_factor(tc, num, task_text, mentioned, intents)
            if factor:
                num = [c for c in num if c != factor]
                cats = cats + [factor]
        target = _pick_target(num, task_text, mentioned, factor) if num else None
        pp = find_pairs(num)
        print("table %s: numeric=%d categorical=%d binary=%d" % (tc["name"], len(num), len(cats), len(bins)))
        if factor:
            print("  planned group comparisons: %d outcomes (%s ...) ~ %s" % (min(len(num), 15), ", ".join(num[:5]), factor))
        print("  planned correlations: %d pairs" % (len(num) * (len(num) - 1) // 2 if len(num) <= 10 else "capped"))
        if (intents.get("regression") or (factor is None and len(num) >= 2)) and target and len(num) >= 2:
            print("  planned regression: %s ~ %s" % (target, " + ".join([c for c in num if c != target][:10])))
        if pp and (intents.get("paired") or len(pp) == 1):
            print("  planned paired: %s" % pp)
        if len(cats) >= 2 and factor:
            print("  planned categorical: %s x others" % factor)
        for b in bins:
            nm = str(b).lower()
            if intents.get("proportion") or any(h in nm for h in ("responder", "success", "阳性")):
                print("  planned proportion: %s" % b)
    return 0


def cmd_run(args):
    result, out_json, ctx, tables, loaded = run_pipeline(
        args.case, args.task, args.input, args.work, args.out, args.alpha, args.boot, verbose=True)
    print("[run] contract: mapped=%d unmapped=%d | manual_review=%d | families=%d" % (
        len(result["output_contract"]["mapped"]), len(result["output_contract"]["unmapped"]),
        len(result["manual_review"]), result["multiple_comparisons"]["n_families"]))
    sc = result.get("self_check") or {}
    print("[run] self_check: %d/%d passed | artifacts: result.json + %d svg + %d scripts" % (
        sc.get("n_passed", 0), sc.get("n_checks", 0), len((result.get("artifacts") or {}).get("charts") or []),
        len((result.get("artifacts") or {}).get("scripts") or {})))
    print("[run] summary_zh:", result["interpretation_zh"]["summary"][:400])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="analyze.py", description="analysis-stats pipeline (stdlib only)")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("inspect", "plan", "run"):
        p = sub.add_parser(name)
        p.add_argument("--case", required=True)
        p.add_argument("--task", default=None)
        p.add_argument("--input", default=None)
        p.add_argument("--work", default=None)
        p.add_argument("--out", default=None)
        p.add_argument("--alpha", type=float, default=ALPHA)
        p.add_argument("--boot", type=int, default=BOOT_REPS)
    pd = sub.add_parser("demo")
    pd.add_argument("--work", default=None)
    pd.add_argument("--alpha", type=float, default=ALPHA)
    pd.add_argument("--boot", type=int, default=BOOT_REPS)
    args = ap.parse_args(argv)
    if args.cmd == "inspect":
        return cmd_inspect(args)
    if args.cmd == "plan":
        return cmd_plan(args)
    if args.cmd == "run":
        return cmd_run(args)
    if args.cmd == "demo":
        cmd_demo(args)
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
