# 输出结构（result.json）

`scripts/optplan.py solve` 输出单个 JSON 对象，键序固定。以下为规范字段；`compose` 会在其后追加合同字段。

## 1. 顶层字段

| 字段 | 含义 |
| --- | --- |
| `case_id`, `title` | 来自输入或 spec override |
| `status` | `optimal` / `feasible_with_soft_violations` / `no_feasible` / `undetermined` |
| `summary` | 一段包含枚举规模、推荐方案、预测响应/成本/时间、紧约束的摘要 |
| `objective` | `{response_name, unit, direction, text}` |
| `recommended_plan` | 推荐方案（计划对象），无可行解时为 null |
| `top_alternatives` | 排序紧随推荐方案的最多 3 个可行备选（同计划对象结构，`role=alternative`） |
| `parameters` | 每个参数：单位、角色、类型、水平数、推荐值及显示、`is_key_parameter`、`domain`、`allowed_range` |
| `feasible_region` | `{statistics, near_optimal, allowed_range_note}` |
| `response_metrics` | 响应名、单位、方向、测量方法、容差及来源、响应模型、推荐点预测值与不确定度、附加响应 |
| `resources` | 币种、单次预算、总预算、时间预算、价格项、时间模型、推荐点成本/明细/时间、预算余额、`booking`（保留原键并补充规范键 `max_runs`/`available_hours`/`booked_hours`） |
| `tradeoff` | `{cost_response_frontier, note}` |
| `candidate_plans` | 候选方案逐个审计结果 |
| `constraints` | 精简约束清单（显式 + 自动 `D_*`、`R_budget`、`R_time`、`R_response_limit*`）：每条 `{id, kind, severity}`（自动约束另含 `auto: true`），`bound` 另含 `param/min/max/strict`，`max_cost/max_time` 含 `value`，`expr/linear/implies/not_both/allowed/forbidden` 以 `expr` 给出截断到 160 字符的文本；每条附 `status_on_recommended`（`satisfied` / `violated` / `violated_soft` / `not_evaluated`）。完整原文与来源见 `diagnostics.constraints_applied` |
| `infeasibility` | 仅当无可行解时给出，否则 null |
| `validation` | `{status, required_checks, automated_checks, violated, violated_soft, note}`：`status` ∈ `all_automated_checks_passed` / `soft_violations_only` / `hard_violation_found` / `no_plan_to_validate`（错误回退时为 `not_run`）；`required_checks` 来自输入 `validation_requirements`，每项 `{id, item, status}` 加可选的 `method/owner/source`（超长截断）；`automated_checks` 每项只含 `{id, status}`（`satisfied/violated/violated_soft/not_evaluated`），末项为参数域检查 `D_all_parameters`（违反时附 `detail`）；`violated`/`violated_soft` 为对应约束 id 列表 |
| `search_strategy` | 分轮搜索计划、预算核对、停止条件 |
| `experiment_plan` | `objective`、`hypothesis`、`variables`、`controls`/`controls_note`、`procedure`、`resources`（币种/预算/时间预算/预约/价格项）、`readout`、`completion_criteria`、`missing_information` |
| `sensitivity` | 单因素敏感性统计 |
| `evidence` | `{items, sources, note}`；`sources` 按 case 材料、参数、约束、价格项、响应去重 |
| `risks` | 输入风险 + 自动生成风险 `AR1..`（`{id, text, severity, mitigation, source}`） |
| `exception_handling` | 输入异常 + 自动生成的异常触发与动作 |
| `basis_and_risks` | `{evidence, risks, exception_handling}` 合并视图，便于合同字段 `basis_and_risks` 直接映射 |
| `baseline_comparison` | 同模型下两条朴素基线与给定候选方案对照（`skill_recommended`, `baselines`, `given_candidate_plans`）；规范结果默认给出，`verify` 复核时禁用以避免干扰 |
| `confirmations` | 输入确认项 + 自动待确认项（`status=pending_confirmation`, `source=optplan.py default`） |
| `assumptions` | 输入假设 + 求解器标准假设（预测非实测、有限域最优、成本为计划估算、默认 2% 容差等） |
| `uncertainty` | 预测不确定度、类型、响应模型、是否外推、`data_issues`、说明 |
| `provenance` | 工具名与版本、输入文件名、`spec_sha256`、`generated_at`（恒为 null）、确定性说明、`change_records`、`verification` |
| `diagnostics` | 统计、spec 说明、警告、未支持约束、已应用约束、数据问题、参数域 |

## 2. 计划对象（recommended_plan / top_alternatives 元素）

`id`, `role`（`recommended` / `alternative` / `candidate_feasible` / `repaired`）, `params`（规范化数值/字符串）, `params_display`（带单位的显示文本）, `response`, `response_name`, `response_unit`, `uncertainty`, `uncertainty_kind`（`declared` / `surrogate_prediction_se` / `none`）, `extrapolation`, `cost`, `currency`, `cost_breakdown`（每项 `id,item,unit,unit_price,quantity,cost,source`）, `time_hours`, `extra_responses`, `violations`, `soft_violations`, `allowed_range`（来自近优区间）, 推荐方案另有 `binding_constraints`（相邻网格点中才出现的约束）。

## 3. 可行域统计与近优区间

- `feasible_region.statistics`：`grid_points, hard_feasible, fully_feasible, undetermined, hard_infeasible, feasible_fraction`（4 位小数）。
- `near_optimal`：`reference_response, band, band_source, rule, count, share_of_feasible, param_ranges{参数: {kind, min/max/values, n_levels, display, recommended}}, plans`（最多 12 个 `{params, params_display, response, cost, soft_violations}`）, `plans_truncated`。

## 4. 响应、资源与权衡

- `response_metrics.model`：表达式时为 `{type:'expression', expression, uncertainty, uncertainty_kind}`；替代模型时为拟合描述（`type` 为 `quadratic_ols` / `linear_ols` / `nearest_neighbor` / `mean`，含 `n_usable, n_excluded, n_history, excluded, notes, observed_ranges, categorical_levels_with_data, extrapolation_rule`，拟合成功时另有 `n_model_params, residual_df, r2, rmse`，OLS 含 `features, coefficients, dropped_collinear_terms`，最近邻含 `k`，`mean` 模型含 `mean, sd`；无法拟合时含 `reason` 与 `type: none`）。
- `uncertainty.uncertainty_kind`：`declared`、`surrogate_prediction_se` 或 `none`。
- `tradeoff.cost_response_frontier` 行：`cost_cap, currency, params, params_display, response, cost, loss_vs_optimum`。

## 5. 候选方案审计 candidate_plans

每个元素以 `id, version, notes, source` 开头，并带 `given_params`、`given_params_display`、`evaluation{response, cost, time_hours, extrapolation, response_error, errors}`、`violations`（`{id, detail}`）、`soft_violations`、`equals_recommended`：

- `feasible`：附 `plan`（计划对象），`repair=null`。
- `repaired`：`repair{distance_steps, n_params_changed, changed{参数:{from,to}}, target_is_fully_feasible, plan}`。
- `infeasible`：存在硬违反但域内没有硬可行点可修复，`repair=null`。
- `invalid`：缺参数或数值非法，附 `reason`，无 `evaluation`。

## 6. 不可行诊断 infeasibility

`hard_constraints`（数量）, `minimal_conflict_ids`, `minimal_conflict`（约束对象：`id, kind, severity, text, source, auto`，`bound` 另含 `param/min/max/strict`，`max_cost/max_time` 含 `value`）, `drop_one_restores_feasibility`, `relaxations`，以及 `message, escalate_to_human, recommended_action`。`relaxations` 元素：`constraint, kind, text, auto, source, drop_alone_restores_feasibility`，可选 `minimal_violation_point{params, params_display, response, cost, excess}`，以及 `needed_change`。

## 7. 搜索计划 search_strategy

- 不可行时：`{runnable:false, reason, budget:{total_budget, currency}}`。
- 可执行时：`runnable, approach, history_rows_available, usable_history_rows`（替代模型时）, `budget`（见方法说明第 11 节）, `rounds`（第 1 轮含 `runs`：`order, role, params, params_display, predicted_response, response_unit, predicted_uncertainty, predicted_cost, already_measured, new_run, cumulative_new_cost, reason`；后续轮为 `{round, purpose, runs:[{role, description}], budget_reserve}`）, `stop_criteria`（`{name, rule, threshold?, threshold_source?}`）, `adaptation`（字符串列表）。

## 8. experiment_plan 与 sensitivity

- `experiment_plan`：`objective, hypothesis, variables`（`name, unit, role, domain_kind, n_levels, source, recommended, recommended_display, domain_values|domain_range, step?, allowed_range?`）, `controls, controls_note, procedure`（步骤：`set_parameters_and_measure` / `run_alternative` / `compare_with_prediction`）, `resources{currency, budget_per_run, total_budget, time_budget_hours, booking, terms[{id, item, unit, unit_price}]}`, `readout{response_name, unit, direction, measurement, tolerance, tolerance_source, uncertainty, uncertainty_kind}`, `completion_criteria, missing_information`（缺少假设文字、对照、测量方法、容差、替代模型说明或存在未支持约束时逐条列出）。
- `sensitivity`：`method, key_threshold, key_rule, key_parameters, items`（`param, unit, kind, impact, impact_ratio, key_parameter, restricts_feasibility, best_level, levels[{value, display, feasible_points, best_response, min_cost}]`）, `feasible_response_range{min, max, spread}`。

## 9. 溯源、诊断与 compose 追加字段

- `provenance.verification`：`{passed, checks:[{name, status, detail}]}`；检查名 `response, cost, time_hours, violations`（无推荐方案时仅 `recommended_point_recheck: skipped`）；`verify_result` 复核时以 `with_baselines=False` 重新求解，不计较 `baseline_comparison`。
- `diagnostics.parameter_domains` 元素 `{name, kind, n_levels, values, source}`；数值域超过 25 个水平时 `values` 截断为前 25 个。
- `compose` 追加：`contract_fields`（`[{field, description, mapped_from, status}]`，`status` ∈ `mapped/filled/present/present_null/missing`）、`contract_gaps`（值仍为 null 的合同字段名列表）；规范字段存在但值为 null（例如可行时的 `infeasibility`）映射为 `present_null` 且不计入缺口；`fills` 中与合同字段同名的值写入对应字段（状态 `filled`），其余键直接写入顶层并把 `provenance.change_records` 追加一条以 `compose:` 开头的记录。
- CLI `solve` 在 case 定义 `output_contract` 时默认执行同一次运行内的 `compose_result(spec, result, None)` 并把合成后结果重新 `verify_result` 的结论写回 `provenance.verification`，`change_records` 追加一条以 `solve:` 开头的记录；`--contract` 仅作兼容保留，`--no-contract` 可关闭自动映射只输出规范结果供后续 `compose`。若映射或复核过程抛出异常，只把错误摘要追加到 `diagnostics.warnings` 与 `change_records`，已求出的规范结果（`status`、推荐方案等）原样保留。
- 错误回退结果（`solve` 无法完成时写出的诚实结果）：`status: undetermined`、`recommended_plan: null`、`diagnostics.error` 为清洗后的错误信息、`validation.status: not_run`（`violated`/`violated_soft` 为空列表）、`basis_and_risks` 为空合并视图（`{evidence: [], risks: [], exception_handling: []}`）、`baseline_comparison: null`、`provenance.change_records` 含 `fallback:` 记录；若合同字段可读出，则同名写入 null 并给出 `contract_fields`（状态 `missing`/`present`）与 `contract_gaps`，`case_id`/`title` 尽量从输入读取。回退结果写出后 CLI 退出码仍为 1，stderr 明确说明求解失败。
