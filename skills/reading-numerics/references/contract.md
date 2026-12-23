# 契约参考 · case 输入、result.json 输出与 verify 自查

本文件说明 `scripts/numrepro.py` 读什么、写什么、如何自查。输入输出均为 UTF-8 JSON（允许 BOM 与 CRLF）；输出以 `\n` 换行且不带 BOM。

## 1. case 输入结构

顶层必须是 JSON 对象。可识别的键与别名：

| 语义 | 主键（别名） | 说明 |
| --- | --- | --- |
| 案例 id | `case_id`（`id`、`input_id`） | 缺失时用 `unknown` 并给诊断 `case_id_missing` |
| 候选方法 | `methods`（`candidates`、`implementations`、`candidate_methods`、`method_list`） | 列表，或 `id -> 规格/路径字符串` 的映射 |
| 论文声称值 | `claims`（`paper_claims`、`targets`、`reported_metrics`、`expected_metrics`、`reported_results`、`reported_values`、`paper_results`、`table_values`） | 必须是列表，否则输入错误 |
| 参数条目 | `parameters`（`params`、`hyperparameters`、`parameter_entries`、`paper_parameters`） | 必须是条目列表；写成对象会以 `parameters_shape` 拒绝，避免丢失来源信息 |
| 必需参数 | `required_params` | 参数名列表 |
| 参数别名 | `param_aliases` | `{规范名: [别名, ...]}` |
| 默认容差 | `tolerance_policy`（`tolerances`、`default_tolerance`） | 见下 |
| 环境 | `environment`（`env`） | `{required, observed}` |
| 材料 | `materials` | 列表或 `id -> {status, blocking, kind, locator, note}` 映射 |
| 来源优先级覆盖 | `source_priority` | `{source: 整数优先级}` |
| 收敛研究 | `studies`（`convergence`、`convergence_studies`、`grid_studies`、`step_studies`） | 列表或单个对象，字段见 1.5 |
| 输出契约 | `output_contract`（`contract`） | 结果必须包含的字段名：字符串（逗号/换行分隔）、列表，或对象（取 `required_fields`/`required`/`fields`/`keys`/`output_fields`/`columns` 之一，否则用除元键外的键名） |
| 自测标注 | `audit_expected` | 仅自造合成样例使用，供 `baseline` 对照；含 `claims`、`convergence`（研究 id -> `{status, cause}`）与 `overall_verdict` |

未识别的顶层键不会报错，`inspect` 会列出它们，`result.json` 原样保留。

### 1.1 方法对象

| 字段 | 说明 |
| --- | --- |
| `id`（`method_id`、`name`） | 缺失或重复时自动命名 `method_N` / 追加 `#2` |
| `path`（`script`、`entry`） | 相对 case 文件目录的脚本路径 |
| `code` | 内联 Python 源码，运行时写入工作目录执行 |
| `command` | 自定义命令列表，支持占位符 `{python}` `{input}` `{output}` `{script}` `{work}` |
| `params`（`parameters`、`needs`） | 该方法需要的参数名列表，用于判断哪些 `self_assigned` 参数属于欠指定 |
| `timeout` | 秒；仅接受 `0 < timeout <= 300`，否则回退 60 |
| `env` | 追加到子进程的环境变量（字符串值） |
| `cwd` | 子进程工作目录（相对 case 目录）；默认脚本所在目录 |
| `version` / `commit` / `pinned_version` / `pinned_commit` | 候选版本与论文固定版本，用于 `implementation_version_diff` |

### 1.2 声称值对象

| 字段 | 说明 |
| --- | --- |
| `id` | 缺省为 `<method>::<metric>`，重复自动加 `#2` 等后缀 |
| `method` | 方法 id；只有单一候选时可省略 |
| `metric` | 指标名（必填，别名 `name`、`key`、`quantity`） |
| `value` | 数值（别名 `paper_value`、`reported_value`、`target`） |
| `value_text` | 论文显示原文（别名 `literal`、`display`、`reported_text`），决定小数位与半 ulp |
| `tolerance` | `{abs, rel, mode, direction}`（别名 `tol`），缺省时用 case 默认容差 |
| `required` | 默认 `true`；`false` 的 claim 只作参考不计入结论 |
| `locator` | 页码/表格/图号等；建议用 `{"page": ..., "table": ...}`，也可用字符串（别名 `location`、`evidence`、`source`） |
| `note` | 备注（截断 240 字符） |

### 1.3 参数条目

`{name, value, unit, source, locator, scope/method, priority, note}`：`name` 与 `value` 必填；`source` 缺失或未知按 `assumption` 处理并给诊断；`value` 为标量（数字或文本）。

### 1.4 环境与材料

- `environment.required`：对象 `{key: spec}`，或列表 `{key, spec, severity, affects, locator, note}`。`spec` 可为字符串或 `{spec, severity, affects, locator, note}`。
- `environment.observed`：实际观测值，支持嵌套对象（如 `packages.numpy`）。
- `materials` 每项识别 `status`（`provided`/`present`/`available` 视为已提供；`missing`/`not_provided`/`unavailable`/`absent` 视为缺失）、`blocking`（布尔或 `true/yes/1` 字符串）、`kind`、`locator`、`note`；清单还会登记 `path`、`sha256`、`bytes`（大文件或二进制可不带哈希）。
- `audit_expected`（仅 synth 自测）：`{claims: {claim_id: {status, cause}}, convergence: {study_id: {status, cause}}, overall_verdict}`。

### 1.5 收敛研究对象

`studies` 每项字段（括号内为别名）：

| 字段 | 说明 |
| --- | --- |
| `id`（`study_id`、`name`） | 研究 id，缺省 `study_N`；重复自动加后缀 |
| `method`（`method_id`、`candidate`） | 方法 id；只有单一候选时可省略 |
| `parameter`（`param`、`step_parameter`、`grid_parameter`） | 被细化的参数名（如 `n_panels`、`h`），按参数名归一规则处理并应用 `param_aliases` |
| `metric`（`metric_name`、`quantity`、`key`） | 观察指标名（必填） |
| `values`（`grid`、`levels`、`parameter_values`、`sizes`） | 参数取值列表（也可为对象，取其值），至少两个互异正数（整数或十进制字符串） |
| `refine`（`direction`、`order_direction`） | `increase` 表示参数越大越细，`decrease` 表示参数越小越细；缺省按首末值判断。层始终按「粗 → 细」排列，最多保留最细的 6 层（多余截断并给诊断 `convergence_levels_truncated`） |
| `reference`（`exact`、`exact_value`、`reference_value`） | 参考精确值；省略时用最细层的实测值作参考（见 7.1） |
| `claimed_order`（`theoretical_order`、`expected_order`、`paper_order`、`order`） | 论文声称的收敛阶（可选）；非数值记 `invalid_study` |
| `order_tolerance`（`order_tol`、`tolerance`） | 允许的阶偏差（非负有限数，或含 `abs`/`order`/`value` 键的对象）；缺省或非法分别落 `tolerance_missing`/`tolerance_invalid` |
| `required` | 默认 `false`；设为 `true` 才写入 `conditions` 并影响 verdict 与置信度 |
| `locator` / `reference_locator` / `note` | 论文位置（别名 `location`/`evidence`/`source`）、参考值位置（别名 `exact_locator`）与备注 |

### 1.6 最小示例（虚构）

```json
{
  "case_id": "SYN-EXAMPLE-000",
  "methods": [{"id": "M", "path": "methods/m.py", "params": ["scale"], "timeout": 30}],
  "parameters": [
    {"name": "scale", "value": 2, "source": "paper_body", "locator": {"page": 1}}
  ],
  "required_params": ["scale"],
  "claims": [
    {"id": "K1", "method": "M", "metric": "y", "value": 4.0, "value_text": "4.0",
     "tolerance": {"abs": 1e-9}, "locator": {"table": 1}}
  ]
}
```

## 2. result.json 输出契约

`write_outputs` 先取底稿：`--result draft.json` 时深拷贝草稿，否则深拷贝原始 case。随后写入（覆盖同名键）：

| 键 | 内容 |
| --- | --- |
| `case_id` | 规范化后的 case id（始终覆盖为报告中的值） |
| `status` | 结论标签，等同 `verdict.label` |
| `verdict` | `{label, basis, conditions, counts, required_counts}` |
| `reproduction` | 完整 report 对象（与 `report.json` 完全相等） |
| `uncertainty` | 未匹配 claim、环境偏差、参数冲突与缺失材料清单，每项 `{kind, ref, status, cause, action}` |
| `sources` | `[{text, locator, used_for}]`，按文本排序；无任何 locator 时回退 `case_input (no locator provided)` |
| `change_log` | 处理步骤记录 |
| `convergence` | 各收敛研究摘要列表（仅当底稿没有同名键时写入） |

原始 case（或草稿）的其余字段全部保留，包括题面自定义字段、`id`、`output_contract` 等。`verify` 会逐键核对这些字段未被删除、未被改动（`case_id` 除外）。`output_contract` 声明的字段若在底稿中缺失，会按固定映射从报告回填：`case_id`、`status`、`verdict`、`verdict_label`、`confidence`、`summary`、`claims`、`claim_results`、`comparisons`、`parameters`、`parameter_table`、`environment`、`environment_findings`、`materials`、`method_runs`、`runs`、`convergence`、`convergence_studies`、`sources`、`evidence`、`uncertainty`、`limitations`、`diagnostics`、`change_log`、`runtime`、`executed`、`report`、`reproduction`；未映射字段写 `{"status": "not_produced", "note": ...}` 占位而不伪造内容，草稿已有的字段不会被覆盖。

## 3. report.json 结构

头部：`schema: numrepro-report/1`、`tool: numrepro`、`version: 1.1.0`、`case_id`、`case: {name, sha256}`、`executed`、`runtime {python, implementation, platform, float_mode}`。主体键：

- `claims`：逐条比对记录（论文值与区间、实测值、diff/abs_err/rel_err、allowed、margin、half_ulp、decimals、noise_floor、direction、tolerance、tolerance_source、status、cause、attribution `{cause, confidence, evidence, action}`、alternative_matches）。
- `parameters`：`{entries_total, names, resolved_global, resolved_by_method, conflicts, missing_required, diagnostics}`。
- `environment`：`{findings}`，每项 `{key, spec, observed, status, severity, affects, locator, locator_text, note}`。
- `materials`：清洗后的材料状态列表。
- `method_runs`：每次运行一条，字段 `method_id, run_tag, status, exit_code, metrics, metric_issues, blockers, input_sha256, output_sha256, command, stdout_tail, stderr_tail, timeout_s`；收敛研究的每个 level 记为 `run_tag=conv_<study>_L<k>` 的独立记录（全局研究运行预算 16 次）。
- `sensitivity`：反事实重跑记录 `{id, method, parameter, alternative_value, alternative_source, alternative_unit, alternative_locator_text, run_status, claim_results, matches}`。
- `convergence`：每个研究一条 `{study_id, method, parameter, metric, values_in_order, refine, reference_value, reference_source, claimed_order, order_tolerance, required, status, cause, observed_order, fit_order, order_gap, median_order, orders, stability {monotone, flags}, levels, locator, locator_text, reference_locator, note, action}`；`levels` 逐层记录 `level, parameter_value, run_status, metric_value, error, error_ratio, observed_order, noise_floor, roundoff_limited, run_tag, output_sha256, detail`；`orders` 记录每个相邻层对的 `from_level, to_level, parameter_ratio, error_ratio, observed_order, roundoff_limited, usable`。
- `contract`：`{fields, mapped, unmapped}`，列出题面 `output_contract` 解析出的字段及是否已映射。
- `verdict`、`confidence`、`summary`（含 `claims_total, required_total, required_matched, match, mismatch, indeterminate_within_paper_rounding, missing_measurement, tolerance_missing, invalid, attributed_confirmed/suspected/open`，以及 `convergence_total, convergence_match, convergence_mismatch, convergence_indeterminate, convergence_missing`）、`uncertainty`（含 `kind: "convergence"` 条目）、`sources`、`limitations`、`change_log`、`diagnostics`。

### 3.1 方法运行状态

| status | 触发 |
| --- | --- |
| `ok` | 退出码 0 且输出至少一个数值指标 |
| `blocked` | 必需或方法用到的参数未决/缺失（`parameter_unresolved:*`、`missing_required_parameter:*`），或 `--no-exec`（`execution_disabled`） |
| `missing_script` | 未找到脚本文件 |
| `bad_spec` | `command` 不是非空列表 |
| `error` | 退出码非 0 |
| `timeout` | 超过 `timeout_s` |
| `launch_error` | 子进程启动失败 |
| `bad_output` | 无 JSON 输出或没有数值指标 |

运行器约定：命令形如 `python -B <script> <input.json> <output.json>`（或自定义 `command`）；环境仅保留最小集合 `PYTHONUTF8=1`、`PYTHONHASHSEED=0`、`PYTHONDONTWRITEBYTECODE=1`、`TMP/TEMP/TMPDIR/PUBLIC_TMP=<workdir>`、`PATH`、`SYSTEMROOT` 以及方法 `env`；报告中的路径用占位符 `<case>`、`<work>`、`<python>` 替换，保证跨目录重放一致。指标先读输出 JSON 文件，再回退扫描 stdout 中的 JSON 对象；非数值/非有限指标记入 `metric_issues`（如 `metric_not_numeric:y`）并被剔除；`output_sha256` 是规范化指标 JSON 的 SHA-256。

## 4. 命令行与退出码

```text
numrepro.py [--version] inspect CASE [--json]
numrepro.py intake INPUT OUT [--root ROOT] [--force]
numrepro.py run CASE OUT [--result DRAFT] [--no-exec] [--no-sensitivity]
numrepro.py demo OUT
numrepro.py verify CASE OUT
numrepro.py baseline CASE
```

- `intake INPUT OUT`：`INPUT` 为输入包目录（优先读 `case.json`，否则第一个顶层 `.json`）或 case JSON 文件；`--root` 指定扫描根（默认输入目录或 case 所在目录）。扫描最多 200 个文件，登记 `materials` 的 `path`/`sha256`/`bytes`，探测候选脚本并嗅探其读取的参数名，映射常见别名，补全 `environment.observed`，所有改动写入草稿的 `_intake` 块；输出 `OUT/case.draft.json`，非空输出目录需 `--force`。不执行候选代码，不改写论文数值。

- 退出码 0：成功（包括运行期方法失败但报告已正常写出）。
- 退出码 2：用法或输入错误（文件不存在、JSON 非法、`methods`/`claims`/`parameters` 形状不对、输出目录非空、`--result` 不是对象）。此时向 stdout 打印 `{error, diagnostics}` JSON，不打印堆栈。
- 退出码 3：`verify` 未通过（输出 JSON 的 `ok: false` 与 `failure_messages`）。
- `run`/`demo` 要求 `OUT` 不存在或为空目录；`verify` 会在临时目录重放整个流程，要求重放结果与 `report.json` 规范化后逐字节一致。

## 5. verify 检查项

依次登记：`files_present`、`schema_header`、`case_id_matches`、`result_object`、`result_case_id`、`input_fields_preserved`、`output_contract_fields`（题面声明了契约字段时）、`result_embeds_report`、`summary_counts`、`convergence_counts`、`convergence_table`（存在收敛研究时要求写出 `convergence.csv`）、`run_hashes`、`sources_present`、`deterministic_rerun`。失败信息覆盖：缺失输出文件（含 `convergence.csv`）、头部不匹配、case id 不一致、原始字段被删改、`result.json` 缺少 `output_contract` 字段、`result.reproduction` 与 `report.json` 不一致、计数与逐条状态不符、收敛汇总计数与研究状态不符、指标哈希不符、有 claim 但 `sources` 为空、有未匹配项但 `uncertainty` 为空、重放结果与存档不同。警告（不导致失败）：未匹配 claim 缺少 `locator_text`、`report.md` 出现 `NaN`/`Infinity` 字样。
