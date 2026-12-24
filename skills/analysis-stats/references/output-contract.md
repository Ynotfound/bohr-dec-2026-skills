# 输出契约与 result.json 说明

运行时输入为 `/input/case.json` 与 `/input/task.md`；Skill 安装在 `/skills/weekly-skill`；工作目录 `/app/work`；最终交付 `/app/output/result.json`（图表在 `/app/output/charts/*.svg`）。先读实际文件，再运行脚本；案例标签不能代替文件内容。

## 1. 推荐命令

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/analyze.py" inspect --case /input/case.json --task /input/task.md --input /input
python3 -B "$S/scripts/analyze.py" plan    --case /input/case.json --task /input/task.md --input /input
python3 -B "$S/scripts/analyze.py" run     --case /input/case.json --task /input/task.md --input /input \
        --work /app/work --out /app/output/result.json
python3 -B "$S/scripts/verify_result.py" --result /app/output/result.json --case /input/case.json --task /input/task.md --crosscheck
# 可选：同数据 naive vs skill 对照（写出独立的 baseline_contrast.json，不修改 result.json）
python3 -B "$S/scripts/contrast.py" --case /input/case.json --task /input/task.md --input /input --work /app/work --out /app/work/baseline_contrast.json
```

- `run` 先写 `/app/output/result.json`（out 的父目录即输出目录），再打印 `[run] contract: mapped=… unmapped=…` 与中文摘要；同一输入与同一脚本 sha256 下结果逐字节可复现（Bootstrap 固定种子 20261224，无时间戳）。
- `verify_result.py` 可加 `--crosscheck`（由 `cleaned_data` 重新计算各检验/效应量/区间并比对）与 `--rerun`（重跑管线逐节比对，含 `artifacts` 与 `self_check`）；结构检查会校验 `self_check` 计数/标志一致性，图表检查会核对 `artifacts.charts` 的 bytes/sha256 与磁盘文件；退出码 0 表示全部通过。`--json` 输出机器可读明细。
- `contrast.py` 在同一份输入上并排对比 naive 捷径模拟（缺失/非数值补 0、保留重复、忽略单位与 SQLite 声明类型、一律 Student t/Pearson、无前提检验/效应量/区间/校正/图表/自检）与本管线：输出 `comparison` 12 个维度、`summary.naive`/`summary.skill` 计数、`analysis_pairs` 逐分析对照；naive 端是脚本模拟，不是官方基线 Agent 的原始输出。

## 2. case.json 的读取方式

- `case_id`：取 `case_id`，缺失取 `id`，再缺省为 `unknown`，原样写回 `result.case_id`。
- 任务文本：`--task` 文件（默认 case.json 同目录 task.md）加 case 中 `task/task_md/brief/instruction/instructions/prompt/question/questions/description/notes` 的字符串或列表；用于关键词意图识别与列名提及。
- 数据定位：在 `data/file/dataset/source/database/db/sqlite/table/resource/path/input/material/attach` 等键下递归查找以 `.csv .tsv .txt .data .dat .json .db .sqlite .sqlite3 .db3` 结尾的字符串或 `{"@file": "…"}`（相对路径按 case.json 目录与 `--input` 目录解析）；若未找到则扫描 `--input` 目录（排除 case.json）；键下直接是记录数组或 `{columns, rows}` 时作为 inline 表。
- 最多 4 张表纳入分析；每个输入文件的名称、字节数、sha256、表数记录在 `inputs.files` 与 `sources`。

## 3. result.json 顶层结构（`schema: "statreport/1.0"`）

| 字段 | 内容 |
| --- | --- |
| `schema` / `skill` | `statreport/1.0`；`{name:"analysis-stats", version}` |
| `case_id` / `status` | 原案例标识；`ok` 或 `partial`（有步骤失败或契约字段未自动映射） |
| `environment` | Python 版本、仅标准库、alpha、随机种子、bootstrap 次数、确定性标记 |
| `inputs` | case/task 路径与 sha256、文件清单（含 sha256/bytes）、case 键、任务摘录、提及列名、识别到的意图 |
| `data` / `dictionary` | 每表行列数、列角色、单位、缺失、n_distinct；`dictionary` 给 role 与 effective_role |
| `accounting` | 每表与合计：`n_rows_input`、`n_exact_duplicates_removed`、`n_rows_analyzed` 及恒等式 |
| `cleaning` / `missing_report` / `duplicates_report` / `outliers_report` | 清洗台账（规则、缺失记号、重复明细、离群值行号、哨兵值、常量列、单位账、数据库字段账） |
| `cleaned_data` | `[{table, columns, records, row_note}]`；每条记录含 `_row` 原始行号，缺失为 null，数值为换算后数字 |
| `descriptive_stats` | 每表 `numeric`（variable、unit、n、n_missing、missing_pct、mean、sd、se、ci_95_mean、median、q1、q3、iqr、min、max、range、cv、skewness、kurtosis_excess、trimmed_mean_10、outliers_1.5iqr、outliers_3iqr、definition_zh）与 `categorical`（variable、n、n_missing、n_levels、frequencies、definition_zh） |
| `analyses` | 全部推断分析条目（详见下节），是 `hypothesis_tests/effect_sizes/confidence_intervals/assumptions` 的完整来源 |
| `hypothesis_tests` / `effect_sizes` / `confidence_intervals` / `assumptions` | 由 `analyses` 派生的汇总视图，按分析 id 对应 |
| `method_selection` | 按分析 id 的顶层汇总：`by_analysis[id] = {type, primary_method, method_selection, model_formula}` 与 `rule` 说明；与各分析 `method_selection` 一致，便于按顶层字段核对方法选择依据 |
| `multiple_comparisons` | 每个检验族的成员、原始 p、`p_holm`、`p_bh`、`reject_holm_0.05`；主校正 Holm，次校正 BH |
| `database_fields` | SQLite 表的声明类型 vs 实际 typeof、status、numeric_as_text_total、DDL；无数据库时为说明文字 |
| `charts` / `chart_plan` / `chart_selection` | 已生成 SVG 清单（file 形如 `charts/01_group_compare_A01.svg`、`charts/07_regression_residual_A37.svg`，含 purpose/chart_type/reason/alternatives/analysis_id）、规划全量（含 generated 标志与失败原因）、选图规则表 |
| `interpretation_zh` | `summary`、`findings`（逐分析中文结论）、`ci_meaning`（置信区间含义）、`statistical_vs_practical`（统计显著 vs 实际意义）、`caveats`、`manual_review` |
| `manual_review` / `anomalies` / `limitations` / `uncertainty` | 需人工确认清单；缺失/离群/失败步骤/无法解释项；方法适用边界；不确定性来源 |
| `code` | 入口命令、各脚本字节数与 sha256、种子、bootstrap 次数、复算说明 |
| `sources` / `provenance` / `change_log` / `data_quality` | 输入来源及哈希、管线版本与输入哈希、变更记录、质量检查清单与告警 |
| `artifacts` | 产物清单：`result_file`、`charts[*]`（file/bytes/sha256/purpose/chart_type，与 `charts` 顺序一致）、`scripts`（各脚本 bytes/sha256）、`n_files`、`note`；只写相对路径与校验和，保证 `--rerun` 字节级一致 |
| `self_check` | 自检：`n_checks`、`n_passed`、`all_passed`、`checks[{check, pass, detail}]`、`full_verification`——每张表一条行数恒等式，另有方法选择理由、回归诊断、效应量、置信区间、SVG 落盘、契约映射与降级、确定性、缺失不插补共 8 项（单表案例合计 9 项） |
| `output_contract` | 契约回填台账（见下节） |

## 4. analyses 条目类型

- `group_comparison`（factor × 数值 outcome；2 组 Student t / Welch t / Mann-Whitney U；≥3 组单因素 ANOVA / Welch ANOVA / Kruskal-Wallis）：`assumptions`（逐组正态性 Shapiro-Wilk 或 n>5000 Dagostino K2、Levene 中位数版、标准差比）、`method_selection`（primary 与中文理由）、`primary`（method、statistic、p_value、significant，含 Holm/BH 校正 p）、`secondary`（其余方法对照）、`effect_size`（2 组：Hedges g / Cohen d 及 noncentral-t CI；秩方法：rank_biserial_r、Hodges-Lehmann 位移；多组：eta²/omega²/epsilon² 及 `ci_95` 百分位 Bootstrap CI、`ci_for`、`ci_method`、`bootstrap_reps`）、`ci`（均值差 Welch/Student/Bootstrap 区间、g 的 CI、HL 位移等）、`group_summary`、`posthoc`（≥3 组时两两 Welch t 或 Mann-Whitney + Holm/BH 校正；每对附 `hedges_g`、`hedges_g_ci_95`（非中心 t）、`hedges_g_magnitude`、`effect_ci_method`、`n_pair` 与均值差 CI）、`sensitivity`、`caveats`、`interpretation_zh`。
- `correlation`：正态则 Pearson（Fisher z CI）为主，否则 Spearman 为主；附 Pearson/Spearman/Kendall tau-b 对照、r²、magnitude、OLS 斜率截距、caveats。
- `regression`：OLS，系数/SE/t/p/95% CI/标准化 beta/VIF、R²、校正 R²、F、Cohen f²、残差正态性、异方差代理（|残差| vs 拟合值的 Spearman）、>3SD 残差计数与 caveats；回归成功后另外生成残差 vs 拟合值散点图（`chart_type="residual_vs_fitted"`、`purpose="regression_residual"`），用于直观查看异方差、非线性与强影响点。
- `paired_comparison`：pre/post 列自动配对；差值正态或 n≥30 用配对 t，否则 Wilcoxon 符号秩；dz 及 CI、差值均值 t 法/Bootstrap 区间、零差值剔除数。
- `categorical_association`：R×C 列联表 Pearson 卡方；2×2 且 n≥40 且最小期望≥5 用 Yates 卡方；2×2 且最小期望<5 或 n<40 用 Fisher 精确检验（OR、Haldane OR、CI）；Cramér's V 与偏倚校正 V、行比例。
- `proportion_test`：二分类 0/1 变量的比例、Wilson 与 Clopper-Pearson 区间、对 p0 的双侧二项精确检验（p0 默认 0.5，可从任务文本 `p0 = 60%` 模式读取）、Cohen h。

## 5. output_contract 回填规则（contract_fill.py）

- 识别的契约键：`output_contract`、`output_fields`、`required_output`、`deliverables`、`output_schema`、`result_contract`、`required_fields`、`outputs`、`output_requirements`、`required_output_fields`、`result_schema`（或 `contract`）。字段清单支持字符串列表、`{name|field|key|id: …}` 对象列表或单个对象、以及容器键嵌套（`fields|required|required_fields|properties|outputs|must_include|must_include_fields|items|field_list|…`）；`optional / optional_fields / recommended / hints / description / note / type / format` 等键本身不算字段，其列表内容也不计入必填清单。此外还支持：`output_contract` 直接是字符串（按逗号/分号/换行与中文标点拆成字段清单，清理列表序号、引号、括号注释与行内 `前缀：字段` / `字段: 说明` 解释后再过滤不像字段名的词元与纯说明句）；按文件名分组的容器 `{"result.json": {"required_fields": [...]}, "report.md": [...]}`（键含文件后缀或 `/` 时下钻其值）；契约节点嵌在 case 其他键下（递归深度 ≤3，跳过 `data/tables/columns/inputs/files/resources/data_files/datasets/metadata/task/question(s)` 等数据与元信息键）。
- v4 契约解析强化：容器键还支持 `deliverables|deliverable|required_deliverables|output_deliverables`（`{"deliverables": ["cleaned_data", "charts", {"name": "method_selection", "required": true}]}` 解析出 3 个字段；对象列表带 `required_fields` 或文件名键时递归下钻）；字符串清单同时按中文标点（`，；、。`）拆分并去掉列表序号、引号与结尾冒号；`_keep_field` 过滤文件名/路径（含 `.json/.md/.txt/.csv/.tsv/.svg/.py/.db` 以及 `.pdf/.png/.jpg/.xlsx/.docx/.pptx/.jsonl/.zip/.parquet/.tex/.html` 等后缀或 `/`）、含冒号/句号/分号的说明句、含停用词（含单词）的短语与中文指令短语（如“必须包含/以下字段”）。
- v5 契约文本解析容错（别名与输出小节不变）：纯文本契约里 `前缀：字段`（如 `必须包含：case_id`）与 `字段: 说明`（如 `case_id: unique identifier`、`status: ok/partial`）只取字段名，`字段（括号说明）` 去掉括号注释；对象列表条目带 `name|field|key` 且无 `id` 时既保留父字段名又下钻其 `fields|required_fields` 子字段（`{"name": "cleaning", "fields": ["missing", "duplicates"]}` → `cleaning, missing, duplicates`；文件条目 `{"name": "result.json", ...}` 与带 `id` 的条目只下钻不保留标题，`id` 键本身不计入字段）；文件名过滤扩展到 `.pdf/.png/.jpg/.xlsx/.docx/.pptx/.jsonl/.zip` 等。
- 字段名归一：小写、空白与 `-/ .` 转下划线、去其余符号；先查别名表，未命中再按关键词规则（descript*/summary_stat*/missing/duplicate/outlier/assumption/interpret/summar/conclusion/hypothesis/inferential/effect/confidence/chart/code/database/quality/manual/change…）映射到规范小节，规则命中也必须在 result 里存在对应小节。常见别名：
  - `cleaned_data / cleaned_table / clean_data / cleaned_records / 清洗表 → cleaned_data`
  - `cleaning_log / cleaning_report / data_cleaning → cleaning`
  - `missing_values / missing_report / missing_data → missing_report`；`duplicates / duplicate_records / duplicate_rows → duplicates_report`；`outliers / outlier_report / outliers_detected → outliers_report`
  - `assumption_checks / assumption_tests / normality_tests → assumptions`
  - `inference / inferential_stats / statistical_tests / test_results / 假设检验 → hypothesis_tests`
  - `effect_size(s) / 效应量 → effect_sizes`；`ci / confidence_interval(s) / 置信区间 → confidence_intervals`
  - `interpretation / conclusion(s) / summary / 结果解读 → interpretation_zh`
  - `figures / visualizations / plots → charts`；`chart_choice / chart_choice(s) / 图表选择 → chart_selection`
  - `code_execution / code_log / scripts / reproduce / 代码 → code`
  - `db_fields / database_field_check / sql_results / queries / 数据库字段 → database_fields`
  - `quality_checks / quality_evidence → data_quality`；`inputs / input_files / raw_inputs → inputs`（指向 result 自己的 `inputs` 小节，便于核对文件 sha256；`data_sources / source → sources`）
  - `results / main_results / analysis_results → analyses`；`multiple_testing / p_adjustment / multiplicity → multiple_comparisons`；`exceptions / anomaly_notes → anomalies`；`needs_manual_review / human_review → manual_review`；`runtime / versions → environment`；`changes → change_log`
  - `case_id / id → case_id`；`status / run_status → status`；`provenance`、`uncertainty`、`limitations`、`manual_review`、`change_log`、`environment` 同名映射。
  - v3 新增别名：`artifacts / artifact / output_files / result_json / output_json / 产物 → artifacts`；`self_check / verification_checks / verify / 自检 → self_check`；`data_dictionary / variable_definitions → dictionary`；`cleaning_summary / cleaning_actions / 清洗摘要 → cleaning`；`missing_summary / missingness → missing_report`；`duplicate_check → duplicates_report`；`outlier_check / outlier_rows → outliers_report`；`statistical_assumption_checks / assumption_check / homogeneity_tests → assumptions`；`inferential_results / tests_performed / statistical_inference → hypothesis_tests`；`effect_size_estimates → effect_sizes`；`ci_estimates → confidence_intervals`；`key_findings / findings / conclusions_zh → interpretation_zh`；`chart_rationale / figure_selection → chart_selection`；`figure_specs → chart_plan`；`figures_or_charts → charts`；`code_evidence / reproduction_steps / run_commands → code`；`db_schema_check / sqlite_fields / table_schema_check → database_fields`；`multiple_testing_correction / p_value_adjustment → multiple_comparisons`；`quality_assurance → data_quality`；`review_items / human_confirmation → manual_review`；`failure_notes / failed_steps → anomalies`；`task_id / example_id → case_id`。以 `cleaning` 开头的未知字段名走规则归入 `cleaning`；`data_quality_report` 与 `analysis_summary` 刻意不放进别名表，继续由关键词规则命中（`method: "rule"`）。
  - v4 新增别名：`method_selection / method_choice(s) / method_rationale / method_reason / method_reasoning / methodology / test_selection / test_methods / methods_used / methods_summary / statistical_methods / analysis_methods / selected_methods / 方法选择 / 方法选择理由 / 方法选择策略 / 检验方法 / 统计方法 / 方法说明 → method_selection`；`deliverables / deliverable / deliverable_files → artifacts`；`missing_handling / missing_value_handling / missing_values_handling / missing_policy / outlier_handling / outlier_policy / duplicate_handling / duplicate_policy` 及中文 `缺失值处理 / 异常值处理 / 重复记录处理 → cleaning`；`posthoc_tests / post_hoc_tests / posthoc_comparisons / post_hoc_comparisons / pairwise_comparisons / pairwise_tests / 事后检验 / 事后比较 / 两两比较 → multiple_comparisons`；`random_seed / seed / rng_seed / 随机种子 / 运行环境 → environment`；`data_summary / dataset_summary / descriptive_summary / data_overview / 数据概览 → descriptive_stats`；`column_info / column_profile(s) / field_info / 字段信息 → dictionary`；`sample_size / row_count / 样本量 / 记录数 → accounting`；`statistical_hypotheses / 统计假设 / 前提检验 → assumptions`；`假设检验结果 → hypothesis_tests`；`复现说明 / 复现步骤 → code`；`可核验性 / verifiability → self_check`；`数据质量 / 数据质量报告 → data_quality`。`method_rationale_note` 等含 `method_rational` 的字段名由关键词规则命入 `method_selection`（`method: "rule"`）。
- 已映射字段：在顶层以契约原字段名复制规范小节的值；`output_contract.mapped[field] = {source, pointer, method}`，`method` 为 `alias`（别名表命中）或 `rule`（关键词规则命中），例：`required_fields: [...]` 中的 `cleaning_summary → cleaning`（alias）、`data_quality_report → data_quality`（rule）、`analysis_summary → interpretation_zh`（rule）。
- 未映射字段：顶层写入占位 `{"status": "not_auto_mapped", "contract_field": <field>, "note": …}`，列入 `output_contract.unmapped`；若原状态为 `ok` 则降为 `partial`。
- Agent 的责任：`unmapped` 为空时无需额外动作；非空时必须逐项阅读 case.json/task.md 的字段说明，从已算出的小节中取值改写该顶层字段（保留真实数值、不编造），并在 `change_log` 或 `manual_review` 写明补充依据。不要把 `not_auto_mapped` 占位原样交差，也不要删除 `output_contract` 台账。

## 6. 状态、不确定性与人工确认

- `status`：`ok` = 所有表完成清洗与分析且契约字段全部自动映射；`partial` = 有失败步骤（含没有任何可读数据表）、契约未映射字段或引用的数据文件缺失（具体原因见 `anomalies.failed_queries_or_steps`、`output_contract.unmapped`、`inputs.files` 的 `missing`/`load_error`）。
- `manual_review` 条目形如 `{table, column, issue, detail, action}`（分析失败时为 `{analysis, issue, detail, action}`）：覆盖单位混合不可换算、通过 1.5×IQR 极端门控的疑似哨兵值、缺失比例超过 40%、数据库字段声明类型与存储不一致、分析失败、数据加载或清洗失败（此时 `table` 与 `detail` 记录来源与原因）；契约未映射字段见 `output_contract.unmapped`。这些内容必须在交付说明中保留。
- 不伪造：缺失不补 0，离群值不擅删，无法检验正态时如实写“未证实正态”，不声称官方得分。

## 7. 图表规则

- 选图由 `charts.select_chart(kind)` 决定并记录理由与备选：`group_compare→boxplot`（辅 `bar_ci` 均值±CI）、`group_mean_ci→bar_ci`、`distribution→histogram+qq_plot`、`correlation→scatter_ols`（按 |estimate| 取前 6 对）、`regression_residual→residual_vs_fitted`（回归残差 vs 拟合值，点围绕 y=0 随机分布提示线性设定合理，漏斗形提示异方差、弯曲提示遗漏非线性项、远离点提示强影响观测）、`missing→missing_bar`、`categorical/proportion→bar_ci`。
- 所有图为自包含 SVG（UTF-8、无外部依赖、无脚本），路径为相对 result.json 的 `charts/NN_purpose_id.svg`；生成失败不会崩溃，而是记入 `chart_plan` 且 `generated: false`。
