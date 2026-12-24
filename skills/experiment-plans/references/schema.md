# 输出契约与字段说明

## 1. 输入 `case.json` 的识别规则

`inspect` 与 `solve` 使用键名启发式递归提取，不要求固定 schema；`inspect` 会打印实际识别结果供核对。

| 概念 | 识别方式 |
| --- | --- |
| `case_id` | 顶层 `case_id`/`id`，否则递归查找 `case_id` |
| 目标 | `objective`/`goal`/`research_goal`/`question`/`task` 等字符串 |
| 候选方案 | 递归列表项或字典值，具备 ≥3 个方案特征键且含 `parameters`/`steps`/`controls`/`hypotheses`/`variables` 之一 |
| 资源/价格/排期契约 | 递归列表中带 `price`/`unit_cost`/`stock`/`available_hours`/`booked_hours`/`bookings`/`capacity_hours` 等键的对象；按 `id`/`name` 合并 |
| 预算/时间上限 | `budget`/`budget_cap`/`max_cost`/`cost_cap` 等；`time_cap_hours`/`max_hours`/`deadline_hours`/`lab_hours`/`time_limit` 等（`days` 按 1 天 = 8 实验小时折算并记入假设）；只接受数值、「数值 + 单位/币种」及带「不超过/at most/≤」前缀或「含税/total」等后缀的简洁取值，也支持 `{"value": 6}`、`{"hours": 30}`、`{"minutes": 180}` 字典值与「预算上限/总时间上限/最少样本量」中文键；含 `bookings`/`slots` 的契约同层上限照常识别；叙述性文本与日期字符串被忽略；键名含 `minute`/`second`/`incubat`/`cycle`/`reaction`/`read`/`scan`/`wash`/`step`/`min`/`sec`/`ms` 等参数语义时不按小时上限解读；`output_contract` 子树不参与上限、参数域、资源与来源扫描 |
| 有限参数域 | `domains`/`parameter_domains`/`allowed_values`/`finite_domains`/`levels`/`grid` 下的字典（参数名 → 取值列表）或 `{name, allowed/values/choices}` 列表；候选方案内部参数自带的 `allowed` 列表不参与全局域扫描 |
| 来源 | 带 `id`/`title` 且有 `quote`/`text`/`excerpt`/`locator`/`page`/`path`/`lines` 的列表项；字典映射只在来源类容器（`sources`/`references`/`evidence`/`citations`/`literature`/`documents`/`attachments` 等，或带上述定位字段的条目）中收集，容器中的纯字符串条目也会按路径收作来源；跳过 `output_contract`/`resources`/`domains`/`plans` 等子树；`quote` 截断到 4000 字符 |
| `output_contract` | 顶层或嵌套的 `output_contract`/`required_output`/`output_schema`（字典字段说明、字段名列表，或 `{"fields": {...}}` 包装） |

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
  "decision_criteria": ["how the readout is interpreted / acceptance rule"],
  "sample_size": 120,
  "min_samples": null,
  "extra_fields": []
}
```

输入字段别名：`hypothesis/hypotheses`、`variables/factors`、`controls/control_groups`、`equipment/devices`、`materials/reagents/consumables`、`steps/protocol`、`parameters/params`、`risks/risk_register/failure_modes`、`decision_criteria/acceptance_criteria/success_criteria/decision_rules/judgment_criteria/criteria`（中文键 `判读标准/判定标准/验收标准/成功标准/判定规则` 等也识别）、`duration_min/duration/minutes`（或 `duration_hours/duration_h/fixed_hours` 按 ×60 折算分钟）、`duration_min_per_sample/per_sample_min`（或 `per_sample_hours/hours_per_sample`）、`qty_per_sample/per_sample_qty`、`per_sample`（布尔时配合 `qty`）、参数级 `allowed` 列表。字典形式的列表（如 `parameters: {温度: 37}`）也接受；假设/判读标准字典里的 `id`、`source`、`locator` 等元数据键不会当作正文。最小样本量识别 `min_samples/min_sample_size/min_samples_per_plan/min_n` 等，不会把 `min_sample_volume` 误读为样本量下限。

## 3. `result.json` 顶层结构 `ep.result.v1`

| 字段 | 说明 |
| --- | --- |
| `case_id` | 保留输入标识 |
| `status` | `complete` / `partial` / `needs_input` / `failed` |
| `objective` | 输入目标文本（若有） |
| `inputs_observed` | 输入顶层键、识别数量、warnings、assumptions；命令行 `solve` 另附 `input_files`（同目录文件名与大小，供逐一核对实际输入文件内容） |
| `sources` | 规范化来源定位（id、title、locator、excerpt 800 字符、quote 上限 4000 字符、locator_path） |
| `resource_contract` | 预算/时间上限、货币、规范化资源列表、`has_resource_contract` |
| `domains` | 有限参数域 |
| `candidate_audits` | 每个候选：`plan_id`、路径、原始得分、要素状态、缺陷列表、可行性摘要 |
| `selected_candidate` | 选中方案 ID、原始得分与理由 |
| `revised_plan` | 修订后的规范化方案（含 `derived_from`、`revision`） |
| `changes` | 每条：`code`、`element`、`location`、`before`、`after`、`reason`、`evidence`、`auto_fixed`、`needs_confirmation` |
| `validation` | `rubric_score`、`element_status`、`remaining_defects`、`feasibility`（成本/时间/设备/库存/约束明细）、`checks`（含 `sample_size_meets_min`、`decision_criteria_present`）、`infeasible` |
| `confirmations` | 安全、伦理、设备可用性、专家确认（含缺失判读标准、自动补对照/自动改参数）、资源契约缺口、不可行约束、规划边界声明，含 `blocking_for_execution` |
| `uncertainty` | 诚实的不确定性字符串列表 |
| `output_contract_fields` | 按 `output_contract` 字段映射出的字典（同时以同名字段放在顶层） |
| `contract_mapping_notes` | 未能自动映射的契约字段及说明 |
| `generated_by` | 工具名、版本、schema |

## 4. `output_contract` 字段映射

`apply_output_contract` 先把字段名规范化，再按精确别名与子串匹配：`case_id`/`id` → 标识；`plan_id`/`revised_plan_id` → 修订方案 id；含 `plan`（非 candidate/audit/change/select/id/valid/verif/check/compar/rank/diff/history/version/risk/confirm/uncertain/decision/criteri/status）→ `revised_plan`（`revision_plan` 仍映射修订方案；`plan_audit` → `candidate_audits`，`plan_validation` → `validation`，`plan_changes` → `changes`，`plan_comparison` → `{ranking, candidate_audits}`）；含 `chang`/`revis`/`diff` → `changes`；`comparison` 及含 `compar` 的字段 → `{ranking, candidate_audits}`，`version_history`/`revision_history` → 候选审计与变更；含 `candidate`/`audit`/`rank` → `candidate_audits`；含 `valid`/`check`/`verif` → `validation`（`feasibility`/`remaining_defects`/`checks`/`element_status` 取对应子项）；含 `confirm`/`uncertain` → 确认与不确定性（`safety`/`safety_confirmations`、`ethics`、`expert_confirmations` 及组合字段按命中的全部分类过滤）；含 `source`/`evidence`/`reference`/`citation` → `sources`；含 `risk` → 修订方案风险；`decision_criteria`/`decision_rules`/`acceptance_criteria`/`success_criteria`/`interpretation` 或含 `decision`/`criteri`/`acceptance` → `revised_plan.decision_criteria`；`assumptions` → 假设列表；`limitations`/`gaps` → 不确定性与映射说明；`rationale`/`justification` → 选择理由与变更；`status` → 状态；`summary`/`explain` → 摘要；含 `resource`/`contract`/`budget`/`cost`/`time`/`schedule`/`constraint` → 资源契约与可行性；`hypothesis`/`variables`/`controls`/`equipment`/`materials`/`steps`/`parameters`/`sample_size` → 修订方案对应字段；否则与 `result` 同名键精确匹配；中文字段名（如「最终方案」「判读标准」「状态」「来源」）按中文关键词表映射；仍无匹配的字段置 `null` 并记录到 `contract_mapping_notes`，只在实际材料给出依据时补齐。

## 5. `verify` 复核项

`verify result.json case.json` 重新加载并独立复算（先按规范结构归一化 `revised_plan`：`"24 samples"` 解析为 24、`"37 °C"` 与数值域 37 等价，避免仅因键名别名或单位字符串误报）：

1. JSON 可解析、`case_id` 与输入一致、`status` 取值合法（`complete`/`partial`/`needs_input`/`failed`）、`revised_plan` 存在且六要素键齐全；`needs_input` 结果须带 `needs_input=true` 骨架。
2. `output_contract` 中每个字段都出现在 `result.json` 顶层（值允许为 `null`，但必须记录映射说明）。
3. `uncertainty` 为非空列表；`confirmations` 为非空列表且至少含一条 `category=safety` 的安全确认项。
4. 预算：`c_fix + c_var × n ≤ cap`（当上限与成本完整已知）；`status!=complete` 且 `validation.infeasible` 已声明不可行时越界只记建议项（`advisory=true`）。
5. 时间：`T(n)/60 ≤ time_cap_hours`（当上限已知且步骤时长完整）；不可行声明下的越界同上只记建议项。
6. 设备机时与可用状态：每台设备累计占用 ≤ 剩余可用机时（不可行声明下越界只记建议项）；契约中标注不可用（unavailable/expired/maintenance 等）的设备始终报错。
7. 库存：每项材料需求 ≤ 库存（不可行声明下越界只记建议项）。
8. 参数：每个数值参数在有限域内、在 `allowed` 列表内、在所属设备量程内（越界记错误）；无域且无 `allowed` 的非数值字符串参数仅记建议项（`advisory=true`），不算错误；`sample_size` 在有限域内。
9. 样本量下限：`sample_size < min_samples` 在 `status=complete` 或未声明不可行时记错误；`partial` 且 `validation.infeasible` 非空时只记建议项并在 `detail` 说明。
10. 状态一致性：`status=complete` 时不得存在 major/blocking 剩余缺陷；`decision_criteria` 缺失只记建议项（`decision_criteria` check，`advisory=true`）。

任一项错误输出可读原因并以非零退出码结束；标记 `advisory=true` 的建议项只提示、不单独导致失败；`verify` 不修改文件。
