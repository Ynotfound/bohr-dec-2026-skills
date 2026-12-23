# 运行契约与输出格式（experiment-anomalies）

## 1. Harbor 运行环境契约

- Skill 安装目录：`/skills/weekly-skill`（即本仓库 `skills/experiment-anomalies/` 的内容）。
- 输入：`/input/case.json`（案例描述）与 `/input/task.md`（题目要求）；实际数据文件通常在 `/input/` 下，由 `case.json` 的 `inputs` 引用或由脚本在同目录/`/input` 中按文件名解析。
- 工作目录：`/app/work`（放中间产物，如 `case.json`、基线输出）。
- 最终结果：`/app/output/result.json`，必须包含题目 `output_contract` 要求的全部字段以及原始 `case_id`。
- 预算：≤ 64 次模型请求、≤ 900 秒墙钟、每次响应 ≤ 16384 token。本技能脚本离线、纯标准库、毫秒到秒级完成，不额外消耗模型请求。
- 交付物限制：≤ 50 个 UTF-8 文本文件、单文件 ≤ 500KB、总计 ≤ 2MB；不含符号链接与二进制文件（`.jsonl`、`.zip`、`.png`、`.pdf`、`.docx`、`.pptx`、`.xlsx` 不放进技能目录）。
- 文中所有路径使用 Linux 风格（`/skills/weekly-skill`、`/input/...`、`/app/...`、`/tmp/...`）。

## 2. 命令行（scripts/anomaly_audit.py）

```text
python3 -B anomaly_audit.py inspect FILES...
python3 -B anomaly_audit.py run CASE.json OUTDIR
python3 -B anomaly_audit.py verify RESULT.json [CASE.json] [--extra-dir DIR]...
python3 -B anomaly_audit.py baseline CASE.json OUTDIR
python3 -B anomaly_audit.py demo OUTDIR
```

| 子命令 | 作用 | 输出 | 退出码 |
| --- | --- | --- | --- |
| `inspect` | 探查表格：每文件/工作表的行列数、列角色、指标列单位与换算、数值占比 | JSON 数组到 stdout | 0；任一文件出错 1 |
| `run` | 读 case + 输入文件 → 分析 → 写 `OUTDIR/result.json` 与 `OUTDIR/report.md` | 摘要 JSON 到 stdout | 0；异常 2（打印 `{ok:false, error}`） |
| `verify` | 校验 result 自洽并回读原始文件核对证据行 | JSON `{ok, checks, errors, warnings, stats}` | 0 全部通过；1 有失败 |
| `baseline` | 朴素对照（全局均值±2SD，无分组/去趋势/伪迹处理） | `OUTDIR/baseline.json` + 摘要 | 0 |
| `demo` | 生成虚构合成数据并跑方法 + 朴素基线 + verify | `OUTDIR/demo_summary.json` 等（见第 6 节） | 0 |

`run` 只读输入与 case 文件，只写 `OUTDIR`；可用 `python3 -B` 避免生成 `__pycache__`。

## 3. case.json 结构

```json
{
  "case_id": "my-case-001",
  "title": "可选：案例标题",
  "inputs": ["data.csv", "workbook.xlsx"],
  "options": {"control_names": ["control", "blank"], "min_replicates": 3},
  "output_contract": {"fields": ["case_id", "status", "anomalies", "trends", "possible_causes", "review_steps"]}
}
```

- `case_id`：也接受 `id`、`case`、`caseId`、`case_no` 等别名；缺省时用 case 文件名（去扩展名）。
- `inputs`：字符串、字符串列表，或 `{name: path}` 映射；也接受 `data_files`、`files`、`data`、`paths`、`datasets`。相对路径按 case 文件所在目录解析。若没有任何外部文件可读，会尝试把 case.json 自身当数据表（内联记录/`columns`+`rows`）；再不行则 `input_errors` 记录原因并得到 `insufficient_data`。
- `options`：覆盖 `engine.DEFAULTS`（键名见 `SKILL.md` 参数表）；未知键被忽略。最终生效值写入 `options_used`。
- `output_contract`：可为字段名列表、`{fields|required_fields|required|keys|output_fields|schema: [...]}`、或自由文本。脚本做“契约回显”：
  - 若声明字段名已在 result 顶层则直接对应；否则按别名表（中英文关键词，如 `possible_causes → cause_candidates`、`follow_up_experiments → next_experiments`、`方案 → experiment_plan`）把对应字段**镜像到顶层**并记录；
  - `result.output_contract = {present, source, required_fields, fields_present, missing_fields, notes}`，`missing_fields` 应保持为空。

## 4. result.json 字段

顶层：`schema`（`experiment-anomalies/result/v1`）、`skill`（name/version）、`case_id`、`case_file`、`status`、`status_reasons`、`summary`、`data_inventory`、`column_mapping`、`unit_normalization`、`trends`、`anomalies`、`clusters`、`shared_timepoints`、`group_summaries`、`control_scopes`、`no_control_scopes`、`data_quality`、`cause_candidates`、`review_steps`、`next_experiments`、`experiment_plan`、`basis_and_risks`、`confirmation_items`、`uncertainties`、`limitations`、`change_log`、`output_contract`、`input_files_loaded`、`input_errors`、`task_context`、`options_used`、`runtime`。

关键条目：

- `summary`：`n_tables, n_rows, n_metrics, n_series_total, n_series_analysed, n_tab_groups, n_points_analysed, n_gaps, n_gap_reasons, n_quality_flags, n_saturated_points, n_anomalies, anomalies_by_kind, anomalies_by_severity, anomalies_by_attribution, n_clusters, n_shared_timepoints, n_cause_candidates, top_cause, trend_counts{increasing, decreasing, flat_or_ns, significant_change_points, plateau_series}, control_present, n_review_steps, n_next_experiments`。
- `trends[]`：`series_id, source, sheet, metric, base, x_column, x_kind, dims{sample,batch,channel,group,replicate}, unit_original, unit_canonical, quantity, n_points, n_gaps, x_range, rows[首,末], trend{method, slope_per_x, total_change, intercept, span_x, mk_S, mk_Z, mk_p, significant, direction}, change_point{...}|{skipped, reason}, plateau[], stats{n, n_saturated, resid_mad, resid_sigma, sigma_eff, scale_zero}`。`change_point` 含 `x, next_x, index, method, jump, z, n_splits, p_value, significant, alpha, left_median, right_median, shift, left_slope, right_slope, row_before, row_after`。
- `anomalies[]`：`id (AN-xxx), series_id, source, sheet, row, rows, data_index, metric, base, sample, batch, channel, group, replicate, x, y_value（规范单位）, y_raw（原始字面量）, unit_original, unit_canonical, residual, modified_z, local_residual, local_ratio, local_ratio_unbounded, score, severity, methods[], kind（series_point / replicate_outlier / differing_replicate / group_shift / extreme_group）, note（可选）, attribution{label, dimension, value, cluster_size, share, cluster_id?, scope_anomalies?}, is_control`。
- `clusters[]`：`id (CL-xx), scope[source, metric], type, dimension, value, size, share, enrichment, exposure_series, series_affected, control_involved, anomaly_ids[], rows[[file, sheet, row]], outside`。
- `shared_timepoints[]`：`scope, x, n_anomalies, control_involved, anomaly_ids[], refs[]`。
- `group_summaries[]`：`group_id (G-xxx), source, sheet, metric, sample, batch, channel, group, unit_original, unit_canonical, quantity, n_values, median, mad, robust_sigma, min, max, rows[], x_kind, is_control`。
- `data_quality`：`flags[]`（`sentinel_suspect / unit_unrecognized / duplicate_x / saturated / zero_residual_mad / series_gaps / mixed_cell_units / replicate_shortfall`，均带 `source`、`sheet`、行号或 `rows`）、`n_flags, gaps[]（source, sheet, row, metric, x, reason: missing|non_numeric|sentinel_suspect|x_not_numeric, raw, dims）, n_gaps, gap_reasons`。
- `cause_candidates[]`：见 `references/cause_rules.md`。
- `review_steps[]`：`id (RV-xx), cause_id, rule, action_type, targets{files, rows, row_refs, fields}, instruction, pass_criterion, fail_action, estimated_minutes, owner_hint`。
- `next_experiments[]`：`id (NX-xx), priority, change, rationale, linked_causes[], linked_evidence, resource_note, confirmation_required`。
- `experiment_plan`：`hypotheses[H1..H3: id, statement, test, outcome], variables{independent, dependent, grouping_factors, controlled, nuisance}, controls{status, detected_control_groups, no_control_scopes, note}, steps[], parameters{}, resources{inputs, n_tables, n_rows_total, n_series_analysed, n_tab_groups, dependencies}, decision_criteria[]`。
- `basis_and_risks`：`basis[{type, detail, source}], risks[{risk, level, detail, mitigation}], anomaly_handling[{situation, handling, residual_gap}]`。
- `confirmation_items[]`：`id (CF-xx), item, why, owner, priority, blocking`。
- `uncertainties[]`：`topic, level, detail`；`limitations[]`：字符串。
- `change_log[]`：`step, action, detail, io, target`（`read` / `write` / `verify` 等），只记录动作与路径，不含时间戳，保证重跑字节一致。

## 5. verify 检查项

返回 `{ok, checks:[{name, ok, detail}], errors, warnings, stats:{n_anomalies, anomaly_rows_checked, n_checks, n_failed_checks}}`。检查名包括：

`json_parse`、`result_is_object`、`required_keys`、`status_value`、`case_id_present`、`case_id_matches_case`、`case_json_readable`、`summary_counts`、`gaps_count`、`anomaly_ids_unique`、`anomaly_attribution_present`、`anomaly_traceability_fields`、`cause_strength_range`、`cause_sorted_desc`、`cause_target_refs`、`cause_evidence_shape`、`review_steps_executable`、`every_cause_has_step`、`next_experiments_linked`、`plan_sections`、`basis_and_risks_sections`、`confirmation_items_present`、`uncertainties_present`、`limitations_present`、`change_log_present`、`evidence_rows_resolvable`、`evidence_value_match`（仅在发现不一致时追加失败项）。

证据回读：`verify` 在 result 所在目录、其上级、case 所在目录、`--extra-dir`、`/input`、`/app/work` 中按文件名寻找异常 `source` 指向的原始文件，重读对应行并比较 `y_raw` 与文件单元格数值（相对容差 1e-6）；全部找不到时只给 warning 并跳过行级核对（`evidence_rows_resolvable` 记 skipped 通过）。

## 6. baseline 与 demo 产物

- `baseline.json`：`{schema: experiment-anomalies/baseline/v1, mode: naive_baseline, case_id, method, threshold, mean, sd, n_values, anomalies[NB-xxx: id, kind: naive_global_z, source, sheet, row, metric, sample, batch, channel, x, y_value, naive_z], summary, input_errors, note}`。朴素基线把全部序列的原始值混在一起算全局均值/标准差，超过 `naive_z_threshold` 倍即标记；不做分组、去趋势、饱和/缺测处理、归因、原因、复核步骤。
- `demo OUTDIR` 产物：`OUTDIR/inputs/{case.json, bending_readings.csv, replicates.csv}`、`OUTDIR/truth.json`、`OUTDIR/method/{result.json, report.md}`、`OUTDIR/naive/baseline.json`、`OUTDIR/demo_summary.json`。
- `demo_summary.json`：`{demo_case_id, note, inputs{rows{}, injected_anomalies, saturated_points, gaps}, method{anomaly_detection{tp, fp, fn, precision, recall, f1}, attribution{correct, total, accuracy, detail[]}, saturated_points_flagged, review_steps, executable_review_steps, cause_candidates[], top_cause, status, clusters[], flags}, naive_baseline{anomaly_detection, flagged_total, saturated_rows_flagged_as_anomalies, attribution_available, review_steps}, verify{ok, n_checks, n_failed, anomaly_rows_checked}}`。

## 7. report.md 结构

1. 数据清单；2. 趋势 / 拐点 / 平台期；3. 异常点（含数据质量排除项）；4. 原因候选（按证据强度排序；均为待验证假设）；5. 复核步骤（第二人可执行）；6. 后续实验建议；7. 实验方案要点、依据与风险、确认项；8. 数据质量标记；9. 不确定性、限制与变更记录。报告是 `result.json` 的中文可读摘要，字段以 `result.json` 为准。
