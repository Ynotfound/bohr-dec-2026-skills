# 输入字段与 spec override 参考

本文件说明 `case.json` 的推荐结构、可识别的别名、约束写法，以及 `spec.json` override 的合并规则。
规范化实现位于 `scripts/opt_normalize.py`；任何无法自动识别的约束都会记录到 `unsupported_constraints` 并在 `notes` 中给出 warning，不会被静默丢弃。

## 顶层字段

| 字段 | 别名示例 | 说明 |
| --- | --- | --- |
| `case_id` | caseId, id, 案例编号 | 结果中的案例标识；缺失时 verify 跳过该项 |
| `title` | name, 标题 | 报告标题 |
| `objective_text` | goal, aim, 目标文字 | 目标文字说明；响应公式放在 `response.expression` |
| `parameters` | params, variables, 参数 | 参数列表（见下） |
| `response` | metric, 响应 | 响应定义（表达式或历史拟合） |
| `resource` | resources, cost, budget | 成本与时间合同 |
| `constraints` | rules, restrictions, 约束 | 约束列表 |
| `history` | records, runs, 历史 | 历史实验记录（替代模型用） |
| `candidate_plans` | plans, candidates, 候选方案 | 版本化候选方案 |
| `search` | search_plan, search_strategy | 搜索预算与轮次设置 |
| `output_contract` | output_fields, required_fields, outputs | 输出字段合同 |
| `evidence` / `risks` / `confirmations` / `exceptions` / `controls` / `assumptions` | 同义中文键 | 证据、风险、确认项、异常处理、控制变量、假设 |

## 参数 parameters

每个参数是对象，支持三种域形式：

- 离散取值：`{"name": "solvent", "values": ["ethanol", "toluene", "acetone"], "unit": ""}`；全部为数值时按数值域处理，否则按类别域处理。
- 定值：`{"name": "batch", "fixed": 1}`。
- 步长区间：`{"name": "temperature_c", "min": 40, "max": 80, "step": 10, "unit": "degC"}`。
  连续区间缺少 `step` 时会取 5 个等距水平并在 notes 记录假设；`max` 不在步长格点上时给出提示。

字段：`name`（必填）、`unit`、`role`（decision/control）、`source`、`type`（填 `categorical` 可强制按类别处理）。

## 响应 response

- 解析响应：`{"name": "yield_pct", "unit": "%", "direction": "maximize", "expression": "38 + ...", "tolerance": 2.0, "uncertainty": 1.5}`。
  `direction` 支持 maximize/minimize 及其同义词；`tolerance` 必须大于 0，用于近优带（最优 ± tolerance）与停止判据；
  `uncertainty` 为声明的预测不确定度（单位为响应单位），用于“测量值与预测矛盾”的判据。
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

- `unit_price` 必须是数值（不同取值的不同单价请拆成多条 term 并用条件 `quantity` 表达）；`quantity` 可以是数值或安全表达式字符串。
- 单次运行成本上限来自 `budget`（别名 `budget_per_run`、`max_cost`）；`total_budget` 与 `booking.max_runs` 用于多轮搜索预算。
- 时间模型：`time_budget_hours` 为单次时长上限；`time_expr` 或单位为小时的 term 汇总为总时长（小时）。
- 自动生成的约束：参数域水平约束（`D_<param>_level`）、预算上限（`R_budget`）、时长上限（`R_time`）会在内部参与枚举，
  不需要在 `constraints` 中重复声明；显式重复声明会被去重。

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
| `allowed` / `forbidden` | `{"id": "K8", "param": "solvent", "allowed": ["ethanol", "acetone"]}` / `{"forbidden": [...]}` |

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
字段名按规范化（小写去符号）匹配内置别名表（含中文别名），未命中再按描述文本匹配；仍无法匹配的字段由 `compose --fills` 补充，否则保持 null 并列入 `contract_gaps`。

## spec override（--spec）

override 与规范化后的 case 合并：字典字段按键递归浅合并（如 `response`、`resource`、`search`），其它顶层键整体替换。
常用键：`extra_constraints`（追加约束，必须已是规范 `kind` 形式）、`response`（覆盖 `tolerance`/`uncertainty`/`expression`）、
`search`、`controls`、`assumptions`。示例见 `assets/spec_template.json`；`auto_detect: false` 可从空 spec 开始手工编写。
