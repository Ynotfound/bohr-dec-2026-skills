# 输出契约与自查

## 1. 运行目录与交付物

| 位置 | 用途 |
| --- | --- |
| `/input/case.json`、`/input/task.md`、材料目录 | 实际输入；必须先打开读取，按其 `output_contract` 与题面作答 |
| `/app/work` | 工作目录：读数表、中间报告、合成图、审计输出 |
| `/app/output/result.json` | 最终结果：保留 `output_contract` 全部原始字段并带 `case_id` |

如产出可编辑图表或预览，同样放入 `/app/output` 并提供实际渲染的 PNG/PDF 预览；`result.json` 写明 `status`、`status_reason`、来源、`uncertainty`、`missing` 与 `changes` 变更记录。技能资源上限：至多 50 个 UTF-8 文本文件，单文件 ≤500KB，总计 ≤2MB，不得有符号链接。不编造软件状态或科学数据，不写正式分数。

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
- `results.answers` 每个必答 ID 恰好一条（`output_contract.required_answers`；题面未列时覆盖全部问题）；也可放在顶层 `answers`。
- 数值答案：`value` 为数值，`unit` 必填（无量纲写 `"1"` 或 `"a.u."`），`evidence_class` 取 `direct`/`inferred`/`undetermined`，`evidence` 是证据 ID 列表，`locator` 指向图/面板/轴/题注位置，`uncertainty` 建议给 `sigma`、`unit`、`note`。
- `direct` 所引证据必须含印刷文字 `text` 或 `quote`；`inferred` 由像素或题注推导；`undetermined` 的 `value` 必须为 `null` 且写 `reason`，若填数字会被判为编造。
- `recompute` 声明可从读数表重算的量，`figaudit.audit_result` 逐条计算并比对。支持：`axis_scale`（`axis`）、`axis_value`（`axis`、`px`）、`bar`（`name`）、`bar_error`（`name`、`bound`: `upper`/`lower`）、`scale_measure`（`item`）、`peak`（`series`、`field`: `x`/`y`、`rank` 从 1 起）、`trend`（`series`）、`point`（`series`、`index`、`field`）。
- `evidence` 每项有唯一 `id`、`locator`，建议带 `figure`/`panel`（缺失为 warning）与 `kind`；`uncertainty`、`missing`、`changes` 为记录列表；`verification` 记录自查结果。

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
| `required_answer_missing` | error | 缺少必答 ID |

容差：先按单位表把声明换算到重算值的单位（数值用 `convert_unit`，不确定度用 `convert_delta`），再要求 `|claimed − expected| ≤ max(2.5·max(σ_expected, σ_claimed), 0.005·|expected|, 1e-9)`。例如 `1.68 um` 与重算值 `1680 nm` 等价通过；把 `nm` 写成 `s` 报 `unit_incompatible`；依赖 `ambiguous_scale`/`series_unusable` 面板的数值声明报 `uncalibrated_source`。

命令退出码：`audit` 无 error 级问题返回 0，有则返回 3；输入错误返回 2。`verification` 中记录 `checked`（答案数）、`issues`、`recomputed`、`ok`、`method`。

## 4. 修订 v2 与缺口

每例必做对象是该例给出的 1 张原图片及全部原表。没有给出像素或表格的其他图注、面板只能写入 `missing` 说明缺口（例如“题注提到的补充图未提供像素读数”），不得构造数据，也不视为隐藏任务。部分完成时在 `status_reason` 与 `missing` 中说明限制；仍应提交全部必答 ID，无法回答者用 `undetermined`。

## 5. 文件与运行卫生

交付文本用 UTF-8（无 BOM）、LF 换行，JSON 以 `indent=2` 稳定排序写出；脚本只用 Python 3.10+ 标准库，离线确定性运行。运行时加 `-B` 避免在技能目录产生 `__pycache__`；测试只在临时目录写文件。所有示例均为自造虚构材料，不代表官方评分。
