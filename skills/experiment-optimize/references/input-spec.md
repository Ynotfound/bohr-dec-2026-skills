# 输入字段与 spec override 参考

本文件说明 `case.json` 的推荐结构、可识别的别名、约束写法，以及 `spec.json` override 的合并规则。
规范化实现位于 `scripts/opt_normalize.py`；任何无法自动识别的约束都会记录到 `unsupported_constraints` 并在 `notes` 中给出 warning，不会被静默丢弃。

## 顶层字段

| 字段 | 别名示例 | 说明 |
| --- | --- | --- |
| `case_id` | caseId, id, 案例编号 | 结果中的案例标识；缺失时 verify 跳过该项 |
| `title` | name, 标题 | 报告标题 |
| `objective_text` | goal, aim, 目标文字 | 目标文字说明；响应公式放在 `response.expression` |
| `parameters` | params, variables, parameter_domains, decision_params, optimization_parameters, variable_domains, bounded_parameters, decision_parameter_domains, 参数 | 参数列表（见下） |
| `response` | metric, response_definition, response_model, response_spec, response_formula, objective_function, primary_response, response_metric, response_metrics, objective_metric, performance_metric, primary_metric, 响应 | 响应定义（表达式或历史拟合） |
| `resource` | resources, cost, budget, resource_contract, pricing_contract, cost_model, costestimate, price_items, pricing_items, cost_terms, 成本合同 | 成本与时间合同 |
| `constraints` | rules, restrictions, constraint_list, 约束 | 约束列表（可与下面两个拆分键并用） |
| `hard_constraints` | hard_rules, hard_limits, hard_requirements, mandatory_constraints, mandatory_rules | 拆分写法：强制为 hard |
| `soft_constraints` | soft_rules, preferences, preference_constraints, optional_constraints, soft_limits | 拆分写法：强制为 soft |
| `history` | records, runs, history_rows, experimental_records, run_history, previous_runs, past_runs, 历史 | 历史实验记录（替代模型用） |
| `candidate_plans` | plans, candidates, candidate_plan_versions, plan_versions, plan_candidates, plan_proposals, candidate_designs, versioned_plans, design_candidates, 候选方案 | 版本化候选方案 |
| `search` | search_plan, search_strategy, search_budget, staged_search, search_protocol, stop_criteria, stopping_rules | 搜索预算与轮次设置 |
| `output_contract` | output_fields, required_fields, required_output_fields, result_contract, outputs, output_requirements, output_schema, deliverable_fields, output_field_list | 输出字段合同 |
| `required_validation` | validation, validation_requirements, validation_checks, required_checks, verification, verification_requirements | 人工/实验室校验要求（进入结果 `validation.required_checks`） |
| `evidence` / `risks` / `confirmations` / `exceptions` / `controls` / `assumptions` | 同义中文键（如 risk_list、pending_confirmations、failure_handling、control_group、working_assumptions） | 证据、风险、确认项、异常处理、控制变量、假设；可放在顶层或 `case_data`、`experiment`、`optimization_problem` 等容器对象中 |

范围容器键：`_search_scopes` 除顶层外还会在 `bounded_parameter_optimization`、`optimization_case`、`case_spec`、
`case_json`、`challenge_case`、`instance`、`problem_data`、`input_data`、`case_data`、`experiment`、`optimization_problem`
等对象内查找同义字段。`hypothesis`/`hypotheses`/`research_hypothesis`/`scientific_hypothesis`（字符串或列表，截断 2000 字符）
会抽取为 `hypothesis_text`，进入结果 `experiment_plan.hypothesis`；未找到时在 `missing_information` 中明确列出。


## 参数 parameters

每个参数是对象，支持三种域形式：

- 离散取值：`{"name": "solvent", "values": ["ethanol", "toluene", "acetone"], "unit": ""}`；全部为数值时按数值域处理，否则按类别域处理。
- 定值：`{"name": "batch", "fixed": 1}`。
- 步长区间：`{"name": "temperature_c", "min": 40, "max": 80, "step": 10, "unit": "degC"}`。
  连续区间缺少 `step` 时会取 5 个等距水平并在 notes 记录假设；`max` 不在步长格点上时给出提示。

字段：`name`（必填）、`unit`、`role`（decision/control）、`source`、`type`（填 `categorical` 可强制按类别处理）。
变体写法：`{"name": "temp_c", "domain": {"min": 40, "max": 80, "step": 10}}` 等价于步长区间；
`"values": {"levels": [...]}`（或 `allowed/options/choices/grid/items/enum/labels`）会解包为离散取值；
取值写成对象（`{"value": 60}` 等）时自动解包为标量。若表达式直接写参数 `name`（合法标识符且不与参数符号、
`cost/total_cost/total_time/time_hours/response` 冲突），求解器会把它作为该参数的别名注入求值环境。
顶层 `domain`（或 `parameter_space`/`design_space`/`search_space`）字典可作为参数来源的回退：没有参数列表时，
字典按“参数名 → 域对象/取值列表”展开（如 `{"temp_c": {"min": 40, "max": 80, "step": 10}, "mode": ["batch", "fed"]}`），
或取其中的 `parameters`/`params`/`bounded_parameters`/`variables` 列表/字典；`domain` 同时作为作用域容器参与同义字段查找。

## 响应 response

- 解析响应：`{"name": "yield_pct", "unit": "%", "direction": "maximize", "expression": "38 + ...", "tolerance": 2.0, "uncertainty": 1.5}`。
  `direction` 支持 maximize/minimize 及其同义词；`tolerance` 必须大于 0，用于近优带（最优 ± tolerance）与停止判据；
  `uncertainty` 为声明的预测不确定度（单位为响应单位），用于“测量值与预测矛盾”的判据。
  二者可写成数值、对象（`{"value": 0.5}`）或带 `±`、`+/-` 与百分号/单位的字符串；表达式写成 `y = 10 + ...`
  这类单标识符赋值时自动取右侧。响应也可由 `response_definition`、`response_model`、`objective_function` 等键给出。
- 响应表达式清洗：首部单标识符赋值（`yield_pct = ...`）自动取右侧；`^`→`**`；`math.`/`numpy.`/`np.` 函数前缀去除；
  `ln(`→`log(`；`≤ ≥ × − ÷ ≠` 与自然语言比较短语（`must be`/`should be`/`has to be`/`shall be`/`at most`/`no more than`/
  `not more than`/`at least`/`no less than`/`not less than`）转为 ASCII 运算符；单个 `=` 规范为 `==`。
- 响应上下限：`min`/`max`（或 `limit`/`limits`/`acceptance`/`acceptance_criteria`/`acceptance_limits`/`acceptance_range`，
  以及 `max`/`min` 文本）会规范化为 `response.limits`（如 `[{"op": "<=", "value": 95}, {"op": ">=", "value": 60}]`），
  模型自动生成 `R_response_limit`（第二条起 `R_response_limit_2` …）硬约束参与可行域求解；`response.limit` 保留首条兼容。
- 响应名别名：`response.name` 若为合法标识符且不与参数符号或保留名冲突，会作为响应值别名注入求值环境，约束中可直接写
  `yield_pct >= 65` 或 `response >= 65`；附加响应也可按名称引用。定义在响应名/附加响应别名上的 `bound`/`allowed`/`implies`/
  `not_both` 约束会改写为响应值表达式（如 `yield_pct >= 65`），改写记录写入 `notes`。
- 替代模型响应：省略 `expression`，提供 `history`。模型按二次 OLS（含类别哑变量）→ 线性 OLS → 最近邻加权 → 均值的顺序自动选择，
  并在 `uncertainty.response_model` 中报告类型、R²、RMSE、残差自由度、被剔除的共线项与排除的脏数据行。
- 附加响应可放在 `extra_responses`，只进入报告，不参与主目标排序。

## 历史记录 history

每条记录是一个对象：参数取值 + `response`（可空或缺失，该行会被排除并列入 data_issues）+ 可选 `sd`、`unit`（单位可换算时自动换算）。
清洗规则：参数值不在声明域内、响应非数值、缺响应都会使该行被排除，但不会中断求解；`diagnostics.data_issues` 列出全部原因。

## 资源合同 resource

```json
{
  "currency": "CNY",
  "budget": 200,
  "total_budget": 2000,
  "time_budget_hours": 1.5,
  "booking": {"max_runs": 8},
  "terms": [
    {"id": "T1", "item": "solvent", "unit": "L", "unit_price": 110, "quantity": "0.12 if solvent == 'acetone' else 0", "source": "price list PL-1"},
    {"id": "T2", "item": "instrument time", "unit": "h", "unit_price": 35, "quantity": "time_min / 60"}
  ]
}
```

- `unit_price` 优先为数值；也容忍对象 `{"value": ...}` 或只含唯一数值的字符串（如 `"$0.50/kWh"`、`"2.5 USD/mL"`，逗号会去掉）。
  不同取值的不同单价请拆成多条 term 并用条件 `quantity` 表达；`quantity` 可以是数值、对象（`value`/`amount`）或安全表达式字符串，
  形如 `"3 runs"` 的“数字 + 单位”字符串会取出数值。单位键还支持 `pricing_unit`。
- 拆分写法：`resource_contract` 等价于 `resource`；价格项也可放在 `price_items`、`cost_terms`、`unit_prices`、`cost_components`、
  `pricing_items`、`resource_items`、`price_schedule`、`cost_lines` 下；单价别名含 `unit_rate`、`rate_per_unit`、`price_per_hour`、`cost_per_run`。
- 单次运行成本上限来自 `budget`（别名 `budget_per_run`、`per_run_budget`、`per_experiment_budget`、`max_cost`）；
  也接受嵌套字典 `budget: {"per_run": 60, "total": 400}`（内部别名含 `per_run_budget`/`run_budget` 与 `total_budget`/`max_total`），
  展开为 `budget` 与 `total_budget`。`total_budget`（别名 `budget_total`、`max_total_budget`）与 `booking.max_runs` 用于多轮搜索预算；
  `booking_contract` 等价于 `booking`，标量键 `max_runs_total`、`total_runs`、`max_experiments`、`runs`、`run_budget`、`run_limit`、
  `available_hours`、`total_hours`、`max_total_hours`、`max_hours`、`instrument_hours`、`hours`、`booked_hours`、`time_budget_hours`
  等会被提取；预约写成字典时保留原键并补充规范键 `max_runs`、`available_hours`、`booked_hours`，模型读取时间预算不区分大小写。
- 时间模型：`time_budget_hours` 为单次时长上限；`time_expr` 或单位为小时的 term 汇总为总时长（小时）。
- 自动生成的约束：参数域水平约束（`D_<param>_level`）、预算上限（`R_budget`）、时长上限（`R_time`）与响应上下限
  （`R_response_limit`、`R_response_limit_2` …）会在内部参与枚举，不需要在 `constraints` 中重复声明；显式重复声明会被去重。

## 约束 constraints

每条约束包含 `id`、`kind`（或由形状自动推断）、`severity`（默认 `hard`，可选 `soft`）、`source`、`text`。支持的类型：

| kind | 写法示例 |
| --- | --- |
| `expr` | `{"id": "K1", "expr": "not (solvent == 'acetone' and temperature_c > 60)"}` |
| `bound` | `{"id": "K2", "param": "temperature_c", "max": 60}` 或 `{"param": "catalyst_pct", "min": 2.0}` |
| `implies` | `{"id": "K3", "if": "solvent == 'acetone'", "then": "time_min <= 45"}` |
| `not_both` | `{"id": "K4", "a": "catalyst_pct >= 2.0", "b": "temperature_c >= 75"}` |
| `linear` | `{"id": "K5", "terms": {"flow_rate_ml_min": 0.5, "bath_temp_c": 1}, "op": "<=", "rhs": 56}` |
| `max_cost` | `{"id": "K6", "budget": 150}`（或 `max_cost` / `max_total_cost`） |
| `max_time` | `{"id": "K7", "max_hours": 2}`（或 `time_budget_hours`） |
| `allowed` / `forbidden` | `{"id": "K8", "param": "solvent", "allowed": ["ethanol", "acetone"]}` / `{"forbidden": [...]}`；也支持 `{"param": "mode", "op": "in", "value": ["batch", "fed"]}`（→ `allowed`）与 `{"param": "mode", "op": "not in", "value": ["fed"]}`（→ `forbidden`） |

- 表达式可放在 `expr`、`expression`、`formula`、`math`、`constraint`、`constraint_expr`、`rule_expr`、`predicate`、`inequality`、
  `constraint_expression`、`condition_expr`、`requirement_expr`、`definition` 等键，或直接把整个约束写成字符串
  （如 `{"id": "H1", "constraint": "yield_pct >= 65"}` 或 `"temperature_c <= 70"`；不超过 300 字符且含比较运算符；
  `math.`/`np.` 前缀、`ln()`、`≤ ≥ × − ÷ ≠`、自然语言比较短语会清洗，单个 `=` 按 `==` 处理）。响应名/参数名的
  `bound`/`allowed`/`implies`/`not_both` 子句若指向响应别名，会自动改为响应值表达式；`if`/`then`/`a`/`b` 子句可以用
  带 `expr`/`formula`/`predicate`/`condition` 等键的字典。
- `id` 别名：`cid`、`constraint_code`、`rule_id`；软约束也可用 `hint` 含 `soft` 或 `hard: false/no/0` 声明。
- 合并与去重：`constraints`、`hard_constraints`、`soft_constraints`（及各自别名）可同时出现；按约束语义生成去重键，
  重复项只保留一条且 `soft` 版本会覆盖同键的 `hard` 版本；显式 `id` 冲突时后者追加 `_2`、`_3` 后缀。
- 无法通过安全解析器、引用未知变量/未知参数的表达式约束，以及引用未知参数的 `bound`/`allowed`、含未知变量或参数条件的
  `implies`/`not_both`、含未知项的 `linear`、未知目标参数的 `forbidden` 约束，都不会中断求解：降级为 `unsupported`
  （保留 `raw` 与 `reason`，记入 warning、`unsupported_constraints` 与 risks/confirmations），需在 override 中改写。
  校验器会把响应名/附加响应别名纳入合法符号集，避免误降级。
- `if`/`then` 与 `a`/`b` 子句可以是比较形式（如 `catalyst_pct >= 2.0`）或参数表达式，内部由安全解析器编译。
- 条件表达式支持三元式；字符串仅支持 `==`、`!=`、`in`、`not in` 比较。
- 软约束违反不阻止可行；存在无软违反的硬可行方案时状态为 `optimal`，否则为 `feasible_with_soft_violations`。

## 候选方案 candidate_plans 与搜索 search

- 候选方案：`{"id": "plan-a", "version": "v1", "params": {...}, "notes": "...", "source": "..."}`。
  审计状态：`feasible`（硬软约束均满足）、`repaired`（给出最近可行修复与步数距离）、`infeasible`（无法修复，如整体无可行解）、`invalid`（参数名或取值非法）。
- 搜索设置：`{"run_budget": 8, "total_budget": 2000, "batch_size": 3, "max_rounds": 3, "improvement_tolerance": 0.5}`。
  `total_budget` 缺省时回退到资源合同；`run_budget` 缺省时使用预约 max_runs 或默认值；`improvement_tolerance` 决定 no_improvement 阈值。

## 输出合同 output_contract

支持 `{"fields": {"case_id": "说明", "recommended_plan": "说明", ...}}`、字段名列表、`required_fields` 列表等写法。
字段名按规范化（小写去符号）匹配内置别名表（含中文别名），未命中再按字段名文本、描述文本匹配（取最长命中）；
仍无法匹配的字段由 `compose --fills` 补充，否则保持 null 并列入 `contract_gaps`。常见映射：`best_plan`/`optimal_plan`/`chosen_plan`/`recommended_parameters` → `recommended_plan`；`stop_criteria`/`stopping_rules` → `search_strategy`；`plan_audit`/`plan_versions` → `candidate_plans`；`validation_checks` → `validation`；`risk_list` → `risks`；`cost_breakdown`/`costestimate` → `resources`；`change_records` → `provenance`；可行时 `infeasibility` 为 null，映射为 `present_null` 且不计入缺口。`compose --fills` 指向的文件不存在时只打印 warning 并按无 fills 继续（仍写出结果并把未填字段列入 `contract_gaps`），不会以退出码 1 中断；文件存在但不是合法 JSON 对象才报错。
`output_contract` 可写成 `{"fields": {...}}` 或字段名列表，可识别的键名还包括 `output_fields`、`required_fields`、`required_output_fields`、`result_contract`、`outputs`、`output_requirements`、`required_outputs`、`deliverable_fields`、`output_schema`、`output_field_list`。
新增常见映射：`basis_and_risks`/`evidence_and_risks`/`rationale_and_risks`/`依据与风险` → `basis_and_risks`；
`confirmation_items`/`required_confirmations`/`confirmation_checklist` → `confirmations`；`best_plan` → `recommended_plan`；
`key_parameters`/`parameter_recommendation` → `parameters`；`cost_and_time`/`pricing_and_booking` → `resources`；
`candidate_plan_audit`/`candidate_comparison` → `candidate_plans`；`validation_checks`/`verification_results` → `validation`。
CLI `solve` 在 case 定义 `output_contract` 时默认自动映射（并在同一运行内复核），`--no-contract` 可关闭自动映射改为稍后手动 `compose`。

## 证据与来源 evidence

- 证据可写成列表（字符串或对象）或字典的字典（如 `sources: {"S1": {"title": "...", "locator": "Table 2", "quote": "..."}, ...}`）。
  条目文本可取 `title`/`name`/`item`/`text`/`snippet`/`finding`，来源可取 `source`/`citation`/`locator`/`ref`/`id`；
  若同时给出 `quote`/`excerpt`/`snippet`/`finding` 且与 `title`/`text` 不同，会合并为 `item: quote`。
  字典中未提供列表键时按键遍历，来源记录为键名或 locator；所有条目只引用输入原文，不补造引用。

## 校验要求 required_validation

`required_validation`（别名 `validation`、`validation_requirements`、`validation_checks`、`required_checks`、`verification` 等）
可以是字符串列表或对象列表（`item`/`check`/`description`、`method`、`owner`、`source`）。规范化后存入 `validation_requirements`，
结果 `validation.required_checks` 每条精简为 `{id, item, status}` 加可选的 `method/owner/source`（超长截断），并在同一结果块给出自动复核项
`validation.automated_checks`（每项 `{id, status}`，覆盖每条约束与参数域检查 `D_all_parameters`）及汇总 `validation.status`。

## spec override（--spec）

override 与规范化后的 case 合并：字典字段按键递归浅合并（如 `response`、`resource`、`search`），其它顶层键整体替换。
常用键：`extra_constraints`（追加约束，必须已是规范 `kind` 形式）、`response`（覆盖 `tolerance`/`uncertainty`/`expression`）、
`search`、`controls`、`assumptions`。示例见 `assets/spec_template.json`；`auto_detect: false` 可从空 spec 开始手工编写。
完整虚构样例见 `assets/organizer_case.json`（嵌套 `bounded_parameter_optimization`、`sources` 字典证据、嵌套预算/预约与
`output_contract.required_fields`），可用于验证规范化与合同映射。
