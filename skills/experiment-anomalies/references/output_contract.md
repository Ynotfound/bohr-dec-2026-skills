# 运行契约与输出格式（experiment-anomalies）

## 1. Harbor 运行环境契约

- Skill 安装目录：`/skills/weekly-skill`（即本仓库 `skills/experiment-anomalies/` 的内容）。
- 输入：`/input/case.json`（案例描述）与 `/input/task.md`（题目要求）；实际数据文件通常在 `/input/` 下，或由 `case.json` 的 `inputs`/`files`/`data` 等引用。
- 工作目录：`/app/work`（中间产物、`/app/work/extracted/` 转换后的材料、可选的 `/app/work/agent_notes.json`）。
- 最终结果：`/app/output/result.json`，必须包含题目 `output_contract` 要求的全部字段以及原始 `case_id`。
- 预算：≤ 64 次模型请求、≤ 900 秒墙钟、每次响应 ≤ 16384 token。本技能脚本离线、纯标准库、秒级完成，不额外消耗模型请求。
- 交付物限制：≤ 50 个 UTF-8 文本文件、单文件 ≤ 500KB、总计 ≤ 2MB；不含符号链接与二进制文件。
- 文档中路径使用容器内 Linux 风格（`/skills/weekly-skill`、`/input/...`、`/app/...`、`/tmp/...`）。

## 2. 命令行

### 2.1 主入口 `scripts/analyze.py`（推荐，零参数即可）

```text
python3 -B analyze.py                                   # 默认：/input/case.json -> /app/output/result.json
python3 -B analyze.py auto [--case CASE.json] [--outdir DIR] [--workdir DIR] [--extra-dir DIR ...] [--supplement FILE]
                           [--max-bytes N] [--max-report-bytes N]
python3 -B analyze.py check [RESULT.json] [--case CASE.json] [--extra-dir DIR ...]
python3 -B analyze.py help
```

| 命令 | 作用 | 输出 | 退出码 |
| --- | --- | --- | --- |
| （无参数）/ `auto` | 读 case（默认 `/input/case.json`）+ 自动发现材料 → 解析 → 分析 → 五段叙述 + 证据 + 契约回显 → 写 `OUTDIR/result.json`、`report.md`、`evidence.json` | 摘要 JSON 到 stdout | 0（即使输入缺失/损坏也写出诚实结果）；仅当结果文件都无法写出时 2 |
| `check` | 旧 `verify` 检查 + 五段内容/契约回显/证据索引/材料清单/占位符/诚实状态/未解析材料披露检查，并回读原始行 | 完整 JSON 报告到 stdout | 0 全部通过；1 有失败 |

- 默认参数：`--case` 缺省依次尝试 `/input/case.json`、`/app/work/case.json`、`/input/input.json` 等；`--outdir=/app/output`；`--workdir=/app/work`；`--extra-dir` 默认为空，但 `WORKDIR/{extracted,materials,sources,data}` 与 `WORKDIR` 本身始终被纳入材料发现；`--supplement` 缺省自动探测 `WORKDIR/agent_notes.json`、`WORKDIR/supplement.json`。
- 可从任意 cwd 运行；只读输入与 case 邻域（以及 `WORKDIR`、`/input`），只写 `OUTDIR` 与 `WORKDIR/extracted/`（仅解压 ZIP 时）。
- `auto` 永不静默失败：case 缺失/JSON 损坏/分析异常时生成骨架结果（`status=insufficient_data` 或 `partial`、`input_errors`、`five_sections` 五键齐全、`materials_inventory`、`conversion_hints`、`limitations`），仍写 `result.json`/`report.md`/`evidence.json`。

### 2.2 旧入口 `scripts/anomaly_audit.py`（保持兼容）

```text
python3 -B anomaly_audit.py inspect FILES...
python3 -B anomaly_audit.py run CASE.json OUTDIR
python3 -B anomaly_audit.py verify RESULT.json [CASE.json] [--extra-dir DIR]...
python3 -B anomaly_audit.py baseline CASE.json OUTDIR
python3 -B anomaly_audit.py demo OUTDIR
```

`run`/`verify`/`baseline`/`demo` 语义与旧版一致（`run` 只读输入与 case，只写 `OUTDIR`；`verify` 退出码 0/1；`demo` 生成虚构合成数据并跑方法 + 朴素基线 + verify）。`verify` 的异常行回读现在优先使用 `sources.read_material`（支持嵌套 JSON、XLSX、文本表格、MATLAB 等），失败再退回 `tables.read_tables`；`--extra-dir` 可指向提取目录。

## 3. case.json 结构（容忍别名与自由文本）

```json
{
  "case_id": "my-case-001",
  "title": "可选：案例标题",
  "inputs": ["data.csv", "traces.json", "workbook.xlsx", "notes.pdf"],
  "options": {"control_names": ["control", "blank"], "min_replicates": 3},
  "output_contract": {"fields": ["case_id", "status", "trends", "anomalies", "possible_causes", "review_steps", "follow_up_experiments"]}
}
```

- `case_id`：也接受 `id`、`case`、`caseId`、`case_no` 等别名；缺省时用 case 文件名（去扩展名）。
- `inputs`：字符串、字符串列表或映射；也接受 `data_files`、`files`、`data`、`paths`、`datasets`、`attachments`、`materials` 等；未声明时也会扫描 case 同目录/`/input`/`WORKDIR` 下的全部非跳过文件（`case.json`、`task.md`、`SKILL.md`、隐藏文件等被跳过）。`case.json` 自身若内联记录/表格也会被解析。相对路径按 case 文件所在目录解析。
- `task`/`task_text`/`question`/`prompt`/`description`/`notes`/`instructions` 等文本字段被收集为 `task_context.task_text`；不足时用 `/input/task.md`（或 `WORKDIR/task.md`）补足。
- `output_contract`：四种写法都支持并统一为 `required_fields[]`：JSON Schema（`properties` 与 `required` 的键都进入，`required` 在前）、字段名列表、`{name, required}` 对象列表（放在 `fields/required_fields/output_fields/outputs/required/keys/schema/items` 等键下）、或逗号/分号/换行分隔的自由文本。`task.md`/case 文本里形如 `output_contract` 的字段列表也会被识别。
- `options`：覆盖 `engine.DEFAULTS`（键名见 `SKILL.md`/`references/rules.md`）；也接受顶层 `sensor_range`、`control_names`、`min_replicates`；未知键忽略；最终生效值写入 `options_used`。

## 4. result.json 字段

### 4.1 核心引擎字段（旧版保持不变）

顶层：`schema`（`experiment-anomalies/result/v1`）、`skill`（name/version/entry）、`case_id`、`case_file`、`status`、`status_reasons`、`summary`、`data_inventory`、`column_mapping`、`unit_normalization`、`trends`、`anomalies`、`clusters`、`shared_timepoints`、`group_summaries`、`control_scopes`、`no_control_scopes`、`data_quality`、`cause_candidates`、`review_steps`、`next_experiments`、`experiment_plan`、`basis_and_risks`、`confirmation_items`、`uncertainties`、`limitations`、`change_log`、`output_contract`、`input_files_loaded`、`input_errors`、`task_context`、`options_used`、`runtime`。

- `summary`：`n_tables, n_rows, n_metrics, n_series_total, n_series_analysed, n_tab_groups, n_points_analysed, n_gaps, n_gap_reasons, n_quality_flags, n_saturated_points, n_anomalies, anomalies_by_kind, anomalies_by_severity, anomalies_by_attribution, n_clusters, n_shared_timepoints, n_cause_candidates, top_cause, trend_counts{...}, control_present, n_review_steps, n_next_experiments`。
- `trends[]`：`series_id, source, sheet, metric, base, x_column, x_kind, dims{...}, unit_original, unit_canonical, quantity, n_points, n_gaps, x_range, rows[首,末], trend{method, slope_per_x, total_change, intercept, span_x, mk_S, mk_Z, mk_p, significant, direction}, change_point{...}|{skipped, reason}, plateau[], stats{...}`。`trend.method` 在抽样计算 Mann–Kendall 时会注明 `subsampled every k of n points (max_mk_points=...)`。
- `anomalies[]`：`id (AN-xxx), series_id, source, sheet, row, rows, data_index, metric, base, sample, batch, channel, group, replicate, x, y_value（规范单位）, y_raw（原始字面量）, unit_original, unit_canonical, residual, modified_z, local_residual, local_ratio, local_ratio_unbounded, score, severity, methods[], kind（series_point / replicate_outlier / differing_replicate / group_shift / extreme_group）, attribution{...}, is_control`。
- `clusters[]`、`shared_timepoints[]`、`group_summaries[]`、`data_quality{flags[], gaps[], n_flags, n_gaps, gap_reasons}`：同旧版。
- `cause_candidates[]`（R01–R12 规则；含 `support/against/confound_risk/evidence_strength/requires_expert_confirmation`）、`review_steps[]`（RV-xx）、`next_experiments[]`（NX-xx）、`experiment_plan`、`basis_and_risks`、`confirmation_items[]`（CF-xx）、`uncertainties[]`、`limitations[]`、`change_log[]`：同旧版。
- `data_inventory[]`：引擎视角的已分析表清单；`materials_inventory[]` 则是全部输入材料（见 4.2）。

### 4.2 `analyze.py` 新增字段

- `materials_inventory[]`：`{file, kind, bytes, status(parsed|text_only|unparsed|error|extracted), tables, rows, text_chars, text_method, notes[], error?}`。`kind` 取值：`json, spreadsheet, table, text, mat, pdf, docx, notebook, image, archive, legacy_spreadsheet, binary_or_unknown, large, unknown`。ZIP 压缩包以 `status=extracted` 记录，内部文件另列条目。
- `text_sources_summary[]`：`{file, kind, chars, method}`。
- `document_evidence[]`：`{id: DOC-xx, source, line, excerpt, matched_terms[]}`，来自文本/PDF/DOCX/说明文件的带行号摘录。
- `conversion_hints[]`：`{file, issue, action, target}`，未解析材料（图片、旧版表格、不可读 MAT/DOCX/PDF/二进制）的工具转换建议，`target` 固定为 `/app/work/extracted/`。
- `task_context`：补充 `task_md_file, task_md_chars, task_text, task_text_chars, task_text_source, task_md_excerpt, referenced_files, declared_contract_source, declared_contract_fields, materials_inventory_files`（原有的 `case_file/title` 保留）。
- `evidence[]`：证据索引 `EV-0001...`，`kind` ∈ `anomaly_row | trend | cause | data_quality_gap | data_quality_flag | document_excerpt | agent_claim | agent_evidence | factor_comparison | metadata_link`，带 `source/sheet/row/metric` 或 `file/line` 与摘录；`factor_comparison` 另带 `factor_id/dimension/levels/design/verdict/median_diff/sign_test_p`，`metadata_link` 另带 `method/n_linked/fields_added/caveat`；`evidence_summary{n_evidence, by_kind}`。
- `result_trends[]` / `result_anomalies[]` / `cause_narrative[]`：由真实统计数字生成的中文叙述条目（带 `EV-xxxx` 引用）。
- `five_sections`：固定五键对象 `{"结果趋势": [...], "异常点": [...], "可能原因": [...], "复核步骤": [...], "后续实验建议": [...]}`，每键至少 1 条非空字符串；没有数据时也给出诚实的说明条目。
- `agent_claims[]`（仅当 supplement 提供 claims）：`{id, claim, sources[{file, exists_in_inventory}], agent_authored: true, status: needs_review, all_sources_found}`。
- `agent_synthesis`（仅当提供 supplement）：`{source, provided, keys, applied, status_rule, content, notes?}`。
- `output_contract`：`{present, source, required_fields[], fields_present{req: source_field}, filled_fields{req: generic_fallback?}, missing_fields[], notes[]}`。`fields_present[req]` 可能是同名顶层字段、别名目标字段名、或 `five_sections(summary+evidence fallback)`；未知字段回退对象包含 `note/summary/five_sections/evidence_ids/factor_highlights/result_trends/result_anomalies/cause_candidates/annotation_linked_series`。`missing_fields` 始终为空（每个声明字段都会给出对应输出）。
- 顶层别名副本（`setdefault`）：`possible_causes = cause_candidates`、`follow_up_experiments = next_experiments`、`change_records = change_log`、`sources = evidence`、`factor_comparison = factor_analysis`、`annotation = annotation_links`（若契约已声明同名键则使用契约回显的值）。
- `options_used`：包含自适应性能收紧后的最终值（`max_change_points`、`max_mk_points`、`max_slope_points` 等）；触发条件：`cp_cost = Σ 指标数 × n³/4`，`>1.5e6` 时 `max_change_points≤12, max_slope_points≤150`，`>6e6` 时 `≤8`，`>25e6` 时 `≤6`；`est_points>5e4` 时 `max_mk_points≤250`，`>1.5e5` 时 `≤150` 且 `max_slope_points≤80`。
- `runtime`：`{python, dependencies, deterministic: true}`。
- `output_budget`（v4）：`{result_budget_bytes, report_budget_bytes, evidence_budget_bytes, result_bytes, truncated, steps[], omitted{...}, alias_compactions[], note}`；`result_bytes` 为写出前按 `indent=2` 计算的 `json.dumps` 字节数；`steps` 记录触发的压缩阶段（`evidence/trends/factor/inventory/quality/causes/anomalies/narratives/strings/nuclear*`）；`omitted` 记录被截断列表的原始数量与省略数；`truncated=true` 时 `limitations` 追加预算说明、`uncertainties` 追加 `{topic: "output_truncation"}`，`change_log` 记录 `step: "budget"`。

## 5. `check` 与 `verify` 检查项

- 旧 `verify` 检查全部保留：`json_parse`、`result_is_object`、`required_keys`、`status_value`、`case_id_present`、`case_id_matches_case`、`case_json_readable`、`summary_counts`、`gaps_count`、`anomaly_ids_unique`、`anomaly_attribution_present`、`anomaly_traceability_fields`、`cause_strength_range`、`cause_sorted_desc`、`cause_target_refs`、`cause_evidence_shape`、`review_steps_executable`、`every_cause_has_step`、`next_experiments_linked`、`plan_sections`、`basis_and_risks_sections`、`confirmation_items_present`、`uncertainties_present`、`limitations_present`、`change_log_present`、`evidence_rows_resolvable`、`evidence_value_match`（仅不一致时追加失败项）。
- `check` 追加：`result_file_exists`、`output_contract_fields_present`、`output_contract_echo_present`、`five_sections_present`、`result_trends_present`、`result_anomalies_present`、`evidence_index_present`、`materials_inventory_present`、`no_placeholder_markers`、`honest_empty_status`（0 点分析时必须为 `partial/insufficient_data`）、`unparsed_materials_disclosed`（有未解析材料时必须在 `conversion_hints` 或 `limitations/uncertainties` 披露）。`agent_claims` 中引用了清单外来源时写入 `warnings`。v4 另加 `output_within_budget`：`result.json` 实际字节数必须 ≤ `output_budget.result_budget_bytes`（旧结果无 `output_budget` 时视为通过）；`stats` 增加 `truncated` 与 `omitted_keys`。
- 证据回读：在 result 目录、其上级、case 目录、`--extra-dir`、`/input`、`/app/work` 中按文件名查找异常 `source`（先按给定相对路径，再按 basename 递归查找，跳过 `output` 目录）；用 `sources.read_material` 重读该文件得表格，按 `(source, sheet)` 定位，找不到 sheet 时退回该文件第一张表；逐行比较 `y_raw` 与原始单元格解析值（相对容差 1e-6）。全部找不到时记 warning 并跳过行级核对（`evidence_rows_resolvable` 记 skipped 通过）。

## 6. 与旧版相同的 demo / baseline 产物

- `baseline.json`、`demo OUTDIR` 各产物与 `demo_summary.json` 字段保持不变（见旧版说明），由 `anomaly_audit.py` 提供。
- `analyze.py` 的 `auto` 产物：`OUTDIR/result.json`、`OUTDIR/report.md`（第 1–9 节为旧报告结构 + 第 10 节输入材料与解析状态 + 第 11 节文档证据摘录 + 第 12 节五段结论 + 第 13 节 Agent 补充结论 + 第 14 节复现与校验 + 第 15 节因子/设计对比摘要）、`OUTDIR/evidence.json`（`{case_id, n_evidence, evidence[]}`）。

## 7. 可选补充文件 agent_notes.json

```json
{
  "five_sections": {"可能原因": ["..."], "复核步骤": ["..."]},
  "claims": [{"id": "CLM-01", "claim": "...", "sources": ["data.csv", {"file": "notes.pdf", "page": 2}]}],
  "uncertainties": ["..."],
  "confirmation_items": ["..."],
  "status": "partial",
  "status_reason": "...",
  "notes": ["给报告读者的说明"]
}
```

- `five_sections`/`sections`：键可用中文五段名或英文关键词（trend/anomal/cause/review/next/follow），条目前置合并进自动五段。
- `claims`：逐条记录为 `agent_claims` 并追加 `agent_claim` 证据；`sources` 相对 `/input`、`/app/work/extracted`、`/app/work` 或与材料清单标签比对。
- `uncertainties`/`confirmation_items`：合并并加 `agent_authored: true`。
- 覆盖字段：`trends, anomalies, cause_candidates/possible_causes, review_steps, next_experiments/follow_up_experiments, experiment_plan, basis_and_risks, clusters, group_summaries, data_quality, result_trends, result_anomalies, cause_narrative`；其它未知键原样并入顶层。
- `status` 只能更严格；合并动作写入 `agent_synthesis` 与 `change_log`（`step: supplement`），不会伪装成自动规则结果。

## 8. v3 新增字段：因子对比、注释链接与契约回填

### 8.1 `factor_analysis`（顶层别名 `factor_comparison`）

- `n_factors`：参与比较的因子维度数；`n_comparisons`：全部比较数；`n_notable`：非 `no_detectable_difference` 的比较数；`levels`：全部水平标签；`verdict_counts`：`{level_difference, block_specific_outlier, no_detectable_difference}` 计数；`uncertainties[]`：比较相关不确定性。
- `comparisons[]` / `comparisons_notable[]`：每条 `FC-xx` 含 `id, dimension, levels[a, b], design, source, sheet, metric, metric_scope, x_column, n_blocks/n_pairs, mean_diff, median_diff, diff_min, diff_max, wins{a, b, ties}, sign_test_p, verdict, block_diffs[], outlier_blocks[{x, diff, modified_z, rows_a, rows_b}]`。`design` ∈ `shared_x_blocks | cross_source_shared_x | wide_columns_shared_x | metric_columns_shared_x | paired_blocks_categorical`；`verdict` ∈ `level_difference | block_specific_outlier | no_detectable_difference`。
- `summary` 同步增加 `n_factors`、`n_factor_comparisons`、`n_factor_notable`；`change_log` 增加 `factors` 步骤。

### 8.2 `annotation_links`（顶层别名 `annotation`）

- `{n_metadata_tables, metadata_tables[], links[], notes[], n_linked}`；每条链接 `{metadata_table, metadata_sheet, method, n_metadata_rows, n_linked, target_sources, fields_added, caveat}`，`method` ∈ `dim-id | numeric-suffix | row-order | index-suffix | id-in-label`。
- `data_inventory[]` 的注释表条目增加 `annotation: true`、`annotation_reason` 与说明；`summary` 增加 `n_annotation_tables`、`n_metadata_linked`；`column_mapping` 排除注释表并记录 `annotation/annotation_reason`。
- 证据：`kind = metadata_link`（`source` 指向注释表、`fields_added`、`n_linked`、`caveat` 摘录）；`uncertainties` 追加链接方法与核对提示。

### 8.3 `evidence[]` 新类型

- `factor_comparison`：`id (EV-xxxx)`、`kind`、`factor_id (FC-xx)`、`dimension`、`levels`、`design`、`source`、`sheet`、`row: null`、`metric`、`n_blocks`、`median_diff`、`sign_test_p`、`verdict`、`excerpt`（含离群块 x 与行号）。
- `metadata_link`：`id`、`kind`、`source`（注释表文件）、`sheet`（注释表工作表）、`method`、`n_linked`、`fields_added`、`excerpt`（含 caveat）。
- `evidence_summary.by_kind` 同步统计；`check` 不要求这两类证据逐行回读（它们不带数值行级 `y_raw`）。

### 8.4 `output_contract` 回填（任意形态契约）

- 支持四种契约写法并统一为 `required_fields[]`：
  1. JSON Schema：`{type, required[], properties{...}}`（`required` 与 `properties` 的键都进入 `required_fields`，且 `required` 在前）；
  2. 字段名列表：`["case_id", "trends", ...]`；
  3. `{name, required}` 列表：`[{"name": "case_id", "required": true}, ...]` 或 `{"fields"/"required_fields"/"output_fields"/"outputs": [...]}`；
  4. 自由文本字符串：逗号/中文逗号/分号/换行/顿号分隔，自动拆出英文标识符与中文词。
- 别名映射（归一化后仍不命中时）：`case_id`（含 `case_no/input_id/案例编号/任务编号/输入标识/任务标识`）、`status`（`运行状态/状态`）、`execution_status`、`summary`、`trends`、`anomalies`、`possible_causes → cause_candidates`、`review_steps`、`follow_up_experiments / next_steps / recommendations → next_experiments`、`risks_and_basis → basis_and_risks`、`五段/主结果/final_answer → five_sections`、`实验方案/experimental_plan/study_design/experimental_design → experiment_plan`、`factor/factor_comparison/因子对比/对比分析/对比结果/anova → factor_analysis`、`factor_comparisons → factor_analysis.comparisons`、`annotation/metadata/元数据/注释表/协变量 → annotation_links`、`材料/文件清单 → materials_inventory`、`数据清单 → data_inventory`、`数据质量/缺失 → data_quality`、`effort_note` 等走通用回退。
- 未知字段通用回退对象包含：`note`、`summary`、`five_sections`、`evidence_ids`、`factor_highlights`（最多 8 条）、`result_trends`（最多 12 条）、`result_anomalies`（最多 12 条）、`cause_candidates`（最多 8 条精简）、`annotation_linked_series`；`filled_fields[field] = "generic_fallback"`。
- `missing_fields` 始终为空（每个声明字段都有对应输出）；`fields_present[req]` 记录实际命中的顶层字段名或别名目标名。

## 9. v4 输出预算（确定性压缩）

大案例原样输出可达数 MB（197 条曲线样例在 v3 曾为 4.4 MB），会超出下游评审输入上限；`scripts/budget.py` 在 `finalize_result` 之后、写文件之前执行确定性压缩（无时间戳/随机数，同输入重跑字节一致），预算与记录均写入结果：

| 产物 | 默认上限 | 调整方式 | 超限行为 |
| --- | --- | --- | --- |
| `result.json` | 120,000 字节（`MAX_RESULT_BYTES`） | `--max-bytes N` / `apply_output_budget(result, max_bytes=...)` | 分阶段裁剪明细列表 → 最多 4 级整体压缩 `nuclear`/`nuclear2..4`；`summary` 计数随输出列表重新同步 |
| `report.md` | 70,000 字节（`MAX_REPORT_BYTES`） | `--max-report-bytes N` | 按 UTF-8 字符边界截断并附加“报告超过输出预算”说明 |
| `evidence.json` | 40,000 字节（`MAX_EVIDENCE_BYTES`） | `evidence_payload(result, max_bytes=...)` | 逐条保留直到超限，记录 `truncated`、`note` 与保留数 |
| stdout 摘要 | ~1–2 KB | 固定 | `auto` 只打印摘要 JSON（`output_budget{result_bytes, result_budget_bytes, truncated, omitted, report_bytes, evidence_bytes}`），不打印完整结果 |

压缩顺序（仅在 `json_bytes(result) > max_bytes - 1200` 时启动；先无条件做别名去重）：

1. **别名去重**（`_pre_slim`）：`sources == evidence` → 证据索引（前 40 条 `id/kind/source/row/metric`）；`factor_comparison == factor_analysis` → `{alias_of, n_factors, n_comparisons, n_notable, verdict_counts, comparisons_notable(≤6 条精简), levels(≤6)}`；`factor_comparisons == factor_analysis.comparisons` → 前 12 条精简投影；`task_context.task_text`→3000 字符、`task_md_excerpt`→1200 字符、`document_evidence[].excerpt`→240 字符；其他与规范字段完全重复且 >1200 字符的顶层副本 → `{alias_of, note, content_preview}`。
2. **分阶段裁剪**（每阶段后 `_resync`，达标即停）：`evidence`≤30（按 `anomaly_row/factor_comparison/metadata_link/cause/agent_claim/trend` 优先级取舍，写 `evidence_summary.original_n_evidence`）；`trends` 8 条明细 + 24 条精简 + 其余聚合到 `trends_group_summary`；`factor_analysis` 比较 10 / notable 6 / 水平 8（`truncated` 记录原始数，`n_comparisons/n_notable/verdict_counts` 仍覆盖全体）；`annotation_links` 6；`column_mapping` 8、`data_inventory` 16、`materials_inventory` 24、`text_sources_summary` 16、`document_evidence` 10、`group_summaries` 12、`conversion_hints` 8、`no_control_scopes` 6、`unit_normalization.conversions` 16；`data_quality.flags` 16、`gaps` 12、`clusters`/`shared_timepoints`/`control_scopes` 各 6；`cause_candidates` 8、`review_steps` 12（优先每原因保留一条）、`next_experiments` 6；`anomalies` 12（保留 `attribution.label/dimension/value/cluster_size/share`、`source/row/metric` 等）；`five_sections` 每段 8 行×360 字符、`result_trends/result_anomalies` 8、`cause_narrative` 6、`limitations/uncertainties/confirmation_items` 10、`change_log` 12；全文字符串≤320、列表≤30。
3. **整体压缩**（`nuclear`，最多 4 级逐级收紧）：恒等字段（`schema/skill/case_id/status/summary/output_contract/options_used/runtime/warnings` 等）原样保留，列表按级别降为 8/5/3/2（趋势 4/2/1/1），字符串 140/110/90/70 字符；`cause_candidates`/`review_steps`/`next_experiments` 用精简投影并补齐必需形状（`support/against/confound_risk/requires_expert_confirmation`、`targets{files,rows,fields}`、`instruction/pass_criterion/fail_action`），`experiment_plan` 与 `basis_and_risks` 缺失的必需小节约以占位说明补齐；异常始终保留 `attribution.label`（压缩丢失时从原始副本恢复）与 `source/row/metric`。
4. **不变式维护**（`_resync`）：`summary.n_anomalies/n_clusters/n_cause_candidates/n_review_steps/n_next_experiments` = 实际输出列表长度；`cause.target_anomalies` 只保留仍输出的异常 id；保留的 `review_steps` 若 `cause_id` 已被裁剪则置 `null`，每个保留原因至少有一条复核步骤（缺失时补 `RS-AUTO-<cid>`）；`possible_causes = cause_candidates`、`follow_up_experiments = next_experiments`、`change_records = change_log` 保持完全一致。

## 10. v5 新增：宽表/轨迹数据形态、整曲线同侪筛查与叙述修正

### 10.1 列角色与宽表/轨迹解析（与 `references/rules.md` 1.1/1.2 对应）

- `tables.column_profile` 追加 `all_integer`、`n_distinct`（上限 513，513 表示“取值很多”）、`monotonic_up`、`monotonic_down`（哨兵值不计入）；`detect_roles` 按数据形态复核：共享主名的数值列（`trace_001..`）改判指标、非整数/非 ID 的数值维度列改判指标、无 time 列时严格单调的轴列作为共享 x 轴（仅当不存在 `sample/batch/channel/group/replicate` 任一维度列时；有维度列时不会把首个严格单调指标列误选为 x 轴）；所有数值指标都进入 `metrics`，不再因列名被丢进 `other_columns`。
- `sources.deep_json_tables` 新增曲线/轨迹展平：轴数组 + 字典曲线（`{x:[...], traces:{t1:[...]}}`）、含等长数值数组的记录字典（`{C1:{sample, batch, x, y}}`）、含等长数值数组的记录列表（`[{name, estimator, split, x, y}]`）分别合并为单个宽表或“元数据 + x + 指标”长表（`*_column` 标签键不入数据列）。

### 10.2 `series_outliers`（顶层字段，v5 新增）

| 字段 | 说明 |
| --- | --- |
| `kind` | 固定 `series_peer`（整曲线同侪离群，不是单点异常，不计入 `anomalies`） |
| `peer_group` | `文件/主名` 或 `文件/工作表/主名`（同组曲线数 `n_peers` ≥8） |
| `source / sheet / baseline / x_column` | 数据来源与指标主名（`trace_001`→`trace`）、共享 x 列 |
| `series_id / metric / dims / n_points` | 被标记曲线的 `trends` 定位信息 |
| `features` | `peak_y`、`peak_x`、`peak_row`（峰值所在物理行，可直接回读）、`median_y`、`slope_per_x` |
| `flags[]` | `{feature, value, peer_median, peer_mad, modified_z, rel_gap}`；`modified_z` 为留一法修正 z（`MAD=0` 时 `null` 并附 `note`）；`rel_gap=|value-peer_median|/max(|value|,|peer_median|)`；`MAD>0` 需同时 `|z|≥4` 且 `rel_gap≥0.10`，`MAD=0` 需 `rel_gap>0.05` |
| `n_flags / severity / note` | 命中特征数；最大 |z|≥8 为 `high` 否则 `medium`；`note` 声明“只作复核线索、不判错” |

- `summary` 增加 `n_series_outlier_groups`、`n_series_outliers`；`change_log` 增加 `step="peer_screen"`；存在筛查组时 `limitations` 追加边界说明；有标记时 `uncertainties` 追加 `{topic: "series_peer_outliers", level: "low"}`。
- `five_sections["异常点"]` 在单点异常之后增加「整曲线同侪离群」段（`series_id`、指标、`peer_group`、峰值行、命中特征值/同侪中位/修正 z）；`five_sections["复核步骤"]` 末尾追加同侪离群曲线复核条目（回读 `features.peak_row` 及相邻点）。
- 预算：`series_outliers` 属规范字段（`_CANONICAL_KEYS`），`_stage_quality` 阶段上限 8 条（超出记 `output_budget.omitted.series_outliers_omitted`），`nuclear` 各级按 `list_caps` 收紧（默认 6 条）；`_resync` 同步 `summary.n_series_outliers` 为实际输出条数。
- stdout 摘要新增 `n_series_outliers`。

### 10.3 叙述修正

- 显著拐点：改为「显著拐点位于 x=…（行 a→b）：两段稳健直线在断点处的外推差 jump（z=…，Bonferroni 校正 p=…），左右中位数 L→R（中位数差 R−L）」，明确 `jump` 是两段拟合直线在切分点的外推差，`left/right median` 与 `shift` 是水平差，二者不可混用。
- 复核步骤叙述的 `targets.rows`：`[文件, 工作表, 行号]` 三元组渲染为 `文件/工作表 第 n 行`（不再输出原始列表）。

## 11. v6 稳健性修正：噪声地板与轴列守卫

- **残差噪声地板**（`engine.analyze_series`）：`tol = max(1e-12, 1e-9×(y 最大值−最小值))`；`sigma = 1.4826×MAD(resid) ≤ tol` 时按零噪声处理：`stats.scale_zero=true`，`sigma_eff = robust_sigma(clean_res)`，若仍 `≤ tol` 则 `stats.sigma_eff=0`（不再退回 `robust_sigma(ys)` 放大）；modified z 仅在 `1.4826×mad_res > tol` 时启用，`sigma_eff=0` 时仅保留留一局部偏离通道（真实跳点仍可检出）。确定性/解析生成列（如线性 SD、四舍五入值）不再产生虚假异常点或显著拐点。
- **拐点最小外推差**（`engine.change_point_test`）：`|jump| ≤ max(1e-12, 1e-6×(y 最大值−最小值))` 直接记 `z=0, p_raw=1`，不参与显著性（`summary.trend_counts.significant_change_points` 只统计真实台阶/拐点）。
- **组内重复 MAD 地板**（`engine.analyze_tabular`）：仅当 `1.4826×MAD > tol` 才按 modified z 判 `replicate_outlier`，否则走 `differing_replicate` 低置信提示。
- **轴列守卫**（`tables.detect_roles` 第 4 步）：严格单调指标列仅在没有 time 列且不存在任何维度列（`sample/batch/channel/group/replicate`）时才可作共享 x 轴；`Sample, trace_001..197` 这类表保留 `sample` 维度与全部 trace 指标，不再把首个 trace 列误作时间轴（`roles.time=null`）。
- 文档同步：`SKILL.md` 第 2/4 步、`references/rules.md` 1.1/3/4 节同步上述规则；单测新增 `NoiseFloorAndRoleGuardV6Tests`（线性确定性 SD/Mean 不误报 + 零噪声直线单点跳点仍检出；`Sample + trace_*` 不被劫持为轴）。

