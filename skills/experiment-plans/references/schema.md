# 输出契约与字段说明

## 1. 输入 `case.json` 的识别规则

`inspect` 与 `solve` 使用键名启发式递归提取，不要求固定 schema；`inspect` 会打印实际识别结果供核对。

| 概念 | 识别方式 |
| --- | --- |
| `case_id` | 顶层 `case_id`/`id`，否则递归查找 `case_id` |
| 目标 | `objective`/`goal`/`research_goal`/`question`/`task` 等字符串 |
| 候选方案 | 递归列表项或字典值，具备 ≥3 个方案特征键且含 `parameters`/`steps`/`controls`/`hypotheses`/`variables` 之一 |
| 资源/价格/排期契约 | 递归列表中带 `price`/`unit_cost`/`stock`/`available_hours`/`booked_hours`/`bookings`/`capacity_hours` 等键的对象；按 `id`/`name` 合并 |
| 预算/时间上限 | `budget`/`budget_cap`/`max_cost`/`cost_cap` 等；`time_cap_hours`/`max_hours`/`deadline_hours`/`lab_hours`/`time_limit` 等（`days` 按 1 天 = 8 实验小时折算并记入假设） |
| 有限参数域 | `domains`/`parameter_domains`/`allowed_values`/`finite_domains`/`levels`/`grid` 下的字典（参数名 → 取值列表）或 `{name, allowed}` 列表 |
| 来源 | 带 `id`/`title` 且有 `quote`/`text`/`excerpt`/`locator`/`page`/`path`/`lines` 的列表项或映射 |
| `output_contract` | 顶层或嵌套的 `output_contract`/`required_output`/`output_schema`（字典字段说明或字段名列表） |

无法映射的契约字段仍保留在 `context.warnings` 与结果的 `uncertainty` 中；不静默丢弃。

## 2. 规范化方案 `ep.plan.v1`

```json
{
  "schema": "ep.plan.v1",
  "plan_id": "string",
  "version": "raw value or null",
  "title": "string or null",
  "hypothesis": ["statement"],
  "variables": [{"name": "", "role": "independent|dependent|confounder|raw", "unit": null, "method": null, "range": null}],
  "controls": [{"name": "", "type": "negative|positive|other", "purpose": null, "material": null, "origin": "optional", "needs_confirmation": false}],
  "equipment": [{"id": "", "name": "", "model": null, "range": [lo, hi], "range_unit": null, "rate": null, "available_hours": null, "booked_hours": null}],
  "materials": [{"id": "", "name": "", "resource_id": null, "unit": null, "per_sample_qty": 1.0, "fixed_qty": null, "price": null, "stock": null, "status": null, "substitute": null}],
  "steps": [{"id": "", "name": "", "duration_min": 30, "per_sample_min": 2, "equipment": null, "parallel_group": null, "parameter_refs": []}],
  "parameters": [{"name": "", "value": 37, "unit": "degC", "allowed": null, "equipment": null, "basis": null}],
  "risks": [{"mode": "", "criterion": null, "action": null, "stop_loss": null}],
  "sample_size": 120,
  "min_samples": null,
  "extra_fields": []
}
```

输入字段别名：`hypothesis/hypotheses`、`variables/factors`、`controls/control_groups`、`equipment/devices`、`materials/reagents/consumables`、`steps/protocol`、`parameters/params`、`risks/risk_register/failure_modes`、`duration_min/duration/minutes`、`duration_min_per_sample/per_sample_min`、`qty_per_sample/per_sample_qty`、`per_sample`（布尔时配合 `qty`）。字典形式的列表（如 `parameters: {温度: 37}`）也接受。

## 3. `result.json` 顶层结构 `ep.result.v1`

| 字段 | 说明 |
| --- | --- |
| `case_id` | 保留输入标识 |
| `status` | `complete` / `partial` / `needs_input` / `failed` |
| `objective` | 输入目标文本（若有） |
| `inputs_observed` | 输入顶层键、识别数量、warnings、assumptions |
| `sources` | 规范化来源定位（id、title、locator、摘录） |
| `resource_contract` | 预算/时间上限、货币、规范化资源列表、`has_resource_contract` |
| `domains` | 有限参数域 |
| `candidate_audits` | 每个候选：`plan_id`、路径、原始得分、要素状态、缺陷列表、可行性摘要 |
| `selected_candidate` | 选中方案 ID、原始得分与理由 |
| `revised_plan` | 修订后的规范化方案（含 `derived_from`、`revision`） |
| `changes` | 每条：`code`、`element`、`location`、`before`、`after`、`reason`、`evidence`、`auto_fixed`、`needs_confirmation` |
| `validation` | `rubric_score`、`element_status`、`remaining_defects`、`feasibility`（成本/时间/设备/库存/约束明细）、`checks`、`infeasible` |
| `confirmations` | 安全、伦理、设备可用性、专家确认、规划边界声明，含 `blocking_for_execution` |
| `uncertainty` | 诚实的不确定性字符串列表 |
| `output_contract_fields` | 按 `output_contract` 字段映射出的字典（同时以同名字段放在顶层） |
| `contract_mapping_notes` | 未能自动映射的契约字段及说明 |
| `generated_by` | 工具名、版本、schema |

## 4. `output_contract` 字段映射

`apply_output_contract` 按字段名规范化后的子串匹配：`case_id` → 标识；含 `plan`（非 id/change/audit/select）→ `revised_plan`；含 `chang`/`revis` → `changes`；含 `candidate`/`audit`/`compar`/`rank` → `candidate_audits`；含 `valid`/`check`/`verif` → `validation`；含 `confirm`/`uncertain` → 确认与不确定性；含 `source`/`evidence`/`reference` → `sources`；含 `risk` → 修订方案风险；`status` → 状态；`summary`/`explain` → 摘要；含 `resource`/`contract`/`budget`/`cost`/`time`/`schedule`/`constraint` → 资源契约与可行性；否则与 `result` 同名键精确匹配；仍无则置 `null` 并记录到 `contract_mapping_notes`，由执行 Agent 按实际材料补齐。

## 5. `verify` 复核项

`verify result.json case.json` 重新加载并独立复算：

1. JSON 可解析、`case_id` 与输入一致、`revised_plan` 存在且六要素键齐全。
2. `output_contract` 中每个字段都出现在 `result.json` 顶层（值允许为 `null`，但必须记录映射说明）。
3. 预算：`c_fix + c_var × n ≤ cap`（当上限与成本完整已知）。
4. 时间：`T(n)/60 ≤ time_cap_hours`（当上限已知且步骤时长完整）。
5. 设备机时：每台设备累计占用 ≤ 剩余可用机时；契约中不可用设备无占用。
6. 库存：每项材料需求 ≤ 库存。
7. 参数：每个数值参数在有限域内、在所属设备量程内；`sample_size` 在有限域内。
8. 状态一致性：`status=complete` 时不得存在 major/blocking 剩余缺陷。

任一项失败输出可读原因并以非零退出码结束；`verify` 不修改文件。
