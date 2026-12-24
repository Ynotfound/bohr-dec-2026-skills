"""Same-data contrast: naive shortcut baseline vs the analysis-stats pipeline.

Runs the skill pipeline on the case (or reuses an existing result.json) and builds
a deliberately naive baseline on the SAME raw input tables: missing/non-numeric
cells are zero-filled, duplicates are kept, units and SQLite declared types are
ignored, every group pair gets Student t, correlations are Pearson only, and
there are no assumption checks, effect sizes, confidence intervals, multiplicity
corrections, charts or self-check.  The naive side is a scripted simulation of
common shortcut behaviour, NOT the transcript of any official baseline agent;
both sides read the same input files so differences can be traced.

Usage:
  python3 -B scripts/contrast.py --case /input/case.json --task /input/task.md \
      --input /input --work /app/work --out /app/output/baseline_contrast.json \
      [--result /app/output/result.json] [--alpha 0.05] [--boot 1000]
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import analyze as A  # noqa: E402
import baseline_naive as BN  # noqa: E402
import dataclean as DC  # noqa: E402
import statlib as S  # noqa: E402

NOTE = ("同数据对照：naive 为脚本模拟的常见捷径做法（缺失/非数值补 0、保留重复、忽略单位与 SQLite 声明类型、"
        "一律 Student t/Pearson、不检验前提、无效应量/置信区间/多重校正/图表/自检），并非官方基础 Agent 的原始输出；"
        "两侧读取同一份输入数据，t 分布/OLS 复用同一 statlib 公式，差异只来自处理流程与统计规范。")


def _label(v):
    if v is None or DC.is_missing_value(v):
        return None
    s = str(v).strip()
    try:
        f = float(s)
        if abs(f - round(f)) < 1e-9:
            return str(int(round(f)))
        return str(f)
    except ValueError:
        return s


def _num(v):
    """Naive numeric coercion: missing or unparseable -> 0.0 (records how often)."""
    if v is None or DC.is_missing_value(v):
        return 0.0, True
    try:
        return float(str(v).strip()), False
    except (TypeError, ValueError):
        return 0.0, True


def _cols(raw):
    return {str(c): i for i, c in enumerate(raw.get("columns") or [])}


def naive_group(raw, factor, outcome):
    cm = _cols(raw)
    if factor not in cm or outcome not in cm:
        return None
    fi, oi = cm[factor], cm[outcome]
    groups, zeros = {}, 0
    for r in raw["raw_rows"]:
        g = _label(r[fi])
        if g is None:
            continue
        v, z = _num(r[oi])
        zeros += 1 if z else 0
        groups.setdefault(g, []).append(v)
    labels = sorted(groups)
    pairs = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            r = BN.naive_student_t(groups[labels[i]], groups[labels[j]])
            pairs.append({"pair": [labels[i], labels[j]], "student_p": None if r is None else r["p_value"]})
    ps = [p["student_p"] for p in pairs if p["student_p"] is not None]
    return {"n_used": sum(len(v) for v in groups.values()), "zero_filled": zeros,
            "group_means": {g: BN.naive_describe(v)["mean"] for g, v in groups.items()},
            "n_pairs": len(pairs), "pairwise_student_p": pairs,
            "naive_method": ("student_t" if len(labels) == 2
                             else "min pairwise Student t (k=%d, no correction)" % len(labels)),
            "naive_p": min(ps) if ps else None}


def naive_corr(raw, xcol, ycol):
    cm = _cols(raw)
    if xcol not in cm or ycol not in cm:
        return None
    xi, yi = cm[xcol], cm[ycol]
    xs, ys, zeros = [], [], 0
    for r in raw["raw_rows"]:
        a, z1 = _num(r[xi])
        b, z2 = _num(r[yi])
        zeros += (1 if z1 else 0) + (1 if z2 else 0)
        xs.append(a)
        ys.append(b)
    pr = S.pearson(xs, ys)
    return {"n_used": len(xs), "zero_filled": zeros, "naive_method": "pearson (zero-filled, no normality check)",
            "naive_r": None if pr is None else pr["r"], "naive_p": None if pr is None else pr["p_value"]}


def naive_regression(raw, target, predictors):
    cm = _cols(raw)
    if target not in cm or not predictors or any(p not in cm for p in predictors):
        return None
    ti = cm[target]
    ps = [cm[p] for p in predictors]
    y, zeros = [], 0
    cols_ = [[] for _ in ps]
    for r in raw["raw_rows"]:
        v, z = _num(r[ti])
        zeros += 1 if z else 0
        y.append(v)
        for k, pi in enumerate(ps):
            w, z2 = _num(r[pi])
            zeros += 1 if z2 else 0
            cols_[k].append(w)
    try:
        fit = S.ols(y, cols_, list(predictors))
    except Exception:  # noqa: BLE001
        fit = {"error": "ols failed"}
    return {"n_used": len(y), "zero_filled": zeros,
            "naive_method": "ols (zero-filled rows, no diagnostics, no VIF/CI)",
            "naive_r2": fit.get("r_squared"), "naive_error": fit.get("error")}


def naive_paired(raw, pre, post):
    cm = _cols(raw)
    if pre not in cm or post not in cm:
        return None
    pi, qi = cm[pre], cm[post]
    diffs, zeros = [], 0
    for r in raw["raw_rows"]:
        a, z1 = _num(r[pi])
        b, z2 = _num(r[qi])
        zeros += (1 if z1 else 0) + (1 if z2 else 0)
        diffs.append(b - a)
    n = len(diffs)
    m = sum(diffs) / n if n else 0.0
    sd = (sum((v - m) ** 2 for v in diffs) / (n - 1)) ** 0.5 if n > 1 else 0.0
    t = m / (sd / n ** 0.5) if sd > 0 else None
    p = S.t_two_sided(t, n - 1) if t is not None else None
    return {"n_used": n, "zero_filled": zeros, "naive_method": "paired_t (zero-filled, no normality check)",
            "naive_p": p}


def naive_cat(raw, a, b):
    cm = _cols(raw)
    if a not in cm or b not in cm:
        return None
    ai, bi = cm[a], cm[b]
    rows_ = {}
    for r in raw["raw_rows"]:
        la, lb = _label(r[ai]), _label(r[bi])
        if la is None or lb is None:
            continue
        rows_.setdefault(la, {})
        rows_[la][lb] = rows_[la].get(lb, 0) + 1
    ra, cb = sorted(rows_), sorted({k for v in rows_.values() for k in v})
    tab = [[rows_[x].get(y, 0) for y in cb] for x in ra]
    chi = S.chi2_contingency(tab, yates=False) if len(ra) > 1 and len(cb) > 1 and sum(map(sum, tab)) > 0 else None
    return {"n_used": sum(map(sum, tab)) if tab else 0, "naive_method": "pearson chi-square only (no Yates/Fisher selection)",
            "naive_p": None if chi is None else chi.get("p_value")}


def _skill_counts(res):
    an = res.get("analyses") or []
    prim = {}
    for a in an:
        m = (a.get("primary") or {}).get("method") or (a.get("model") or {}).get("method") or "unknown"
        prim[m] = prim.get(m, 0) + 1
    n_assume = 0
    for a in an:
        ass = a.get("assumptions") or {}
        n_assume += sum(1 for k, v in ass.items() if isinstance(v, dict) and k not in ("variance",))
        if ass.get("levene"):
            n_assume += 1
    clean_ = (res.get("cleaning") or {}).get("tables") or {}
    missing = 0
    out15 = out3 = 0
    unit_conv = unit_issue = 0
    for t in clean_.values():
        for ml in (t.get("missing") or {}).values():
            missing += ml.get("n_missing") or 0
        for ol in (t.get("outliers") or {}).values():
            out15 += ol.get("n_iqr_15") or 0
            out3 += ol.get("n_extreme_3iqr") or 0
        for ul in (t.get("units") or {}).values():
            if isinstance(ul, dict):
                if ul.get("status") == "converted":
                    unit_conv += 1
                elif ul.get("status") in ("mixed_incompatible", "observed_only", "header_unit_only"):
                    unit_issue += 1
    db_issues = 0
    for t in clean_.values():
        df = t.get("db_fields") or {}
        for info in (df.get("columns") or {}).values():
            if info.get("status") != "consistent":
                db_issues += 1
    mc = res.get("multiple_comparisons") or {}
    sc = res.get("self_check") or {}
    art = res.get("artifacts") or {}
    return {"tables": (res.get("accounting") or {}).get("tables") or {},
            "totals": (res.get("accounting") or {}).get("totals") or {},
            "n_missing_cells": missing, "outliers_1_5iqr": out15, "outliers_3iqr": out3,
            "units_converted_columns": unit_conv, "unit_issue_columns": unit_issue, "db_field_issues": db_issues,
            "n_analyses": len(an), "primary_methods": prim, "assumption_checks": n_assume,
            "n_effect_sizes": sum(1 for a in an if "effect_size" in a),
            "n_confidence_intervals": sum(1 for a in an if "ci" in a),
            "n_charts": len(res.get("charts") or []),
            "n_families": mc.get("n_families", 0), "n_tests_in_families": mc.get("n_tests_in_families", 0),
            "n_manual_review": len(res.get("manual_review") or []),
            "self_check": "%d/%d" % (sc.get("n_passed", 0), sc.get("n_checks", 0)),
            "artifacts": art.get("n_files", 0),
            "contract_mapped": len((res.get("output_contract") or {}).get("mapped") or {}),
            "contract_unmapped": len((res.get("output_contract") or {}).get("unmapped") or [])}


def _pairs(res, raw_by_table):
    out, errs = [], []
    used = {}
    for a in res.get("analyses") or []:
        if len(out) >= 12:
            break
        t = a.get("type")
        key = (t, a.get("table"))
        if used.get(key, 0) >= 3:
            continue
        raw = raw_by_table.get(a.get("table"))
        if raw is None:
            continue
        try:
            if t == "group_comparison":
                nv = naive_group(raw, a.get("factor"), a.get("outcome"))
                if nv is None:
                    continue
                out.append({"analysis": a.get("id"), "type": t, "factor": a.get("factor"), "outcome": a.get("outcome"),
                            "naive_method": nv["naive_method"], "naive_p": nv["naive_p"],
                            "naive_n_used": nv["n_used"], "naive_zero_filled": nv["zero_filled"],
                            "skill_method": (a.get("primary") or {}).get("method"),
                            "skill_p": (a.get("primary") or {}).get("p_value"), "skill_n_used": a.get("n_used"),
                            "skill_posthoc_pairs": ((a.get("posthoc") or {}).get("n_pairs"))})
            elif t == "correlation":
                v = a.get("variables") or []
                if len(v) != 2:
                    continue
                nv = naive_corr(raw, v[0], v[1])
                if nv is None:
                    continue
                out.append({"analysis": a.get("id"), "type": t, "variables": v,
                            "naive_method": nv["naive_method"], "naive_r": nv["naive_r"], "naive_p": nv["naive_p"],
                            "naive_n_used": nv["n_used"], "naive_zero_filled": nv["zero_filled"],
                            "skill_method": (a.get("primary") or {}).get("method"),
                            "skill_r": (a.get("primary") or {}).get("estimate"),
                            "skill_p": (a.get("primary") or {}).get("p_value"), "skill_n_used": a.get("n_used")})
            elif t == "regression":
                nv = naive_regression(raw, a.get("outcome"), a.get("predictors") or [])
                if nv is None:
                    continue
                out.append({"analysis": a.get("id"), "type": t, "formula": (a.get("model") or {}).get("formula"),
                            "naive_method": nv["naive_method"], "naive_r2": nv["naive_r2"],
                            "naive_n_used": nv["n_used"], "naive_zero_filled": nv["zero_filled"],
                            "skill_method": "ols + VIF/残差诊断 + 系数 CI 与标准化系数",
                            "skill_r2": (a.get("model") or {}).get("r_squared"), "skill_n_used": a.get("n_used"),
                            "skill_n_predictors": len(a.get("predictors") or [])})
            elif t == "paired_comparison":
                v = a.get("variables") or []
                if len(v) != 2:
                    continue
                nv = naive_paired(raw, v[0], v[1])
                if nv is None:
                    continue
                out.append({"analysis": a.get("id"), "type": t, "variables": v,
                            "naive_method": nv["naive_method"], "naive_p": nv["naive_p"],
                            "naive_n_used": nv["n_used"], "naive_zero_filled": nv["zero_filled"],
                            "skill_method": (a.get("primary") or {}).get("method"),
                            "skill_p": (a.get("primary") or {}).get("p_value"), "skill_n_used": a.get("n_used")})
            elif t == "categorical_association":
                v = a.get("variables") or []
                if len(v) != 2:
                    continue
                nv = naive_cat(raw, v[0], v[1])
                if nv is None:
                    continue
                out.append({"analysis": a.get("id"), "type": t, "variables": v,
                            "naive_method": nv["naive_method"], "naive_p": nv["naive_p"],
                            "naive_n_used": nv["n_used"],
                            "skill_method": (a.get("primary") or {}).get("method"),
                            "skill_p": (a.get("primary") or {}).get("p_value"), "skill_n_used": a.get("n_used")})
            else:
                continue
            used[key] = used.get(key, 0) + 1
        except Exception as exc:  # noqa: BLE001
            errs.append("%s: %s" % (a.get("id"), type(exc).__name__))
    return out, errs


def build_contrast(case_path, task_path=None, input_dir=None, work_dir=None, result_path=None,
                   out_path=None, alpha=None, boot=None):
    out_file = Path(out_path) if out_path else None
    errors = []
    res = None
    if result_path and Path(result_path).is_file():
        try:
            res = json.loads(Path(result_path).read_text("utf-8"))
        except Exception as exc:  # noqa: BLE001
            errors.append("result_load: %s" % type(exc).__name__)
    if res is None:
        a = alpha if alpha is not None else A.ALPHA
        b = boot if boot is not None else A.BOOT_REPS
        work = Path(work_dir) if work_dir else Path.cwd() / "contrast_work"
        outj = out_file.parent / "result.json" if out_file else work / "output" / "result.json"
        res, _, _, _, _ = A.run_pipeline(case_path, task_path, input_dir, work, outj, a, b)
    loaded = A.load_case(case_path, task_path, input_dir)
    raw_tables, _ = A.load_all_tables(loaded)
    raw_by_table = {t["name"]: t for t in raw_tables}
    sk = _skill_counts(res)
    pairs, perrs = _pairs(res, raw_by_table)
    errors.extend(perrs)
    naive_rows_total = sum(len(t["raw_rows"]) for t in raw_tables)
    sk_tot = sk["totals"]
    rows = [
        {"dimension": "样本量与重复记录",
         "naive": "使用全部 %d 行（重复记录未去重、未记录行号）" % naive_rows_total,
         "skill": "输入 %s 行，去掉精确重复 %s 行，分析 %s 行（accounting 恒等式可核对）" % (
             sk_tot.get("n_rows_input"), sk_tot.get("n_exact_duplicates_removed"), sk_tot.get("n_rows_analyzed")),
         "evidence": "accounting.tables / cleaning.tables.*.duplicates"},
        {"dimension": "缺失值处理",
         "naive": "缺失或非数值共 %d 个单元格一律补 0 参与计算（均值/方差被拉低）" % sk["n_missing_cells"],
         "skill": "%d 个缺失单元格逐列台账，不插补不补 0，按变量完整个案并报告 n_used / n_excluded_missing" % sk["n_missing_cells"],
         "evidence": "missing_report / cleaning.tables.*.missing"},
        {"dimension": "异常值",
         "naive": "不识别、不标记",
         "skill": "IQR 1.5× 标记 %d 个、3×IQR 极端 %d 个；主分析保留并做剔除敏感性复核" % (sk["outliers_1_5iqr"], sk["outliers_3iqr"]),
         "evidence": "outliers_report / analyses[*].sensitivity"},
        {"dimension": "单位与数据库字段",
         "naive": "忽略单位后缀与 SQLite 声明类型，字符串强转 float，失败即 0",
         "skill": "单位台账（换算 %d 列 / 需确认 %d 列），SQLite 声明类型 vs typeof 异常 %d 列" % (
             sk["units_converted_columns"], sk["unit_issue_columns"], sk["db_field_issues"]),
         "evidence": "cleaning.tables.*.units / database_fields"},
        {"dimension": "统计前提检验",
         "naive": "0 项（直接套 t 检验/相关）",
         "skill": "%d 项（Shapiro-Wilk/D'Agostino、Levene/Brown-Forsythe、残差正态与异方差、VIF）并据此选主方法" % sk["assumption_checks"],
         "evidence": "assumptions / analyses[*].method_selection.reason_zh"},
        {"dimension": "方法选择",
         "naive": "固定 Student t（多组也只做两两 t、不校正）/ Pearson",
         "skill": "按前提选择：" + "、".join("%s×%d" % (k, v) for k, v in sorted(sk["primary_methods"].items())),
         "evidence": "analyses[*].primary.method / secondary"},
        {"dimension": "效应量",
         "naive": "0 项",
         "skill": "%d 项（Hedges g/dz、η²/ω²/ε²、r/r_s、Cramér's V、rank-biserial 等，含量级说明）" % sk["n_effect_sizes"],
         "evidence": "effect_sizes / analyses[*].effect_size"},
        {"dimension": "置信区间",
         "naive": "0 项",
         "skill": "%d 项（bootstrap、Welch/Student 均值差、Fisher z、Wilson/Clopper-Pearson、非中心 t 效应量 CI）" % sk["n_confidence_intervals"],
         "evidence": "confidence_intervals / analyses[*].ci"},
        {"dimension": "多重比较",
         "naive": "不校正（多组两两比较 p 值直接下结论）",
         "skill": "%d 个检验族、%d 个检验，族内 Holm（主）+ BH（次）校正并给 p_holm/p_bh" % (sk["n_families"], sk["n_tests_in_families"]),
         "evidence": "multiple_comparisons / analyses[*].posthoc"},
        {"dimension": "图表",
         "naive": "0 张",
         "skill": "%d 张 SVG，每张记录 chart_type/选择理由/备选图型" % sk["n_charts"],
         "evidence": "charts / chart_plan / chart_selection"},
        {"dimension": "解读与人工复核",
         "naive": "只报 p 值，无中文解读、无限注意事项",
         "skill": "中文 summary/findings/CI 含义/统计 vs 实际意义/注意事项，manual_review %d 条" % sk["n_manual_review"],
         "evidence": "interpretation_zh / manual_review"},
        {"dimension": "可核验性与交付物",
         "naive": "无自检、无产物清单、不可复算",
         "skill": "artifacts %d 个文件（含 bytes+sha256）、self_check %s 通过；output_contract 映射 %d 项（未映射 %d 项诚实占位）" % (
             sk["artifacts"], sk["self_check"], sk["contract_mapped"], sk["contract_unmapped"]),
         "evidence": "artifacts / self_check / output_contract；另用 verify_result.py --crosscheck --rerun 复核"},
    ]
    payload = {"note": NOTE, "case_id": res.get("case_id"), "skill_version": (res.get("skill") or {}).get("version"),
               "skill_status": res.get("status"),
               "summary": {"skill": sk,
                           "naive": {"n_rows_used": naive_rows_total, "duplicates_removed": 0,
                                     "missing_zero_filled": sk["n_missing_cells"], "outliers_flagged": 0,
                                     "unit_checks": 0, "db_field_checks": 0, "assumption_tests": 0,
                                     "effect_sizes": 0, "confidence_intervals": 0, "multiplicity_adjusted": False,
                                     "charts": 0, "self_check": "none"}},
               "comparison": rows, "analysis_pairs": pairs, "errors": errors,
               "generated_by": "scripts/contrast.py (same input data; naive side is a scripted simulation)"}
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(prog="contrast.py", description="same-data naive vs skill contrast")
    ap.add_argument("--case", required=True)
    ap.add_argument("--task", default=None)
    ap.add_argument("--input", default=None)
    ap.add_argument("--work", default=None)
    ap.add_argument("--result", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--alpha", type=float, default=None)
    ap.add_argument("--boot", type=int, default=None)
    args = ap.parse_args(argv)
    out = Path(args.out) if args.out else (Path(args.work) / "baseline_contrast.json" if args.work else Path.cwd() / "baseline_contrast.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        payload = build_contrast(args.case, args.task, args.input, args.work, args.result, out, args.alpha, args.boot)
    except Exception as exc:  # noqa: BLE001 - still write an honest note
        payload = {"note": NOTE, "error": "%s: %s" % (type(exc).__name__, exc), "comparison": [], "analysis_pairs": []}
    out.write_text(json.dumps(A.clean_json(payload), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("[contrast] case=%s rows=%d pairs=%d errors=%d -> %s (%d bytes)" % (
        payload.get("case_id"), len(payload.get("comparison") or []), len(payload.get("analysis_pairs") or []),
        len(payload.get("errors") or []), out.name, out.stat().st_size))
    for r in payload.get("comparison") or []:
        print("  - %s | naive: %s | skill: %s" % (r["dimension"], r["naive"][:60], r["skill"][:90]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
