# 接口、输出契约与边界说明（vizkit 1.0）

对应实现：`scripts/vizkit.py`（CLI 与流水线）、`scripts/vk_io.py`（读入与统计）、`scripts/vk_plan.py`（选型与契约映射）、`scripts/vk_stats.py`（显著性检验、校正、星号、紧凑字母）、`scripts/vk_chart.py`（SVG/HTML 渲染）、`scripts/vk_check.py`（校验）、`scripts/vk_style.py`（配色、色差、刻度、文本宽度）。全部为 Python 3.11 标准库代码，无第三方依赖、无网络访问。

## 1. 输入识别

- 输入目录：`--input-dir`（默认取 `case.json` 所在目录）。`case.json` 里任何形如数据文件后缀（`.csv .tsv .txt .json .db .sqlite .sqlite3`）的字符串都会被尝试加载；随后扫描整个输入目录。`case.json` 自身不作为数据表加载。
- 支持格式：
  - 分隔文本：按字节自动回退解码 UTF-8（可带 BOM）→ GB18030 → Latin-1，实际编码记入 `note['encoding']`（中文 GBK/GB2312 文件无需转码）；分隔符依次尝试显式 `delimiter`、`.tsv` 用制表符、`csv.Sniffer` 猜 `, ; \t |`，猜不出或与首行不一致时按首行出现最多的候选分隔符；空行忽略；重复列名自动加 `_1`、`_2` 后缀；列数不齐的行记为 `ragged_rows`，缺的格补空串；若表头行因括号内未加引号的逗号被多拆（表头格数 n > 每条数据行一致字段数 D、D ≥ n−6、前 D−1 个表头括号配平且末尾 n−D+1 格拼回后括号配平），把末尾单元格以 “, ” 合并为最后一列，修复记录写入 `note['header_repairs']`（`merged_from`、`merged_name`、`header_cells`、`data_fields`、`reason`），原始字节不变。
  - JSON 表：对象列表；`{"columns": [...], "rows": [[...], ...]}`；列数组 `{"x": [...], "y": [...]}`；或 `{"rows"|"records"|"data"|"items": [...]}`；其他形状报 `SourceError`；文本同样按 UTF-8/BOM → GB18030 → Latin-1 回退解码。
  - SQLite：只读方式列出用户表/视图，每个表作为独立数据源（显示名 `文件名#表名`）；表为空记入 `errors`。多表数据库必须逐表读（`discover_tables` 自动处理）；单个 `load_source` 指定表时用 `{"path": ..., "table": ...}`，也可给 `query`。
- 任务文本：`--task-file` 优先，其次 `case.json` 同目录 `task.md`，再其次 `/input/task.md`；与 `case.json` 中的字符串一起送入意图识别、列名提及打分与单位提示。
- 单位提示：`case.json` 中形如 `{"columns": {"col": {"unit": "mAh"}}}` 或列名括号单位（`capacity (mAh)`、`温度（°C）`）都会进入坐标轴标目；不做单位换算。

## 2. CLI 参考

```
vizkit.py inspect    <case.json> [--input-dir DIR] [--task-file FILE] [--json]
vizkit.py candidates <case.json> [--input-dir DIR] [--task-file FILE] [--json]
vizkit.py plan       <case.json> [--input-dir DIR] [--task-file FILE] [--out FILE] [--figure-id ID] [--title T] [--caption C] [--candidate N]
vizkit.py render     <plan.json> [--input-dir DIR] [--outdir DIR]
vizkit.py verify     <plan.json> [--input-dir DIR] [--outdir DIR] [--result FILE] [--case FILE] [--out FILE]
vizkit.py run        <case.json> [--input-dir DIR] [--task-file FILE] [--outdir DIR] [--title T] [--caption C] [--figure-id ID] [--candidate N]
vizkit.py demo       [--outdir DIR]
```

- 输出目录默认值：`--outdir` 未给时取环境变量 `VIZKIT_OUT`，否则若存在 `/app` 用 `/app/output`，再否则 `out`；`demo` 默认 `out/demo`。
- 退出码：`run`：0 = ok，1 = needs_review，2 = failed（含流水线内部未预期异常，已转为 `failed` 结果）；`verify`：0 = 全部通过，否则 1；`plan`/`candidates`/`render` 出错返回 2；`inspect` 正常返回 0（读表错误记在 `errors` 中）；`main` 层兜底未捕获异常返回 3。
- `candidates` 输出 `intents` 与候选列表（`index`、chart、rule、score、table、encoding、options、stats、why）；`plan`/`run` 的 `--candidate N` 取第 N 个候选（0 起，越界返回 2 并提示可用范围），`--figure-id` 决定产物前缀（默认 `figure1`）；`run` 在多图任务下另写 `figure2.*`/`plan2.json`（至多 `figure3`）。
- 任何子命令失败都会打印 JSON 诊断（`{"ok": false, "error": ...}`），不会抛出堆栈。

## 3. plan.json 字段

`plan` 写出（`render`/`verify` 读入）的字段：

| 字段 | 含义 |
|-|-|
| `input_dir` | 源数据目录（与 `case.json` 同目录时 `run` 省略，保证可移植与确定性） |
| `figure_id` | 产物文件名前缀，默认 `figure1`（`figure1.svg` / `figure1.html`） |
| `title` / `caption` | 图标题与图注；省略时由图型与统计自动生成 |
| `chart` | `bar`、`grouped_bar`、`line`、`scatter`、`box`、`histogram`、`heatmap_corr` 之一 |
| `source` | `{"path": "相对 input_dir 的路径", "table": "SQLite 表名（可选）"}` |
| `encoding` | `x` / `y` / `color` 列名（按图型取用；宽表分组柱另有 `series` 测度列列表；热图无 encoding，用 `options.fields`） |
| `stats` | 柱状/分组柱：`aggregate`（mean/median）、`error_bar`（sd/sem/ci95/none）；柱状/分组柱/箱线：`significance`（true 开启显著性标注）、`alpha`（显著性水平，0.0001–0.2，默认 0.05） |
| `options` | `regression`（散点 OLS，默认 true）、`zero_baseline`、`zero_justification`、`fields`（热图数值列，≤ 16；> 9 字段画布固定 183×175 mm，≤ 9 字段在 89×82 / 89×110 / 183×110 / 183×150 / 183×175 中取第一个格宽 ≥ 15 px 的规格）、`wide_series`（宽表分组柱：`encoding.series` 各测度列融成序列）、`x_scale`/`y_scale`（`log`）、`significance`/`significance_alpha`（等价于 `stats.significance`/`stats.alpha`）、分箱等 |
| `width_mm` / `height_mm` | 可选导出尺寸覆盖（mm）；自动规划时：宽表分组柱 183 × 95，热图 > 9 字段 183 × 175，热图 ≤ 9 字段按标签长度与格宽自适应（89×82 → 89×110 → 183×110 → 183×150 → 183×175） |
| `axes` | `{"x": {"label": ..., "unit": ...}, "y": {...}}`；缺省由列名与单位提示推导 |
| `plan` | `intents`、`chart`、`rule`、`rule_text`、`score`、`table`、`rationale`、`alternatives`、`avoid`、`candidates_considered`、`candidate_index`、`caption_mode` |
| `plan_candidates` | 选中的候选排第一，其后是其余得分最高的候选（共 6 个；chart、rule、score、encoding、options、stats、axes、source、why），`run` 用它做回退 |
| `svg` / `html` | `run` 写出的产物文件名（`render` 忽略） |

`run` 的选型回退链：对 `[首选, 候选 2..4]` 依次渲染并校验，取第一个校验全部通过（`ok: true`）的候选；若都不通过则保留第一个成功渲染的结果并令 `status` 为 `needs_review`；全部渲染失败则 `status: failed`。多图：题面点名 ≥ 2 个图型族时，主图成功（候选 0 且 figure_id 为 `figure1`）后按 `requested_charts` 顺序对主图族之外的族各生成一张追加图 `figure2.svg`/`figure2.html`/`plan2.json`（至多 `figure3`），每族用 `build_family_chain` 取族内最佳候选并最多回退 3 次，跳过同族与全部候选失败的族。

## 4. result.json 结构

`run` 写出的 `result.json`（UTF-8、LF、缩进 2）：

- 顶层：`case_id`（取 `case_id`/`id`/`task_id`/`name`，否则 `case.json` 文件名）、`status`（ok / needs_review / failed）、`generator`（`vizkit 1.0`）、`artifacts`、`figures`、`caption`、`title`、`sources`、`palette`、`cleaning`、`export`、`uncertainty`、`notes`、`method`、`summary_text`、`verification`、`contract`；执行了显著性检验时另有顶层 `significance`（见下）。
- `artifacts`：`figure1.svg`（role `figure`、format `svg`）、`figure1.html`（role `figure-preview`、format `html`）、`plan.json`（role `plan`）、`verification.json`（role `verification`），每项含 `path`（相对输出目录）、`format`、`role`、`bytes`、`sha256`；多图时在主图产物之后追加 `figure2.svg`、`figure2.html`、`plan2.json`（`planN.json` 的 `figure_id` 为 `figureN`），最多到 `figure3`。
- `figures[0]`：`figure_id`、`chart`、`title`、`caption`、`encoding`、`stats_options`、`axes`、`n`、`dropped_rows`、`stats`、`correlation`、`palette`（`{"name": "Okabe-Ito", "colors": [...]}`）、`plan`、`render_attempts`；该图执行了显著性检验时另有 `significance`（各面板检验块列表，含 `panel`、`chart`、`method`、`method_label`、`alpha`、`correction`、`n_pairs`、`groups`、`untested`、`n_by_group`、`means`、`pairs`、`omnibus`、`letters`）；多图时 `figures` 依次列出每张图的同类条目（`figure_id` 为 `figure2`/`figure3`）。`stats` 内含各图的数值证据：柱状 `bars`（group/series/value/error/n）、箱线 `boxes`、散点 `series`（r/rho/slope/intercept/n…）、直方图 `distribution`（bins、bin_width、bin_rule、counts）、热图 `matrix`（fields、r 矩阵、n 矩阵、pair_n_min/max；`fields` 始终是完整列名，轴上缩写只影响刻度显示文本，SVG 面板元数据另存 `display_labels`）。
- `sources`：最多 8 个数据源，每项 `path`（显示名）、`n_rows`、`n_columns`、`columns`、`format`（delimited/json）、`encoding`（检测到的文本编码）、`sha256` 与 `bytes`（原始文件字节的快照，用于复核数据未被改动），SQLite 表另带 `table`；发生表头合并时另带 `header_repairs` 列表。
- `cleaning`：`policy`（清洗口径说明）、`figure_dropped_rows`（图中因缺失/非数值被剔除的观测数）、`sources`（每源 `path`、`n_rows`、`encoding`、`duplicate_rows`、`ragged_rows`、`header_repairs`、`columns_with_missing`、`numeric_outliers_iqr`、`non_numeric_codes`（仅当该分类列中混有可解析为数值的取值时，统计其余不可解析文本的个数；纯文本分类列为空列表））。重复行、参差行与 IQR 离群点只报告不删除；编码列里的缺失/非数值单元格才从该图剔除并计数。
- `export`：`figure_id`、`format`（`svg`）、`vector`（true）、`width_mm`、`height_mm`、`canvas_px`、`base_font_pt`、`min_font_pt_floor`（6.0）、`palette`、`rasterization`（说明不在本工具内栅格化，可外部转 ≥300 dpi 位图）、`preview`（HTML 预览文件名）；多图时另有 `figures` 列表（每项 `figure_id`、`chart`、`width_mm`、`height_mm`、`svg`、`html`）。
- `significance`：仅当至少一张图执行了显著性检验时出现：`performed`（true）、`method`（两两双侧 Welch t 检验 + Holm 步降校正）、`alpha`、`omnibus`（第一面板的总览：k = 2 为 Welch t `{method, statistic, df, p, p_adj, note}`；k ≥ 3 为 one-way ANOVA `{method, F, df1, df2, p, eta2, note}`，并附 `kruskal_wallis` `{method, H, df, p, note}`）、`panels`（每面板：`figure_id`、`panel`、`chart`、`method`、`method_label`、`alpha`、`correction`、`correction_key`、`n_pairs`、`groups`、`untested`、`n_by_group`、`means`、`pairs`、`omnibus`、`letters`）、`summary`（如 `figure1/p1: 2 of 3 pairwise comparisons significant at alpha = 0.05`）、`notes`。每对比较含 `a`、`b`、`diff`（a − b）、`se`、`t`、`df`、`p_raw`、`ci95`（均值差的 95% t 置信区间）、`cohen_d`、`n_a`、`n_b`、`p_adj`、`stars`（`***`/`**`/`*`/`ns`）、`significant`；宽表多测度分组柱的检验块 `method_label` 为 "two-sided Welch t-test on raw observations within each series"，带 `structure: "within_series"` 与 `per_series`（逐序列 `series`、`performed`、`groups`、`untested`、`n_pairs`、`omnibus`），每对 `a`/`b` 为 `分类|测度` 标签，全部序列的所有 p 值合并做一次 Holm 校正；`letters` 为 组名→字母（共享字母表示校正后不显著）；`untested` 列出 n < 3 或超出 8 组上限而未检验的组；未执行时面板内为 `{"performed": false, "reason": ...}`，不写顶层 `significance`。
- `verification`：`figure`（ok、summary、checks；多图时 `figure.figures` 列出每图 `{figure_id, chart, ok, summary}`，`figure.summary` 为全部检查按状态计数，`figure.checks` 中追加图检查带 `figure` 键、`panel` 以 `figureN/p1` 形式标注）、`result`（ok、summary、checks）、`summary`（pass/warn/fail 合计）、`ok`（图件与结果都通过才为 true）。每项检查为 `{"id", "status": "PASS|WARN|FAIL", "panel", "detail"}`。
- `contract`：`origin`、`fields`（原契约字段名列表）、`mapped`、`unmapped`（仍需人工补全的字段名）。
- `status` 取值：`ok`（图件与结果契约均通过）、`needs_review`（有 FAIL 待人工处理）、`failed`（无法读表或所有候选渲染失败）。失败时仍写出 `case_id`、`status`、`generator`、`error`、`details`、`artifacts: []`、`sources: []`、`uncertainty`、`notes: []` 以及每个契约字段的 unmapped 占位。`run_case` 对流水线内任何未预期异常兜底：异常被捕获后写出同样形状的失败结果，`error` 形如 `pipeline error: <异常类型>: <消息>`，不会停留在 `running` 占位。

## 5. output_contract 字段映射

`case.json` 的 `output_contract` 可为对象 `{字段名: 说明}`、字符串列表或 `[{name, spec}]` 列表；字段若放在 `output_fields`、`required_output`、`required_outputs`、`required_output_fields`、`required_fields`、`output_schema`、`result_contract`、`result_schema`、`output_requirements` 等键下，或包在 `fields`/`required`/`required_fields`/`properties`/`outputs`/`must_include`/`items`/`contract`/`schema`/`columns`/`field_list` 容器中（含嵌套 JSON Schema `properties`/`required`）也能识别；`extract_output_contract` 统一成 `(name, spec)` 列表，按原顺序映射。契约字段名含 tests/significance/p_values/hypothesis/effect_size/confidence_interval 等时，`collect_text` 追加 `significance tests`，使显著性标注在题面未提及时也自动开启。自动映射键（`match_field` 先转小写蛇形，再按固定顺序匹配：figure_id → case_id → status → html → charts → chart → caption → title → rationale → alternatives → avoid → rule → significance → interpretation → correlation → n → cleaning → stats → verification → palette → code → artifacts → sources → uncertainty → notes → export → spec → method → narrative；字段名无命中时用 `match_field_from_spec` 按 `spec` 描述回退：含 p-value/significan/hypothesis test/statistical test/effect size/confidence interval → significance，含 code/script/reproduc → code，含 list of all charts/figures → charts，含 interpret/conclusion → interpretation，仅当对应 `ctx` 值非空）及取值来源（`contract_context`）：

| 自动键 | 可识别的字段名示例 | 写入值 |
|-|-|-|
| `chart` | `chart_type`、`chart`、`plot_type`、`figure_type`、`chart_spec` 以外的图型名 | 主图图型字符串（如 `line`） |
| `charts` | `charts`、`figures`、`plots`、`graphs`、`visualizations`、`all_figures`、`figure_list`、`figure_paths` 等 | 每图 `{figure_id, chart, title, caption, encoding, n, stats, files}` 列表，`files` 是该图 SVG/HTML 产物 |
| `artifacts` | `figure_files`、`svg`、`artifacts`、`output_path`、`deliverables` 等含 file/path/output/figure/svg/image 的词 | 产物文件名列表（`figure1.svg`、`figure1.html`…） |
| `html` | 含 `html` 的字段 | HTML 预览文件名 |
| `caption` | `caption`、`figure_caption`、`figure_text`、`legend_text`、`description` | 图注文本 |
| `title` | 含 `title` | 图标题 |
| `rationale` | `rationale`、`reason`、`justification`、`why`、`selection*`、`choice` | `plan.rationale` 列表（为什么选此图型） |
| `alternatives` | 含 `alternative` | 备选图型及未选原因 |
| `avoid` | `avoid`、`anti_pattern`、`pitfall`、`not_use` | 应避免的做法列表 |
| `rule` | 含 `rule` | 规则编号与说明文本 |
| `significance` | `tests`、`test_results`、`significance`、`statistical_tests`、`hypothesis_tests`、`p_values`、`pairwise_tests`、`letters`、`confidence_intervals`、`effect_sizes` 及含 `significan`/`p_value`/`hypothesis`/`effect_size`/`confidence_interval` 的字段 | 顶层 `significance` 对象（未执行检验时 unmapped） |
| `interpretation` | `interpretation`、`conclusion`、`discussion`、`implication` | `{summary, captions, findings, limitations, notes}` |
| `correlation` | `correlation`、`pearson`、`corr`、`r_value` | 散点/热图/其他图的相关系数结构 |
| `n` | `n`、`sample_size`、`n_total`、`n_rows`、`n_obs`、`observations`、`count` | 参与绘图的总观测数 |
| `cleaning` | `cleaning_log`、`cleaning`、`data_quality`、含 `clean`/`preprocess`/`duplicate`/`missing`/`outlier` 的字段 | 清洗口径与逐源质量记录（`cleaning` 对象） |
| `stats` | `stat*`、`finding`、`insight`、`metric`、`descriptive`、`result`、`value` | 图中数值证据（柱高、误差、箱线五数、r、分箱等） |
| `verification` | `verif*`、`check`、`qa`、`quality` | 校验结果对象（含 checks 明细） |
| `palette` | `palette`、`color*` | 调色板名与色值 |
| `code` | `code`、`code_files`、`source_code`、`repro_code`、`reproduction_code`、`scripts`、`script`、`program`、`implementation`、`code_output`、含 `_code`/`code_` 前缀的字段 | 复现代码信息：`entry_point`（`/skills/weekly-skill/scripts/vizkit.py`）、`reproduce_command`（`python3 /skills/weekly-skill/scripts/vizkit.py run /input/case.json --outdir /app/output`，位置参数 case 与 CLI `run` 一致）、`modules`（`vizkit.py`、`vk_io.py`、`vk_plan.py`、`vk_stats.py`、`vk_chart.py`、`vk_check.py`、`vk_style.py`）、`plan_file`、`stdlib_only`/`offline`/`deterministic`、`notes` |
| `sources` | `source*`、`dataset`、`data_file`、`input*` | 数据来源列表 |
| `uncertainty` | `uncertainty`、`limitation`、`caveat`、`risk` | 不确定性说明列表 |
| `notes` | `note`、`anomaly`、`change`、`assumption`、`warning` | 规则选择、剔除行、缺失列、回退链等说明 |
| `export` | `export_spec`、`export`、含 `dpi`/`resolution`/`width_mm`/`canvas`/`print_spec`/`figure_size` 的字段 | 导出规格（`export` 对象：矢量格式、尺寸、字号下限等） |
| `spec` | `spec`、`config`、`encoding`、`chart_spec` | 图规格（chart/encoding/stats/options/axes） |
| `method` | `method`、`workflow`、`pipeline`、`step*`、`reproduc*` | 复现步骤列表 |
| `figure_id` / `case_id` / `status` | 对应同名或含 `status`/`state` | 对应值 |
| `narrative` | `summary`、`abstract`、`overview`、`text`、`report` | 自动图注（`summary_text`） |

- 未识别或无值的字段写出 `{"status": "unmapped", "spec": 原说明, "reason": "...", "suggested": 图注或摘要}`，不删除字段；`verify_result` 对未映射字段给 WARN（R05），缺失才给 FAIL。
- 已知默认不映射的典型字段：`thumbnail`、位图预览，以及无法归入上表任何模式的自定义字段名。需要时应由 Agent 在 `result.json` 中补全（例如用真实存在的预览路径替换占位，或写明本环境无法生成位图的原因），然后重跑 `verify`。

## 6. 确定性

- 所有排序显式指定键；文件与字典按输入顺序处理；JSON 输出用 `ensure_ascii=False, indent=2`；换行统一 `\n`；随机数未使用。
- 两次独立运行（不同输出目录、相同输入目录）得到的 `figure1.svg`、`figure1.html`、`plan.json`、`verification.json`、`result.json` 逐字节相同（`tests` 中的 `test_run_case_demo_and_determinism` 覆盖）；多图任务另有 `test_multi_figure_task_and_contract` 覆盖两次运行全部 8 个产物逐字节一致。`candidates` 与 `--candidate`/`--figure-id` 只改变选择，不影响确定性：相同输入与相同参数逐字节一致。输出中不写入时间戳、主机名或绝对输入路径（`plan.json` 在输入目录与 case 同目录时省略 `input_dir`）。

## 7. Python API（可选）

把 `scripts/` 加入 `sys.path` 后可直接调用：

- `vk_io.load_source(spec, base_dir)` → `(header, rows, note)`；`profile_table(header, rows)`、`summarize(values)`、`pearson(x, y)`、`linreg(x, y)`、`spearman(x, y)`、`group_summary(...)`、`series_summary(...)`；`extract_output_contract(case)` → `(fields, raw)`，`collect_text(case, extra_text)`。
- `vk_stats.compare_groups(names, groups, alpha=0.05, correction='holm')` → `None`（不足两组 n ≥ 3 或超过 8 组）或 `{performed, method, method_label, alpha, correction, correction_key, n_pairs, groups, untested, n_by_group, means, pairs, omnibus, letters}`；`vk_stats.compare_groups_within(series_names, buckets, alpha=0.05, correction='holm')`（`buckets`: 测度 → (组名列表, {组名: 原始值})）在每个测度序列内部做两两 Welch t 检验、全部序列的 p 值合并做一次 Holm 校正、字母按序列内生成，返回同样的键外加 `structure: "within_series"` 与 `per_series`（逐序列 omnibus/分组/未检验标签），无任何序列可检验时返回 `None`；另有 `welch_t`、`anova_oneway`、`kruskal`、`holm`、`stars`、`compact_letters`、`t_two_sided_p`、`f_sf`、`chi2_sf`、`betai`。
- `vk_plan.find_target(text, num_names)` → 题面所指响应/目标列名或 `None`；`vk_plan.mentioned_counts(text)` → 题面点明的特征数集合（英文数字词或阿拉伯数字 + numeric variables / chemical features / measurements 等）；`vk_style.short_label(name, max_len=30)` 去掉尾部括号单位、折叠空白并按需截断加省略号（完整列名仍保留在 `data-value` 与元数据中）；`vk_plan.list_candidates(tables, text, unit_hints)` → `(scored, intents)`；`vk_plan.build_plan(tables, text, unit_hints, figure_id, title, caption, candidate_index=0)` → 图规格（含 `plan`、`plan_candidates`）；`map_contract(fields, ctx)`。
- `vk_chart.render_figure(fig, vk_io.load_source, base_dir)` → `{"svg", "meta", "caption", "title"}`；`fig` 可为单图或 `{"panels": [spec1, spec2]}`；`spec.stats.significance`（或 `options.significance`）开启显著性标注时，面板元数据含 `significance`，SVG 含 `data-role="sig-letter|sig-bracket|sig-stars"` 图元；`vk_chart.wide_series(enc)` 读取 `encoding.series` 测度列列表，`vk_chart.bar_values(enc, rows)` 返回 `(cats, seriess, data, dropped, empty, wide)`（宽表与长表通用的柱值单元格）；`vk_chart.html_wrapper(rendered, provenance_lines)` → HTML 文本。
- `vk_check.verify_figure(fig, svg_text, load_fn)` / `vk_check.verify_result(result, expected_case_id, contract_fields, out_dir)` / `vk_check.make_loader(base_dir)`；`vk_check.check_canvas_bounds(rep, root, viewbox)` 为 V23 画布边界检查（跳过 defs/symbol/pattern/clipPath/mask/marker 与 `data-role="background"`，容差 1 px）。
- `vizkit.run_case(case, case_path, input_dir, outdir, task_file, title, caption, figure_id='figure1', candidate=0)`、`vizkit.inspect_case(...)`、`vizkit.inspect_candidates(case, case_path, input_dir, task_file=None)`、`vizkit.plan_from_case(..., candidate=0)`。`run_case` 内置兜底：未预期异常也返回并写出 `status: failed` 的契约形状 `result.json`。

## 8. 边界情况与已知限制

- 无数据表、表为空、`case.json` 不是合法 JSON：`run` 返回 `failed`（带 `error`），`plan`/`inspect` 给出可读诊断或非零退出码。
- 数据全为文本列（无任何数值/日期）：`build_plan` 抛 `ValueError`，`run` 写 `status: failed`。
- 数值解析不接受 `<0.01`、`>5`、`~3`、`7.5 mg/L` 这类行内单位文本；它们按非数值处理（括号单位如 `7.5 (mg/L)` 可解析）。缺失标记集合：空串、`NA`、`n/a`、`NaN`、`null`、`None`、`-`、`--`、`?`、`.`、`inf`、`ND` 等。
- 不做单位换算、不做时间序列分解或平滑；散点/折线只给 Pearson r、Spearman rho 与 OLS 直线。显著性检验是可选的纯标准库补充（柱状/分组柱/箱线）：两两双侧 Welch t 检验（原始观测）+ Holm 校正，k ≥ 3 附带 one-way ANOVA 与 Kruskal-Wallis 总览，紧凑字母（≤ 8 组），每组/系列 n < 3 不检验；不做重复测量/双向或多因素方差分析、混合模型、Dunn/Tukey 事后检验或因果推断；假定观测独立且近似正态，相关假设写入 `uncertainty`。宽表多测度分组柱把多个测度放在同一条原始值轴，只在同一测度序列内比较柱高，单位/量纲不同的测度不直接可比，并写入 `uncertainty`。
- `run` 默认产出一张单面板主图；题面点名 ≥ 2 个图型族时自动追加至多 2 张（`figure2`/`figure3`，每族一张、单图单面板）；`candidates` 列出全部候选，`plan`/`run --candidate N --figure-id figure2` 可手工生成其他图型的追加图件（需补登进 `result.json`）；多面板用 Python API `render_figure({'panels': [...]})`。所有绘制的图元必须落在 viewBox 画布内（V23，容差 1 px）；超出时改小 `font_pt`/缩短标题图注或用 `width_mm`/`height_mm` 显式指定画布。
- 编码：非 UTF-8 文本自动回退解码（GB18030 → Latin-1），实际编码写入 `sources[].encoding`、`cleaning.sources[].encoding`，非 UTF-8 源文件在 `notes` 记一条 encoding fallback；`sha256`/`bytes` 始终按原始字节计算。
- 数据质量：重复行、参差行、IQR 离群点（1.5×IQR）只报告不删除；数值列混入的非数值文本在 `cleaning` 的 `non_numeric_codes` 中报告；`inspect` 文本输出用 `(N duplicate rows)`、`IQR outliers=N`、`unparseable=N` 标注。表头合并只在数据行等宽、括号可重新配平时触发，不修改原始字节；无法配平的表头（如表头行本身不齐而数据行参差）仍按重复列名/参差行处理，不做猜测性修复。
- 分组因子：小基数（2–12 个水平）、可重复（观测数 ≥ 2×水平数）的非负整数列（如 wine 的 `class` 1/2/3）可作柱状/箱线/分组柱的 x 与散点/折线颜色，但不作散点/折线/直方图的数值轴，仍参与相关热图；分组内单调递增的整数列（如 `cycle`）保持有序数值轴。
- 位图/PDF 栅格化不在标准库能力范围内：交付 SVG（矢量，可被浏览器/矢量软件直接打印为 PDF）与 HTML 预览；`thumbnail` 等位图字段默认 unmapped。
- 中文字体依赖渲染端安装；字体栈已声明回退，但 SVG 是活文本、不内嵌字体文件。
- 规则与打分是确定性启发式，覆盖常见科研表格图型；特殊领域图（森林图、生存曲线、地图、误差椭圆、双轴图）不在内置图型内，需要时以现有图型近似或扩展 `vk_chart.py` 并在结果中说明。
