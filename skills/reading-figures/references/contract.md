# 输出契约与自查

## 1. 运行目录与交付物

| 位置 | 用途 |
| --- | --- |
| `/input/case.json`、`/input/task.md`、材料目录 | 实际输入；必须先打开读取，按其 `output_contract` 与题面作答 |
| `/app/work` | 工作目录：读数表、中间报告、合成图、审计输出 |
| `/app/output/result.json` | 最终结果：保留 `output_contract` 全部原始字段并带 `case_id` |

固定案例先跑零参数 `figure_skill.py case`（默认 `--input /input --out /app/output --work /app/work`）：它写出 `/app/work/case_probe.json`（材料清单、面板矩形、`contract` 摘要与 `next_steps`）和诚实占位 `/app/output/result.json`（有材料 `status=partial`、无材料 `unable`；每条必答 ID 一条 `undetermined` 占位，`value` 为 null 并带 `reason`/`locator`；回显 `output_contract` 原始对象并补齐 `required_fields` 默认值；`missing` 逐项列出未读材料与占位；`verification.ok=false`；`changes` 含 rev 1）。占位结果已能通过 `audit`，随后逐条替换为真实读数；已有 `result.json` 默认保留，`--force 1` 才覆盖。如产出可编辑图表或预览，同样放入 `/app/output` 并提供实际渲染的 PNG/PDF 预览；`result.json` 写明 `status`、`status_reason`、来源、`uncertainty`、`missing` 与 `changes` 变更记录。技能资源上限：至多 50 个 UTF-8 文本文件，单文件 ≤500KB，总计 ≤2MB，不得有符号链接。不编造软件状态或科学数据，不写正式分数。

## 2. result.json 结构

```json
{
  "case_id": "<与输入一致>",
  "status": "partial",
  "status_reason": "为何不是 success",
  "results": {"answers": [{
    "id": "Q1", "value": 471.65, "unit": "nm", "evidence_class": "inferred",
    "evidence": ["E1"], "locator": "Fig. 1 panel C, curve maximum",
    "uncertainty": {"sigma": 0.25, "unit": "nm", "note": "0.5 px + fit residual"},
    "recompute": {"panel": "C", "kind": "peak", "series": "Abs", "field": "x", "rank": 1}
  }]},
  "evidence": [{"id": "E1", "figure": "Fig. 1", "panel": "C", "kind": "axis_ticks",
                "locator": "Fig. 1 panel C, y-axis ticks", "text": "题注或图上读到的原文"}],
  "uncertainty": [{"id": "U1", "scope": "pixel reading", "note": "..."}],
  "missing": [{"id": "M1", "what": "缺口内容", "handling": "如何处理"}],
  "verification": {"checked": 9, "issues": 0, "recomputed": 8, "ok": true, "method": "figaudit.py"},
  "changes": [{"rev": 1, "note": "初次填写"}, {"rev": 2, "note": "审计后修正"}],
  "notes": ["说明"]
}
```

字段说明：

- `status` 取 `success`、`partial`、`unable`、`refused`；非 `success` 必须有非空 `status_reason`。
- `results.answers` 每个必答 ID 恰好一条（`output_contract.required_answers`；未列出时回退到 `case.questions` 的 ID 列表，再缺省才只按已给答案检查）；也可放在顶层 `answers`。
- 数值答案：`value` 为数值，`unit` 必填（无量纲写 `"1"` 或 `"a.u."`），`evidence_class` 取 `direct`/`inferred`/`undetermined`，`evidence` 是证据 ID 列表，`locator` 指向图/面板/轴/题注位置，`uncertainty` 建议给 `sigma`、`unit`、`note`。
- `direct` 所引证据必须含印刷文字 `text` 或 `quote`；`inferred` 由像素或题注推导；`undetermined` 的 `value` 必须为 `null` 且写 `reason`，若填数字会被判为编造。
- `recompute` 声明可从读数表或表格重算的量，`figaudit.audit_result` 逐条计算并比对。支持：`axis_scale`（`axis`）、`axis_value`（`axis`、`px`）、`bar`（`name`）、`bar_error`（`name`、`bound`: `upper`/`lower`）、`scale_measure`（`item`）、`peak`（`series`、`field`: `x`/`y`、`rank` 从 1 起）、`trend`（`series`）、`point`（`series`、`index`、`field`）、`correlation`（`series`，`field`: `pearson_r`/`r`/`n`，单位 `1`）、`fit`（`series`，`field`: `slope`/`intercept`/`r2`）、`box`（`name`，`field`: `median`/`q1`/`q3`/`iqr`/`whisker_low`/`whisker_high`）、`heatmap_cell`（`row`、`col`）、`heatmap_stat`（`field`: `min`/`max`/`mean`）、`table_cell`（`table`、`row`、`col`、`field`: `value`/`sigma`/`lo`/`hi`，表格由 `audit --tables NAME=FILE[,NAME2=FILE2]` 或 `audit_result(..., tables={"NAME": 路径或表字典})` 传入）。`axis_value`、`peak`、`point` 另带刻度锚点范围 `span_value` 供外推检查。
- `evidence` 每项有唯一 `id`、`locator`，建议带 `figure`/`panel`（缺失为 warning）与 `kind`；`uncertainty`、`missing`、`changes` 为记录列表；`verification` 记录自查结果。
- 定位粒度：`digitize` 写入面板的 `source`（图片文件名）与 `bbox_px`（面板像素矩形）应带进 `locator`（如 `fig1.png panel 1 bbox_px=[70,40,290,410], peak x`）；示意图/流程图的 `texts` 带 `bbox_px` 与 `locator`，可直接作为 `direct` 证据的 `quote` 与定位来源；`elements` 默认 `inferred`。`export report.json --out readings.csv` 可把全部读数（含 `bbox_px` 列）导出为 16 列 CSV 供人工复核。

## 3. 审计检查项（figaudit.py）

| 代码 | 级别 | 触发条件 |
| --- | --- | --- |
| `bad_result` | error | `result.json` 不是对象 |
| `case_id_mismatch` / `missing_case_id` | error | `case_id` 与题面不一致或为空 |
| `missing_field` | error | 缺少 `output_contract.required_fields` 中任一顶层字段 |
| `bad_status` / `missing_status_reason` | error | 状态不在词表内，或非 success 却无原因 |
| `bad_evidence` / `evidence_id_missing` / `evidence_id_duplicate` / `evidence_locator_missing` | error | 证据条目格式、ID 或定位缺失/重复 |
| `evidence_figure_missing` | warning | 证据未注明 figure 或 panel |
| `answers_missing` / `bad_answer` / `answer_id_missing` / `answer_id_duplicate` | error | 答案列表缺失、条目非法或 ID 缺失/重复 |
| `bad_evidence_class` | error | 证据等级不在 `direct`/`inferred`/`undetermined` 内 |
| `missing_evidence` / `unknown_evidence_id` | error | 答案无证据或定位，或引用了未定义证据 ID |
| `direct_without_text` | error | `direct` 答案所引证据没有 `text`/`quote` |
| `fabricated_undetermined` / `undetermined_without_reason` | error | `undetermined` 填了数值或缺 `reason` |
| `missing_value` / `missing_unit` / `unknown_unit` | error | 非 undetermined 答案缺值、数值缺单位或单位未知 |
| `recompute_without_report` | warning | 答案带 `recompute` 但未提供读数表报告 |
| `uncalibrated_source` | error | 答案依赖含未解决 error 规范的面板却未标为 undetermined |
| `recompute_failed` | error | 无法重算（面板/系列/条目不存在，轴未标定等） |
| `non_numeric_claim` / `unit_incompatible` / `recompute_mismatch` | error | 声明非数值、单位不可比、或超出容差不一致 |
| `unexpected_answer_id` | warning | 答案 ID 不在必答列表中 |
| `bad_answer_uncertainty` | warning | 答案的 `uncertainty` 已给出但不是对象 |
| `locator_panel_mismatch` | warning | 答案 `locator` 提到的面板（如 `panel B`）与 `recompute.panel` 不一致 |
| `extrapolated_claim` | warning | 声明值落在对应刻度锚点范围 `span_value`（按 σ 放宽）之外 |
| `bad_missing` / `missing_entry_incomplete` | error/warning | `missing` 不是列表或对象、条目不是对象，或条目未写 `what` |
| `uncertainty_missing` | warning | 有数值答案但 `uncertainty` 为空或缺失 |
| `changes_missing` / `bad_changes` | warning/error | `changes` 缺失时为 warning；给出但不是非空对象列表时为 error |
| `verification_missing` / `bad_verification` | warning/error | 未记录自查块，或 `verification` 不是对象 |
| `verification_inconsistent` | error | `verification.ok=true` 但本次审计仍有 error 级问题 |
| `verification_count_mismatch` / `verification_recomputed_mismatch` / `verification_issues_mismatch` | warning | 仅在 `verification.ok=true` 时核对：`checked` 应等于答案数、`recomputed` 应等于重算成功数、`issues` 应等于检查 `verification` 前发现的问题数 |
| `required_answer_missing` | error | 缺少必答 ID |

容差：先按单位表把声明换算到重算值的单位（数值用 `convert_unit`，不确定度用 `convert_delta`），再要求 `|claimed − expected| ≤ max(2.5·max(σ_expected, σ_claimed), 0.005·|expected|, 1e-9)`。例如 `1.68 um` 与重算值 `1680 nm` 等价通过；把 `nm` 写成 `s` 报 `unit_incompatible`；依赖 `ambiguous_scale`/`series_unusable` 面板的数值声明报 `uncalibrated_source`；声明值在刻度锚点范围外（`claimed < min(span) − σ_expected` 或 `claimed > max(span) + σ_expected`）时报 `extrapolated_claim` 警告，仍须在答案中说明外推。

命令退出码：`audit` 无 error 级问题返回 0，有则返回 3；输入错误返回 2。`verification` 中记录 `checked`（答案数）、`issues`、`recomputed`、`ok`、`method`。只有在 `verification.ok` 为 `true` 时才核对一致性：不得仍有 error 级问题（`verification_inconsistent`），且 `checked`/`recomputed`/`issues` 须与本次检查计数一致（分别报 `verification_count_mismatch`/`verification_recomputed_mismatch`/`verification_issues_mismatch` 警告）；未填完的占位 `verification` 不会被当作已核验。结构检查对缺失 `verification`/`changes`/`uncertainty` 只给对应 warning，但把 `changes` 写成空列表或把 `missing` 写成非列表属于错误。

## 4. 修订 v2 与缺口

每例必做对象是该例给出的 1 张原图片及全部原表。没有给出像素或表格的其他图注、面板只能写入 `missing` 说明缺口（例如“题注提到的补充图未提供像素读数”），不得构造数据，也不视为隐藏任务。部分完成时在 `status_reason` 与 `missing` 中说明限制；仍应提交全部必答 ID，无法回答者用 `undetermined`。

## 5. 文件与运行卫生

交付文本用 UTF-8（无 BOM）、LF 换行，JSON 以 `indent=2` 稳定排序写出；脚本只用 Python 3.10+ 标准库，离线确定性运行。运行时加 `-B` 避免在技能目录产生 `__pycache__`；测试只在临时目录写文件。所有示例均为自造虚构材料，不代表官方评分。

## 6. 真实位图与表格材料的契约要点

- 材料给了原图时，读数表可由 `probe`/`ticks`/`digitize` 生成并 `append_sheet_panel` 合并（`--sheet` + `--panel-id`），每个面板保留 `caption_locator` 或 `captions` 条目；面板 `id` 用字符串，与答案 `locator`、`recompute.panel` 保持一致。
- 图像读数（`digitize` 后的标定结果）默认是 `inferred`，答案须带 `recompute` 并接受 `figaudit` 重算；表格印刷单元格（`table_cell`）是 `direct`，所引证据条目必须含 `text`/`quote` 与表格行列 `locator`，证据的 `figure` 可写表名或文件名（如 `table_demo.csv`）。
- 表格 `recompute` 的 `table` 名必须与 `--tables NAME=FILE` 的 `NAME`（或 `tables` 字典的键）一致；未提供表格时审计报 `recompute_failed`。`field=value` 对区间单元格取中点、半宽为 sigma；缺失标记单元格重算报错，应把答案写成 `undetermined` 并写 `reason`。
- 单位可为复合比值（如 `mV/s`、`uM/mM`）：申报单位与重算单位维度一致时按因子换算后比较（如 5000 nm ↔ 5.0 um），维度不一致报 `unit_incompatible`；`fit` 重算不带单位，声明方给复合单位不会触发换算，只比较数值。
- PDF 材料先用 `extract paper.pdf --out /app/work/extracted` 导出内嵌 JPEG/PNG，再对导出的 PNG 执行 `probe`/`ticks`/`digitize`/`read`；无内嵌位图的页面需先渲染为 PNG。示意图/流程图面板（`kind: diagram` 等）无坐标轴，手写 `texts`（印刷文字，`direct`）与 `elements`（部件关系，默认 `inferred`），不必也不得编造刻度；`extract img --out DIR` 可把非常规图片转成 PNG。`demo3` 的 `case.json` 给出虚构题面的 `output_contract`（`required_fields` 9 项、`required_answers` Q1–Q8、状态词表、证据等级、`answer_fields`），演示「表格 `direct` + 图像 `inferred`」混合结果；自测数字只反映虚构样例，不代表官方评分。
