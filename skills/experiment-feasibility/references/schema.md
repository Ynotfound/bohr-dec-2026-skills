# 输入识别与输出契约

本文件说明 `scripts/review.py` 如何把 `/input/case.json` 归一化为 `fr.case.v1`，以及 `result.json` 的字段结构与 `output_contract` 映射。键名识别采用规范化别名启发式（大小写、空格、连字符与下划线不敏感）；`inspect` 会打印实际识别结果，识别不到的字段进入 `warnings`，绝不静默丢弃。

## 1. 输入字段识别

| 概念 | 识别键（别名取并集） |
| --- | --- |
| `case_id` | 顶层 `case_id` / `caseId` / `id` / `input_id` / `request_id`，否则递归首个 `case_id` |
| 目标与标题 | `title`、`objective` / `goal` / `research_goal` / `question` / `task` |
| 来源 | `sources` / `references` / `literature` / `evidence`；列表项或映射（映射键补作 `id`）；字段 `id`、`title`、`quote`/`citation`/`text`/`excerpt`/`content`、`locator`/`path`/`page`/`lines`/`url`/`section`/`file`。仅当 `file`/`path`/`source_path` 明确指向本地文件（排除 URL、`doi:`、`10.xxxx/` 标识）时才尝试读取：可解码文本记 `file_read=true` 并作为引文；二进制文件（PDF/DOCX/图片等扩展名，或 PDF 头/NUL 字节/替换字符过多）记 `file_binary=true`，只保留定位、不抽取文本也不算缺失；本地文件不存在记 `file_ref` 与 `file_missing=true`（进入顶层 `source_gaps`，个别缺失不降级）；引文超过 4000 字符截断并标记 `quote_truncated=true` |
| 资源契约 | 含 `resource_contract` / `resource_contracts` / `resources` / `resource_catalog` / `equipment_catalog` / `materials_catalog` / `inventory` / `supplies` / `price_list` 及拆分契约 `price_contract` / `price_contracts` / `pricing_contract` / `price_catalog` / `prices` / `booking_contract` / `booking_contracts` / `booking_calendar` / `equipment_bookings` / `resource_bookings` / `availability_contract` / `capacity_contract` 的容器；容器内可用 `resources`/`items`/`entries`/`records`/`list`/`catalog`/`equipment`/`materials` 包装，映射容器键补作 `id`（数值映射按键名与路径分别解释为价格、已订机时或库存，币种/备注/上限等元数据跳过）；并递归查找带 `price`/`stock`/`available_hours`/`booked_hours`/`bookings`/`lead_time_days` 的资源对象，按 `id`/`resource_id`/`equipment_id`/`material_id` 合并（拆分契约可补全名称与 `kind`）；资源关键字段别名见 §2；重复 `id` 条目若价格/库存/状态/机时/货期/量程出现冲突取值，保留首值并在资源记录 `merge_conflicts`，汇总到顶层 `contract_conflicts` 与 warnings |
| 上限与全局参数 | `budget_cap`/`budget_ceiling`/`max_cost`/`cost_cap`/`budget`/`budget_limit`；`time_cap_hours`/`time_budget_hours`/`max_hours`/`time_limit_hours`/`bench_hours_cap`/`time_limit`；`deadline_days`/`deadline_in_days`/`max_days`/`deadline_day`/`project_days`（`deadline_*` 含 day/limit/cap 的宽松匹配，排除 date）；`min_samples`/`min_sample_size`；`sample_availability`/`sample_pool`/`available_samples`/`samples_available`；`currency`；`hours_per_day`；`order_day`；`start_date`/`deadline_date`（ISO 日期可换算为天）；数值字段可为整数、分数字符串或带 `hours`/`days`/`count`/`quantity` 键的字典 |
| 有限参数域 | `parameter_domains` / `domains` / `allowed_values` / `finite_domains` / `levels` / `grid`：字典“参数名→取值列表”或 `{name, allowed/values/domain}` 列表；也支持 `{min, max, step, unit}`（按步长展开为枚举值）与带单位文本（如 `30 min`），域可带 `unit` |
| 候选方案 | 键 `candidate_plans` / `plans` / `plan_versions` / `versions` / `candidates` / `alternatives` 下的列表或映射（映射键补作 `plan_id`）；否则递归查找具 ≥3 个方案特征键的对象。按 `version` 数值排序（缺失保持原序）；方案可声明 `required_approvals`（字符串列表或单个字符串） |
| 审批 | 键 `approvals` / `approval` / `ethics` / `safety` / `permits` / `regulatory` / `compliance` 下的条目（映射键补作 `id`，也支持内嵌条目检测），或含 `status`+`lead_days`/`documents`/`required_for` 的对象。条目字段：`id`、`type`/`approval_type`、`name`、`status`、`lead_days`/`lead_time_days`/`processing_days`、`valid_days`/`valid_for_days`/`validity_days`、`required_for`（字符串、列表或 `{资源: 说明}` 字典；字符串按逗号/分号/顿号拆分）、`documents` |
| `output_contract` | 顶层或嵌套的 `output_contract` / `required_output` / `output_schema` / `output_fields` / `required_fields`；支持“字段→说明”字典、字段名列表、`{name, desc}` 对象列表，以及外层包装 `fields`/`required_fields`/`properties`/`keys`/`items`/`schema`/`output_fields`（自动解包为字段映射） |

## 2. 资源对象归一化

| 字段 | 说明 |
| --- | --- |
| `id` / `name` | `id`/`resource_id`/`equipment_id`/`material_id`/`code`/`key`/`resource`，`name`/`title`/`label` |
| `kind` | `equipment` / `material` / `sample` / `service`；缺省时按字段推断（量程、机时、按小时计费→设备；库存、危害、`control_role`→材料） |
| `range`, `range_unit` | 量程 `[lo, hi]`（`range`/`range_spec`/`range_min`+`range_max`），单位 `range_unit`/`unit_of_range` |
| `price`, `price_unit` | `price`/`unit_price`/`cost`/`rate`/`hourly_rate`/`rate_per_hour`/`price_per_hour`/`daily_rate`/`price_per_day`/`cost_per_hour`/`cost_per_unit`/`list_price`；数值可为数字或带数量键的字典；计费单位 `per_hour` / `per_day` / `per_unit`（可按键名推断，材料默认按单位计数，设备缺省按 `per_hour`，均记入假设）。`per_day` 设备费率按 `price / hours_per_day` 折算小时费率；未显式给出计费单位时，可从 `unit`/`units`/`per`/`unit_name` 中带 per/hour/day/unit/sample 等单位语义的文本推断，中文“小时/天”同样识别 |
| `stock` | 现库存（`stock`/`on_hand`/`quantity`/`inventory`/`qty`/`count`，可为数字或 `{"quantity": n}` 等字典）；缺省时库存无法核对 |
| `status` | 统一映射：`available` / `out_of_stock` / `unavailable` / `needs_purchase` / `outsourced` / `unknown` |
| `available_hours`, `booked_hours`, `bookings` | 设备可用机时与已预订机时；`available_hours` 支持 `available_time`/`capacity_hours` 等别名与 `{hours: n}`，`bookings` 可为 `{start:"09:00",end:"11:00"}`、`{start_time:"2026-01-01T08:00",end_time:"2026-01-01T10:00"}`（跨夜按次日）、数值时刻（如 `start: 8, end: 10`）、`{hours: n}`、`{duration: "90 min"}` 或 `{minutes: 45}`；拆分预约契约中的单条记录（含 `resource_id`/`equipment_id` 与 start/end 或 duration）直接换算为已订机时；免费机时 = `available_hours − max(booked_hours, bookings 合计)` |
| `lead_time_days` | 采购/到货周期（天，别名 `lead_days`/`delivery_days`/`procurement_days`，支持 `{days: n}`），仅当需要采购时影响排期 |
| `hazard`, `control_role`, `control_purpose`, `substitute`, `storage_condition`, `procurement_required` | 安全触发、对照用途、替代料（`substitute`/`substitute_id`/`alternative`）、保存条件、强制采购标记（均支持常见同义键） |

## 3. 方案归一化 `fr.plan.v1`

```json
{
  "schema": "fr.plan.v1",
  "plan_id": "string", "version": "number|string|null", "title": "string|null", "path": "candidate_plans[0]",
  "hypothesis": ["..."],
  "variables": [{"name": "", "role": "independent|dependent|confounder|unspecified", "unit": null, "method": null, "range": null}],
  "controls": [{"name": "", "type": "negative|positive|other", "purpose": null, "material": null}],
  "equipment": [{"id": "", "name": "", "model": null, "range": null, "range_unit": null}],
  "materials": [{"resource_id": "", "name": "", "qty_per_sample": null, "fixed_qty": null, "price": null, "substitute": null}],
  "steps": [{"id": "", "name": "", "duration_min": null, "per_sample_min": null, "wait_days": 0, "wait_min": 0, "equipment": [], "parallel_group": null}],
  "parameters": [{"name": "", "value": null, "raw": "", "unit": null, "equipment": null, "basis": null, "group": null}],
  "risks": [{"mode": "", "criterion": null, "action": null, "stop_loss": null}],
  "sample_size": 48,
  "claims": {"estimated_cost": null, "estimated_hours": null, "estimated_days": null},
  "required_approvals": [],
  "order_day": null, "start_day": null, "notes": "", "text_truncated": false,
  "conflicts": [], "unstructured_text": false
}
```

常见别名：`variables/factors`、`controls/control_groups`、`equipment/devices`、`materials/reagents/consumables`、`steps/protocol`、`parameters/params`、`risks/risk_register/failure_modes`、`sample_size/n_samples/total_samples`；角色支持 `independent/dependent/confounder/control/predictor/explanatory/feature/exposure`，对照类型支持 `negative/positive/standard/standard_标准/空白/溶剂` 等。材料数量：`qty_per_sample`/`per_sample_qty`/`qty_each`/`quantity_per_sample`（每样本）与 `fixed_qty`/`batch_qty`（固定）；`per_sample: true` 配合 `qty` 视为每样本，未标注时 `qty` 默认按每样本处理并记假设。步骤时长 `duration_min`/`duration`/`minutes`/`time_min` 与 `duration_hours`/`duration_minutes`/`duration` 字典（带 `unit`/`hours`/`minutes` 自动换算），`per_sample_min`/`per_sample_minutes`/`min_per_sample`/`per_sample_hours`；等待 `wait_days`/`wait_hours`/`wait_min`/`wait`（数值或字典）。步骤 `equipment` 可为 ID 字符串或 `{id/name}` 对象；参数可为字典 `{名称: 值}` 或列表；`"37 degC"` 会拆出数值与单位。

自相矛盾检测：`group`/`arm`/`condition`/`treatment`/`stage`/`phase`/`step`/`timepoint`/`cohort`/`branch` 归一为参数限定组 `group`；同一 `(参数名, group)` 内重复出现且换算后取值冲突（同量纲单位换算后相等不算冲突，量纲不同或文本与数值混用不算冲突），以及 `sample_size` 字段与参数表中的 `sample_size`/`n_samples`/`total_samples` 取值不一致（带 per group/per arm/each group/每组 语义或带 `group` 限定的不计入）时，写入计划 `conflicts` 并由引擎生成 `X1`（major/fail）；纯文本方案的 `conflicts` 为空。`text` 超过 120000 字符时截断并标记 `text_truncated=true`（`notes` 等短文本按 4000 字符截断）。

## 4. `result.json` 顶层结构 `fr.result.v1`

| 字段 | 说明 |
| --- | --- |
| `case_id`, `status`, `title`, `objective` | 输入标识、整体状态 `complete/partial/needs_input/failed`、标题与目标 |
| `inputs_observed` | 顶层键、识别计数、`warnings`、`assumptions` |
| `sources` | 归一化来源定位（`id`、`title`、`locator`、`quote`、`file_read`、`file_ref`、`file_missing`、`file_binary`、`quote_truncated`） |
| `source_gaps` | 引用文件缺失的来源（`id`、`locator`、`file_ref`）；仅当所有来源既无引文也无可读文件时整体状态降为 `partial`，个别缺失仍为 `complete` 并写入 `uncertainty` |
| `resource_contract` | 上限、货币、资源列表、`found`、`note` 与重复条目冲突 `duplicate_conflicts` |
| `parameter_domains` | 归一化有限参数域（原值列表 `raw`/数值、`unit` 与 `locator`；`min/max/step` 已按步长展开） |
| `approvals` | 审批条目、触发项与保守假设 |
| `plan_reviews` | 每个候选方案：`plan_id`、`version`、`verdict`、`category_status`、`findings`、`arithmetic`、`conditions`、`blockers`、`missing_info`、`confirmations`、`uncertainty`、`evidence_refs` |
| `version_comparison` | 排序、逐对版本的 `resolved`/`introduced`/`persistent`、`regressions`、`arithmetic_delta`、`latest_is_best` |
| `selected_version` | 推荐版本 ID、理由、是否最新版本 |
| `overall_verdict` | 被选版本的裁决；无选中版本时为 `null` |
| `feasibility_summary` | 每版成本/工时/排期/最大样本量摘要 |
| `validation` | `fr.validation.v1` 校验汇总：`per_plan`（各方案 `budget`/`time_cap`/`deadline`/`sample_size`/`equipment`/`materials`/`parameters` 的 `status` 与关键精确值）、`hard_failures`、`all_hard_constraints_ok`；`failed` 结果含空占位 |
| `findings` / `blockers` / `conditions` / `missing_info` | 跨版本聚合索引 |
| `approvals` | 审批条目与跨版本触发摘要 |
| `confirmations` | 安全、伦理、设备可用性、专家确认项与规划边界声明 |
| `uncertainty`, `limitations` | 诚实的不确定性字符串列表与能力边界 |
| `output_contract_fields`, `contract_mapping_notes` | `output_contract_fields` 为“契约字段 → 结果顶层键名”引用映射（未映射/由 Agent 补齐时为实际值）；`contract_mapping_notes` 记录每字段的 `mapped_to` 与说明 |
| `notes` | 给评审的摘要文本 |
| `generated_by` | 工具名、版本、schema |

`inspect` 还会输出 `source_gaps`、`contract_conflicts`、`input_bytes` 供运行前检查；`contract_conflicts` 与 `input_bytes` 属于加载期信息，不写入 `result.json` 顶层（冲突与缺口会进入 `uncertainty`/`limitations`，冲突另见 `resource_contract.duplicate_conflicts`）。

## 5. `output_contract` 字段映射

`apply_output_contract` 先按结果核心字段精确匹配（`overall_verdict`、`status`、`plan_reviews` 等同名核心键直接命中），再按规范化名字符串与关键词匹配，优先级从高到低为：

1. `case`+`id`/`编号`/`标识`/`案例编号` 或 `input_id`/`request_id` → `case_id`
2. `main_result`/`primary_result`/`overall_result`/`主结果`/`主要结果`/`核心结果` → `selected_version_detail`
3. `compar`/`delta`/`change`/`rank`/`diff`/`regression`/`回归`/`比较`/`差异`/`变化`（排除 `exchange`）→ `version_comparison`；`condition`/`条件` → `conditions`；`block`/`阻塞` → `blockers`；`finding`/`issue`/`defect`/`发现`/`问题`（排除 `tissue`）→ `findings`
4. `confirm`/`确认` → `confirmations`；`uncertain`/`unknown`/`unresolved`/`open_question`/`follow_up`/`待确认`/`不确定` → `uncertainty`；`limitation`/`boundary`/`disclaim`/`局限`/`限制`/`边界`/`免责` → `limitations`
5. `valid`/`verif`/`recomput`/`self_check`/`selfcheck`/`validation`/`校验`/`复核`/`自查`/`验证`（排除 `source`）→ `validation`
6. `source`/`evidence`/`citation`/`locator`/`来源`/`证据`/`定位`（排除 `resource`）→ `sources`；`parameter`/`domain`/`参数`/`域` → `parameter_domains`
7. `approval`/`ethic`/`safety`/`审批`/`伦理`/`安全` → `approvals`（如 `approval_status` 归此，不归 `status`）
8. `risk`/`风险` → `risks`（如 `risk_assessment` 归此，不归 `plan_reviews`）
9. `select`/`chosen`/`recommend`/`推荐`/`结论` → `selected_version`
10. `status`/`状态` → `status`（如 `feasibility_status` 归此，不归 `feasibility_summary`）
11. `verdict`/`decision`/`conclusion`/`裁决`/`判定`/`决定` → `overall_verdict`（如 `review_verdict`、`final_verdict` 归此）
12. `review`/`audit`/`assess`/`candidate`/`plan`/`check`/`category`/`assumption`/`variable`/`hypothesis`/`control`/`七类`/`检查`/`审查`/`评估`/`方案`/`计划`/`假设`/`变量`/`对照`（排除 `explanation`/`plant`/`implant`/`planet`）→ `plan_reviews`
13. `resource`/`contract`/`constraint`/`budget`/`inventory`/`capabil`/`equipment`/`material`/`supply`/`stock`/`sample`/`plant`/`作物`/`植株`/`资源`/`契约`/`约束`/`上限`/`预算`/`设备`/`材料`/`耗材`/`库存`/`机时`/`样本` → `resource_contract`
14. `cost`/`time`/`schedul`/`arithmetic`/`feasib`/`成本`/`时间`/`排期`/`可行` → `feasibility_summary`
15. `summary`/`note`/`explain`/`explan`/`摘要` → `notes`
16. 仍无匹配则置 `null` 并写入 `contract_mapping_notes`，由执行 Agent 按材料补齐。

映射结果：已映射字段在 `result[field]` 写入顶层同名键的值，并在 `output_contract_fields[field]` 记录来源键名（如 `"status"`）；未映射字段 `result[field]` 与 `output_contract_fields[field]` 均为 `null`，Agent 补齐时把实际值写入 `output_contract_fields[field]`。`result.json` 以紧凑单行 JSON 写出（`separators=(",", ":")`，无缩进），减少评测读取与传输开销。

## 6. `verify` 复核项

`verify result.json case.json` 不信任 `result.json` 中的结论，而是重新加载 `case.json` 独立复算：

1. JSON 可解析、`case_id` 与输入一致、`status` 合法且与复算一致。
2. `output_contract` 每个字段都出现在 `result.json` 顶层。映射字段：顶层值须等于 `mapped_to` 指向的顶层键的值、该键值须等于引擎重算值，且 `output_contract_fields[field]` 引用须等于 `mapped_to`（三者不一致分别报 `differs from result[key]`、`differs from recomputed key value`、`reference differs from mapped key`）；未映射字段值为 `null` 时必须记录说明；Agent 补齐的未映射字段：顶层值与 `output_contract_fields[field]` 的实际值一致。重算一致性允许**受限增量补充**：`uncertainty`/`limitations` 可追加条目（引擎条目须原样保留），`confirmations` 可追加新对象（引擎对象字段须保留且相等），`sources` 按 `(id, locator)` 匹配引擎条目（引擎条目各字段须保留相等，额外说明字段允许；引擎 `quote` 为空时可由 Agent 填入，非空时结果 `quote` 须以引擎引文为前缀，可随后追加核对说明）；改写/删除引擎条目或修改引文正文仍报错。
3. 每个候选版本的 `verdict` 与引擎复算一致；`arithmetic` 的 `cost_total_exact`、`time_hours_exact`、`max_n`、`finish_day_exact`、`binding` 与复算一致；阻塞/重大 `findings` 的键集合一致；顶层 `overall_verdict` 与 `source_gaps` 也与复算一致；`validation` 由引擎生成，若输出契约映射到 `validation` 则按第 2 条与重算值比对。
4. 状态一致性：`status=complete` 时不得存在关键未知或 `insufficient_information` 版本；`needs_input` 时不得含已识别方案；`failed` 仅用于输入无法读取或解析。
5. 任一失败输出可读原因并以非零退出码结束；`verify` 不修改文件。

## 7. 资产与示例

- `assets/case_template.json`：最小输入模板（虚构的酶抑制剂 IC50 案例，2 个版本，7 个契约字段），可被 `load_case` 直接读取；运行结果为 `v1-range=infeasible`（`P1:substrate_um`）、`v2-validated=conditionally_feasible`（`A0` 待批审批），`selected_version=v2-validated`，`status=complete`。
- `assets/example_output.json`：`example_only=true` 的示意输出片段，取自虚构演示 `assets/demo_case.json` 的 `result.json`，注明“不代表官方评分结果”，只说明字段结构，不是完整 `result.json`。
- `assets/demo_case.json` 与 `assets/demo_truth.json`：3 个版本的水培菠菜合成演示案例与真值，供 `demo` 对照使用。
- 版本 1.3.0：`result.json` 为紧凑单行 JSON（演示 92,170 字节，约 90 KB，含 `validation` 汇总），`output_contract_fields` 为引用映射；`run` 的标准输出摘要含 `result_bytes` 与 `unmapped_fields`。
