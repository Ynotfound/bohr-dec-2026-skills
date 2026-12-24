# 方法说明

本文件描述 `scripts/opt_model.py` 与 `scripts/opt_solver.py` 使用的确定性算法。所有步骤只依赖输入，不含随机数、当前时间或本地化格式。

## 1. 规范化与校验

`opt_normalize.normalize_case` 从常见同义键与范围容器中抽取参数、响应、资源、约束、历史、候选方案、搜索设置、输出合同、
证据/风险/确认/异常/假设与假设文字（`hypothesis_text`），并用 `validate_spec` 检查：
表达式语法与未声明变量、数值合法性（`tolerance > 0`、`budget >= 0`、`time_budget_hours > 0`、步长 > 0、`min <= max`）、
约束引用的参数存在、线性约束项为数值、候选方案参数名在域内等。合法符号集包含参数符号、占位符、参数名别名、主响应名别名与
附加响应别名；无法解析或引用未知变量/参数的约束由规范化阶段降级为 `unsupported` 并记 warning，不触发校验失败。
历史行的非数值响应降级为 warning，并在拟合前排除。

## 2. 安全表达式 opt_expr.SafeExpr

基于 `ast.parse(mode="eval")` 的白名单求值器：

- 字面量仅允许数字（经 `Decimal(repr(...))` 转十进制）、字符串、布尔、None；容器仅允许 list/tuple（用于 `in`）。
- 运算：`+ - * / % **`（指数绝对值有上限，超过即报错）、一元 `+ - not`、比较 `< <= > >= == != in not in`、布尔 `and/or`、三元 `a if cond else b`。
- 白名单函数：`abs, min, max, sqrt, exp, log, log10, sin, cos, tan, floor, ceil, round`。
- 字符串只支持 `==`、`!=`、`in`、`not in`；不支持属性访问、下标、lambda、推导式、赋值表达式和任意函数调用；除零、未知变量与超大指数抛出 `EvalError`。
- 数值优先使用 Decimal；涉及 `sqrt/exp/log/sin` 等函数时经 float 计算再转回 Decimal。
- 表达式可用占位符 `[参数名]` 或 `{参数名}`，经 `placeholders` 映射为合法变量名。

## 3. 有限域枚举

`opt_model.expand_domain` 把每个参数展开为有序水平列表：数值域按步长生成 `min, min+step, ... <= max`（超过 20000 个水平报错），
无步长的连续域取 5 个等距水平并记录假设；类别域按字符串去重排序；定值域为单水平。
`grid_points` 为各参数水平数的笛卡尔积（`itertools.product`，顺序固定）。每个网格点构造环境字典后依次计算成本、时间、响应与全部约束。

## 4. 精确成本与时间模型

- 每个成本 term：`quantity`（数值或安全表达式，环境含当前参数值）乘以 `unit_price`（数值），逐项生成 `cost_breakdown`；总成本为各项之和（Decimal 运算）。
- 时间：单位为小时的 term 数量求和（如 `time_min / 60`），或直接使用 `time_expr`；声明 `time_budget_hours` 时生成自动约束 `R_time`。
- 自动约束：每个参数生成域水平约束 `D_<param>_level`；`budget`/`max_cost` 生成 `R_budget`（所有成本项之和 <= 上限）；
  `time_budget_hours`（或预约字典中的 `available_hours` 等时间预算）在有 time 模型时生成 `R_time`；
  响应上下限 `response.limits` 逐条生成 `R_response_limit`、`R_response_limit_2` …（与显式响应约束等价去重）；
  `total_budget` 与 `booking.max_runs` 进入搜索预算而非单点可行域。
- 违反项记录 `{id, detail, excess}`；硬违反使点不可行，软违反使点“硬可行但不完全可行”。

## 5. 响应模型

(a) 解析表达式：直接对每个网格点安全求值；预测不确定度取 `response.uncertainty`（未声明则 null），`uncertainty_kind=declared_uncertainty`。
求值环境同时注入参数名别名、主响应名别名（若为合法标识符且不与参数符号冲突）与附加响应别名（如 `yield_pct`），
因此约束里可直接引用响应名；响应上下限转为模型自动约束后与显式约束一起参与可行域枚举与推荐排序。

(b) 历史数据替代模型（`SurrogateResponse`）：

- 清洗：行须为对象；响应缺失/非数值、参数值不在声明域、未知类别水平、未知参数名都会排除该行并写入 `data_issues`；`sd` 与 `unit` 可换算时统一到响应单位。
- 数值参数用观测均值中心化、按最大偏差缩放为 z 值；类别参数除首个水平外各生成一个 0/1 哑变量。
- 二次设计矩阵：一次项 z_i、二次与交叉项 z_i*z_j（i<=j）加上类别哑变量；样本数 n >= 1 + 列数 + 1 时尝试拟合。
- 拟合：贪心列选择——按列顺序加入，仅当已选列的 Gram 矩阵可逆（高斯-约当消元主元阈值 1e-10）才保留，共线项剔除并记录在 `dropped_collinear_terms`；解正规方程得 beta、残差平方和 SSE、R² = 1 - SSE/SST、RMSE = sqrt(SSE/df)、协方差 sigma² (X'X)^-1。
- 行数不足以拟合二次时回退线性 OLS（含类别哑变量）；仍不足则最近邻：完全相同点取其均值与样本标准差，否则取距离最近的至多 3 个点做反距离加权；仅有 1 行时用均值。距离 = 数值 z 值差的平方 + 类别不等计数（1）。
- 预测标准误：OLS 为 sqrt(x' Cov x)；最近邻为精确点 sd 或加权离散度；数值参数超出观测范围时标记 `extrapolation=true`；预测遇到历史未见的类别水平时报错，该点为 undetermined。

## 6. 可行域、排序与近优区间

- 每个网格点给出 `feasible_hard`（无硬违反且响应可求值）与 `feasible`（硬可行且无软违反）；响应无法求值的点为 undetermined，不参与任何“最优”比较。
- 排序键：目标项（最大化取响应相反数，最小化取响应本身；undetermined 排最后）→ 成本（缺失视为极大）→ 参数值元组（按参数声明顺序）。
- 推荐方案取“完全可行”点中排序最前者；状态：`optimal`（推荐点即最优且无软违反）、`feasible_with_soft_violations`（只有带软违反的硬可行点）、`no_feasible`、`undetermined`。
- 近优分析 `near_optimal_analysis`：以推荐响应为参照，`band` = 声明的响应 `tolerance`，未声明时默认 `2% * |best|`（best 为 0 则取可行响应跨度的 5%），并在 `band_source` 说明来源；保留响应落在区间内的完全可行点，按同一排序键列出前 12 个（`plans_truncated` 标记截断），给出 `count`、`share_of_feasible`（4 位小数）及各参数在区间内的取值或范围 `param_ranges`。

## 7. 成本—响应前沿

`cost_tradeoff` 将完全可行点按（成本, 目标值, 参数元组）升序排序，顺序扫描并仅保留响应严格优于此前最优的点（最大化看更大、最小化看更小），得到“给定成本上限时能达到的最好响应”阶梯；前沿超过 15 个时按等距下标抽样（保留首尾）。每行给出 `cost_cap`、参数、`response`、`cost`、`loss_vs_optimum`（相对最优响应的损失，最小为 0）。

## 8. 敏感性分析（单因素）

`sensitivity_analysis`仅用完全可行点：对每个参数、每个水平取该水平下排序最优的可行点响应作为 `best_response`；某水平没有任何可行点时 `feasible_points=0`。
- `impact` = 各水平最佳响应的极差；`impact_ratio` = impact / 可行响应跨度（4 位小数）。
- `key_parameter` 判定：`impact_ratio >= 0.2`，或该参数存在有可行点与无可行点并存（`restricts_feasibility`）。
- `items` 按（-impact_ratio, 参数名）排序；另给出 `feasible_response_range`。该分析是网格上的一次一因素统计，不是因果效应，也不含交互作用。

## 9. 候选方案审计与修复

`audit_candidates` 逐个检查输入中的 `candidate_plans`：

- 缺少参数或数值参数不是数值 → `invalid`，`reason` 说明原因。
- 求值后把域问题并入违反列表：类别值不在声明水平、枚举/定值参数不在允许值、含 `min` 与 `step` 的数值参数落在范围内但不在步长网格上（`D_<name>_level`）。
- 无硬违反 → `feasible`，附完整计划并与推荐方案比较 `equals_recommended`。
- 有硬违反 → 在“硬可行”网格点中选修复目标，键为（与给定点的层级距离 `plan_distance` 最小，完全可行优先，排序最优优先）。层级距离 = 各参数水平步数差之和：数值参数为位置比例差 ×（水平数 - 1），类别参数不同计 1。给出 `repaired`、`distance_steps`、`n_params_changed`、`changed`（from/to）、`target_is_fully_feasible`、修复后计划；若域内没有任何硬可行点则为 `infeasible`，`repair` 为 null。

## 10. 不可行诊断

`no_feasible` 时 `infeasibility_analysis` 在硬约束集合上做删减法求最小不可满足子集（MUS）：

- `sat(ids)`：是否存在非 undetermined 的网格点不违反 `ids` 中任何约束。
- 从全部硬约束出发，按声明顺序尝试逐个删除，若删后仍不可满足则永久删除，最后剩下的即 `minimal_conflict_ids`。
- `drop_one_restores_feasibility`：单独去掉即可恢复可行的硬约束列表。
- 对 MUS 中每个约束，在“只违反它（violation 集合为其子集）”的见证点中按（超限量为数值者优先、超限量最小、排序最优）选最小违反点 `minimal_violation_point`，并由 `_describe_relaxation` 生成 `needed_change`（如把成本上限 130 提高到至少 164（+34 CNY）、放开某参数上界以允许 1.5（超 0.5 参数单位））。
- 输出 `escalate_to_human: true` 与 `recommended_action`：不要执行任何候选方案，请约束负责人批准某项放宽并写入 spec override 后重算。此时搜索计划 `runnable=false`。

## 11. 分轮确认搜索计划

`build_search_plan` 仅在存在可行方案时给出可执行计划（否则 `runnable=false` + 原因）：

- 预算参数：`total_budget`（默认取资源合同）、`max_runs`（`search.run_budget` 或 `booking` 的 `max_runs/run_budget/max_experiments/runs`，否则 `batch*max_rounds`）、`batch_size`（默认 2）、`max_rounds`（默认 3）。
- 第 1 轮：先取推荐方案（角色 `confirm_recommended`），再取与已选点层级距离均 >= 2.0 的次优可行点（`diverse_alternative`）以探测曲率；不足时退而取最近剩余点。历史中已测过的同参数点 `already_measured=true`、`new_run=false`，不计入新增成本；`cumulative_new_cost` 只累计新跑成本。
- 第 2..max_rounds 轮为模板：追加实测记录并重解后确认重新拟合的最优点（及一个相异备选），每轮预留 `budget_reserve` = 第 1 轮新增成本。
- 预算核对：`worst_case_cost = round1_new_cost * max_rounds`，`planned_new_runs_worst_case = min(round1_new + (max_rounds-1)*min(batch, max_runs), max_runs)`，给出 `within_budget`、`within_run_budget` 与说明。
- 停止条件 `stop_criteria`：`accept_optimum`（实测达到 预测最优 ∓ 容差 且硬约束仍成立；容差默认 2%）、`contradiction`（|实测-预测| > max(3×预测不确定度, 容差) 时暂停，二者为 0 时退化为 5% 预测响应或 1）、`no_improvement`（相邻轮最佳实测改善小于 `improvement_tolerance`，默认同容差）、`rounds`、`budget`、`observed_infeasibility`。`adaptation` 给出每轮后如何追加历史并重解。

## 12. 基线对照与消融

`compare_baselines` 在同一响应模型和枚举网格上重算两条朴素基线，并用原始模型重新评估基线点的真实成本与违反项：

- `naive_unconstrained_grid_opt`：去掉全部显式约束与成本/时间预算，只按响应取最优；
- `ignore_budget_contract`：保留域与非预算约束、忽略成本/时间预算合同。

每条基线给出参数、预测响应、预测成本、`feasible_in_original`、在原始约束下的硬/软违反说明，以及相对推荐方案的 `response_delta_vs_recommended`、`cost_delta_vs_recommended`。同时汇总给定候选方案的审计结果（状态、违反数、是否修复到推荐方案）。基线只用于说明约束与预算合同的作用，不是评分。
`solve_model` 默认把该对照写入结果顶层 `baseline_comparison`（即使计算失败也只写入 `error`，不丢推荐方案）；`verify_result`
重新求解时禁用基线字段（`with_baselines=False`），避免复核被非核心字段干扰。结果顶层 `basis_and_risks` 是
`evidence`/`risks`/`exception_handling` 的合并视图，`experiment_plan` 另含 `hypothesis` 与 `resources`（币种、单次/总预算、
时间预算、预约、价格项清单）。

## 13. 确定性、compose 与 verify

- 全流程无随机数、无系统时间依赖（`generated_at` 恒为 null，不读取本机时钟）；数值计算使用 Decimal，输出 JSON 使用固定键序和 `ensure_ascii=False`，同一输入与 override 重复运行逐字节一致。
- `compose_result`：按 `opt_io.map_contract_field` 把输出合同字段名/描述映射到规范字段（如 `best_plan` → `recommended_plan`、`stop_criteria` → `search_strategy`、`plan_audit` → `candidate_plans`、`validation_checks` → `validation`）；在结果顶层写入同名字段，记录每个合同字段的 `{field, description, mapped_from, status}`（`mapped/filled/present/present_null/missing`）；规范字段存在但值为 null 时记 `present_null` 且不列入缺口；`contract_gaps` 只列出值仍为 null 的字段，并把摘要追加到 `provenance.change_records`；`fills` 中非合同字段直接写入顶层。
- CLI `solve` 在规范化 case 定义 `output_contract` 时默认开启自动映射（`--contract` 仅作兼容保留，`--no-contract` 可关闭）：
  同一次运行中执行 `compose_result(spec, result, None)`，随后对合成结果做 `verify_result` 并把结论写回 `provenance.verification`，
  追加一条以 `solve:` 开头的变更记录；映射/复核阶段的任何异常被单独捕获，只记入 `diagnostics.warnings` 与 `change_records`，
  不会把已求出的方案替换成 undetermined。Python 接口 `solve_case(..., compose=True)` 等价于该自动映射路径。
- `verify_result`：检查 `case_id`、`contract_fields` 是否齐全（自动 compose 的结果即使仍有 gap 也通过存在性检查），
  重新独立求解（`with_baselines=False`）并逐项比较 `status`、推荐方案 `params/response/cost/violations`（数值相对容差 1e-6）、
  候选方案 `(id, status)` 顺序；返回 `{passed, checks, errors}`。任何人工改动推荐点数值都会导致对应检查 fail。

## 14. 顶层约束清单与 validation 复核

- 结果顶层 `constraints` 以精简形式列出模型实际采用的约束（显式 + 自动 `D_*`、`R_budget`、`R_time`），按定义顺序：只保留
  `id/kind/severity`（自动约束加 `auto`）、边界或取值（`param/min/max/strict`、`value`）或截断到 160 字符的表达式文本，并给出
  `status_on_recommended`：无推荐方案为 `not_evaluated`；推荐方案硬违反列表包含该 id 为 `violated`；软违反列表包含为 `violated_soft`；否则 `satisfied`。
  完整约束原文与来源在 `diagnostics.constraints_applied`，避免结果体积随输入文本膨胀。
- 结果 `validation.required_checks` 把输入的 `validation_requirements` 精简为 `{id, item, status}` 加可选 `method/owner/source`（超长截断到 200/120/80 字符）；
  `automated_checks` 每项仅 `{id, status}`，把每条约束的 `status_on_recommended` 与参数域检查（`D_all_parameters`，推荐方案取值是否落在声明水平或步长格点，
  `_plan_domain_issues`）汇总为检查项，`violated`/`violated_soft` 另给出对应 id 列表。
- `validation.status` 判定：无推荐方案 → `no_plan_to_validate`；存在 `violated` → `hard_violation_found`；仅有 `violated_soft` →
  `soft_violations_only`；否则 `all_automated_checks_passed`。该块只做自检汇总，不改变 `status`，也不改变 `provenance.verification` 的四个检查名；
  `_validation_block` 若抛异常则退回最小块（`status: not_run` + `error`），不影响求解结果。

## 15. 规范化容错规则

- 键名识别不区分大小写，先按别名表在 `_search_scopes`（顶层 + `case_data`、`experiment`、`optimization_problem` 等容器键）内查找；
  响应优先取 dict/list 形式，纯字符串仅当能被解析为表达式或单个标识符时采用。
- 参数域支持 `domain: {min, max, step}` 字典、内层 `levels/allowed/options/choices/grid/items/enum/labels` 的 `values` 字典以及对象取值的解包。
- 表达式约束可从 `expr/expression/rule/formula/math/constraint/predicate/inequality/constraint_expr/...` 或字符串文本中抽取：
  先替换 `≤ ≥ × − ÷ ≠`、把自然语言比较短语（`must be|should be|has to be|is required to be|shall be` 去除，
  `at most|no more than|not more than`→`<=`，`at least|no less than|not less than`→`>=`）、去除 `math.`/`numpy.`/`np.` 函数前缀、
  `ln(`→`log(`，再把单 `=` 规范为 `==`；长度 ≤300 字符且必须含比较运算符。`if`/`then`/`a`/`b` 的表达式也可用
  `expr/formula/expression/predicate/constraint/...` 字典或含 `=` 的字符串。
- 表达式里可使用参数符号、`[name]`/`{name}` 占位符、参数 `name` 别名，以及主响应名/附加响应名别名；别名指向同一取值。
- 响应上下限：`min`/`max` 或 `limit/limits/acceptance/acceptance_criteria/acceptance_limits/acceptance_range` 规范化到
  `response.limits`，计算时转为自动硬约束 `R_response_limit*`；响应名/附加响应名上的 `bound`/`allowed`/`implies`/`not_both`
  约束改写为响应值表达式并在 notes 记录。
- 单价/数量与预约：`unit_price` 可为数值、含唯一数值的字符串（如 `"$0.50/kWh"`）或 `{"value": ...}`；`quantity` 可为数值、
  `"3 runs"` 字符串或含 `value/amount` 的字典；`budget: {"per_run": ..., "total": ...}` 展开为单次与总预算；预约字典保留原键并
  补充 `max_runs`、`available_hours`、`booked_hours`，时间预算键读取不区分大小写；`hypothesis` 抽取为 `hypothesis_text`。
- 证据支持 `sources` 字典的字典（`title/locator/quote`）与列表；`quote/excerpt/snippet/finding` 与条目文本不同时合并为
  `item: quote`，来源可取 `source/citation/locator/ref/id`。
- `hard_constraints`/`soft_constraints` 等拆分列表合并后按语义键去重，`soft` 覆盖同键 `hard`；重复 `id` 追加 `_2`、`_3` 后缀。
- `tolerance`/`uncertainty` 支持数值、对象或带 `±`/`+/-`/百分号/单位的字符串；`expr` 首部为 `lhs = rhs`（左侧单标识符或 `f(x)` 形式）时取右侧，并把 `^` 规范为 `**`、`≤ ≥ × − ÷ ≠` 换成 ASCII 运算符；参数域取值/边界/步长若是“数字 + 与声明单位一致的字符串”（如 `40 degC`、`5 min`）会先转成数值。
- 无法解析或引用未知变量/未知参数的约束不会中断求解：`expr`、`bound`、`allowed`、`implies`、`not_both`、`linear`、`forbidden`
  检查失败时降级为 `unsupported`（保留 `raw` 与 `reason`，记入 warning、`unsupported_constraints` 与 risks/confirmations），
  需在 override 中改写。
- 预算/时间/预约等标量字段若误放 dict/list 会被忽略或解包，不会因类型不符中断 `validate_spec`；非法取值在规范化或校验阶段以 warning/error 报告。

## 16. 错误回退与诚实结果

- CLI `solve` 捕获 `InputError`、`SystemExit`、`KeyboardInterrupt` 与任何未预期异常，不把 traceback 作为唯一输出；
  错误信息经 `_clean_msg` 清洗（反斜杠转 `/`、去盘符、私有路径片段替换为 `<path>`、空白压缩）。
- 回退结果 `_fallback_result` 保持完整顶层字段集：`status: undetermined`、`recommended_plan: null`、`infeasibility.message` 与
  `diagnostics.error` 记录原因、`validation.status: not_run`（`violated`/`violated_soft` 为空）、
  `basis_and_risks`（空 evidence/risks/exception_handling）、`baseline_comparison: null`、`provenance.generated_at: null`、`change_records` 含 `fallback:` 记录；
  能从输入读出 `case_id`/`title` 时写入，能规范化出合同字段时写出同名 null 字段、`contract_fields` 与 `contract_gaps`。
- 回退结果写出到 `--out`（及可选 `--report`）后，CLI 退出码一律为 1（标准输出给出 `status: undetermined` 与原因，stderr 说明求解失败），
  这样缺失的 `--spec` 文件、非法参数域等不会被误当成成功求解；其它子命令（`inspect`/`compose`/`verify`/`demo`）的异常由 `main`
  统一转成 `optplan.py: error: ...` 与退出码 1。
