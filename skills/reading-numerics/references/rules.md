# 规则参考 · 参数、容差、环境、归因与结论

本文件是实现 `scripts/np_params.py`、`scripts/np_compare.py`、`scripts/np_converge.py`、`scripts/np_intake.py` 与 `scripts/numrepro.py` 中判定逻辑的权威说明。规则全部离线、确定性，数值比较尽量使用 `fractions.Fraction` 做精确运算，不使用浮点近似去「碰运气」。

## 1. 参数溯源与单位（np_params.py）

### 1.1 名称与别名

- 参数名归一：转小写，非字母数字字符替换为 `_`，合并重复 `_`，去首尾 `_`。
- case 可提供 `param_aliases`（如 `{"timeout": "timeout_s"}`），在归一并判定来源之前应用，用来把同一量的不同写法合并。
- 每个条目必须带 `name`、`value`；`source`、`locator`、`unit`、`scope`/`method`、`priority`、`note` 可选。`value` 为对象或数组时记诊断 `param_value_unsupported` 并跳过该条。
- `parameters` 写成映射时由 `np_params.coerce_entries` 展开（字典键按字典序）：标量值 → `{name, value}`；对象含 `value`/`val`/`reported`/`claimed`/`number`/`setting` → 单条规格；含 `values`/`entries`/`occurrences`/`candidates`/`sources`/`items`/`reports` 列表 → 逐项展开并继承 `source`、`unit`、`locator`、`note` 等元键；其余对象按键名当来源（如 `{"paper_body": 2, "repo_config": 4}`）逐来源生成条目。空对象或只有元键时保留单条；展开结果参与正常的优先级与冲突判定，并记诊断 `parameters_coerced`。

### 1.2 来源优先级与分类

| source（含别名） | 优先级 | 分类 classification |
| --- | --- | --- |
| `paper_body` / `paper` / `paper_text` / `main_text` / `abstract` | 40 | `explicit_reported` |
| `appendix` / `paper_appendix` / `supplement` / `supplementary` | 30 | `explicit_reported` |
| `repo_config` / `repo` / `config` / `readme` | 20 | `inferred_from_code` |
| `code_default` / `code` / `default` | 10 | `inferred_from_code` |
| `assumption` / `self_assigned` / `manual` / `inferred` | 0 | `self_assigned` |

- 缺少 `source`：诊断 `param_source_missing`，按 `assumption`（0）记录。
- 未知 `source`：诊断 `param_source_unknown`，按 `assumption`（0）记录。
- `priority` 可显式覆盖（整数），也可以由 case 的 `source_priority` 覆盖；非整数则诊断 `param_priority_invalid` 并回退默认优先级。

### 1.3 单位表

数值先解析为精确十进制分数，再乘以换算因子得到「基准值」用于冲突判定。

| 维度 | 单位与基准因子 |
| --- | --- |
| time | `ns` 1e-9, `us` 1e-6, `ms` 1/1000, `s` 1, `min` 60, `h` 3600（别名 sec/second/seconds→s，hr/hour/hours→h） |
| length | `mm` 1/1000, `cm` 1/100, `m` 1, `km` 1000 |
| memory | `b` 1, `kb` 1000, `mb` 1e6, `gb` 1e9, `kib` 1024, `mib` 1024^2, `gib` 1024^3（byte/bytes→b） |
| ratio | `%` 1/100, `ppm` 1e-6（pct/percent/percentage→%） |
| count | `count`, `panels`, `iterations`, `epochs`, `steps`, `samples`, `nodes`, `workers`，因子 1 |
| 无量纲 | 空单位或 `none`/`unitless`/`fraction`，维度 `none` |

- 未知单位：发出诊断 `param_unit_unknown` 与条目警告 `unknown_unit:<unit>`，不换算，按「未知维度 + 原数值 + 原单位文本」参与比较（只有完全相同写法才视为同值）。
- 非数值（字符串、布尔等）按文本归一（去空白、转小写）比较。

### 1.4 冲突与裁定

- 同一参数（同一作用域）内，按「基准值 + 维度」去重得到不同取值键。只有一个取值键时不冲突；多个取值键即冲突。
- 排序：`(-priority, 录入顺序)`。最高优先级上只有一个取值键 → 状态 `resolved`，取该组第一条为代表；记录 `conflict: true` 与备注 `conflict_resolved: ...`。
- 最高优先级上出现多个取值键（同优先级冲突）→ 状态 `unresolved_conflict`，`value: null`，分类 `unresolved_conflict`，备注 `unresolved_conflict: ...`。绝不私自挑选。
- 冲突记录列表 `conflicts` 每项包含 `name`、`resolution`（`resolved`/`unresolved`）与各候选。
- `alternatives`：代表值以外的其他不同取值，按优先级从高到低，附来源、原始文本、单位、位置。
- `required_params`（或别名 `required`）列出必须给出的参数：完全缺失时状态 `missing_required`、分类 `missing_required`，进入 `missing_required` 列表并阻塞相关方法运行；可选缺失为 `missing_optional`。
- 方法 `params` 声明的参数名即使没有条目也会进入参数台账（`missing_optional`；若同名在 `required_params` 则为 `missing_required`）。
- 未提供显式作用域的参数归入 `global`；带 `scope`/`method` 的参数与该方法的全局参数放入同一组，按同样的「归一化 + 单位换算 + 优先级」规则解析，解析结果与全局不同的方法记入 `resolved_by_method`，并单独生成该上下文下的冲突记录。若任一方法上下文中某必需参数缺失，该参数进入 `missing_required`。

## 2. 声称值、预注册容差与比较（np_compare.py）

### 2.1 声称值录入

- claim 字段别名：`id`/`claim_id`；`method`/`method_id`/`candidate`；`metric`/`name`/`key`/`quantity`；`value`/`paper_value`/`reported_value`/`target`/`reported`/`claimed_value`；`value_text`/`literal`/`display`/`reported_text`/`printed`/`displayed`；`tolerance`/`tol`/`pre_registered_tolerance`/`preregistered_tolerance`/`acceptance_tolerance`/`tolerance_preregistered`/`allowed_error`/`acceptance`；`locator`/`location`/`evidence`/`source`；`quote`/`evidence_quote`/`excerpt`/`verbatim`/`source_text`（原文引用，清洗并截断 300 字符，保留在逐条记录的 `quote`）；`required` 默认 true（`optional: true` 或 `required: "false"` 视为 false）。
- `claims` 写成映射时按 `id -> 值/对象` 展开（值非对象视为 `{id, value}`），整份输入仍保留原映射；数值缺省或非法时按原规则落 `invalid_claim`。
- 容差可按非负标量给出（记作 `{abs: 标量}`）；claim 未带容差时，可用顶层 `abs`/`rel`/`abs_tol`/`rel_tol`/`atol`/`rtol`/`mode`/`direction` 拼出容差。
- 声称值必须是有限数值（整数、浮点或可解析的十进制字符串）。无法解析时状态 `invalid_claim`，原因 `paper_value_not_numeric`；保留原文本作证据，不猜测数字。能精确解析但超出 float64 表示范围（如 `1e400`、下溢为 0 的字面量）时同为 `invalid_claim`，原因 `paper_value_out_of_range`（open），不抛异常。
- 缺少 `id` 时自动生成 `<method>::<metric>`；重复 id 依次加后缀 `#2`、`#3`。
- `value_text` 决定显示的十进制位数：如 `"0.1839072"` 表示 7 位小数，半 ulp = `5e-8`；科学计数法 `"1e-12"` 最后一位单位为 `1e-12`，半 ulp = `5e-13`。

### 2.2 容差解析

- 非负有限标量（数字或十进制字符串）等价于 `{abs: 标量}`；负标量、不可解析标量或超出 float64 范围的标量 → `tolerance_invalid`。
- `abs`（别名 `abs_tol`/`atol`/`absolute`/`abs_error`/`absolute_error`，默认 0）与 `rel`（别名 `rel_tol`/`rtol`/`relative`/`rel_error`/`relative_error`，默认 0）必须是非负有限数；绝对值超出 float64 范围（如 `1e400`）同样视为非法（诊断 `tolerance_invalid`，说明 abs/rel tolerance exceeds the float64 range）。
- `mode`：`sum`（默认，`abs + rel*|ref|`；别名 `additive`/`combined`）或 `max`（`max(abs, rel*|ref|)`；别名 `either`/`or`）。
- `direction`：`two_sided`（默认）、`upper_bound`、`lower_bound`；可在 claim 或其 tolerance 内给出（别名 `bound`/`relation`），或用 case 的 `tolerance_policy.direction` 作为默认。取值别名：`abs`/`absolute`/`symmetric`/`both`/`exact`/`equal`/`==` → `two_sided`；`upper`/`upper-bound`/`upperbound`/`at_most`/`le`/`<=`/`max` → `upper_bound`；`lower`/`lower-bound`/`lowerbound`/`at_least`/`ge`/`>=` → `lower_bound`。
- 容差来源：claim 自带 → `claim`；否则用 `tolerance_policy.default` → `policy`；都没有 → `tolerance_missing`（原因 `tolerance_not_preregistered`）。
- 非法容差（负数、非法 mode/direction、非对象、超出 float64 范围）→ `tolerance_invalid`（原因 `invalid_tolerance`），并附诊断 `tolerance_invalid`。

### 2.3 精确比较流程

记 `ref` 为论文声称值（精确分数），`meas` 为实测值（float 经 `Fraction(repr(x))` 精确化），`err = meas - ref`，`abs_err = |err|`。

1. `allowed = abs + rel*|ref|`（sum）或 `max(abs, rel*|ref|)`（max）。
2. 超出量 `excess`：`two_sided` 为 `abs_err - allowed`；`upper_bound` 为 `err - allowed`；`lower_bound` 为 `-err - allowed`。
3. `excess <= 0` → `match`（恰好等于边界算匹配）。
4. 否则若 `excess <= half_ulp`（声称值显示位数的一半单位）→ `indeterminate_within_paper_rounding`，原因 `paper_rounding`：论文显示精度不足以区分匹配与不匹配，应保留未决并请求更多位数，不得硬判。
5. 否则判 `mismatch`；再检查 float64 噪声下限 `noise_floor = max(1, |ref|, |meas|) * 2^-47`。若 `abs_err <= noise_floor` → 原因 `floating_point_noise`（容差设得比浮点噪声还紧）。
6. 其余进入归因流程（见第 4 节）。

实测值接受数值或十进制数字字符串（运行器把 `"4.0"` 这类字符串转为有限 float64；超出 float64 范围的整数/数值记 `metric_not_numeric` 并剔除）。实测值非有限（NaN/Inf/非数值）→ `invalid_measurement`，原因 `non_finite_metric`。

### 2.4 状态一览

| status | 含义 |
| --- | --- |
| `match` | 在预注册容差与方向内 |
| `mismatch` | 超出容差且超出论文舍入半 ulp，需要归因 |
| `indeterminate_within_paper_rounding` | 超出容差但落在论文显示舍入不确定区间内 |
| `missing_measurement` | 方法未找到/被阻塞/运行失败/未输出该指标 |
| `tolerance_missing` | 没有预注册容差 |
| `tolerance_invalid` | 容差对象非法，或容差值超出 float64 范围 |
| `invalid_claim` | 论文声称值不可解析为数值，或超出 float64 范围 |
| `invalid_measurement` | 实测指标非数值或非有限 |

## 3. 环境规格比对

- `environment.required`（对象或 `{key, spec, severity, affects, locator}` 列表）对比 `environment.observed`；`observed` 支持点号嵌套查找（如 `packages.numpy`）。
- 规格语法：逗号分隔的多个子句按 AND 组合；操作符 `==`、`!=`、`>=`、`<=`、`>`、`<`、`~=`；`==3.11.*` 为前缀通配。无操作符时按文本/数值版本比较（`3.11` 与 `3.11.0` 视为相等）；完全相等（如种子 `2024`）直接匹配。
- 版本解析：提取字符串中的整数序列；`~=X.Y.Z` 表示 `>=X.Y.Z` 且前缀 `X.Y` 相同；版本段数不同时右侧补零。
- 结果状态：`match`、`mismatch`、`unknown`（observed 缺失或为 null）、`invalid_spec`（规格无法解析）。
- 严重度默认：key 含 `python`、`seed`、`numpy`、`scipy`、`torch`、`float`、`backend`、`device`、`cuda`、`package` 之一为 `high`，其余 `medium`；可显式覆盖。
- `affects` 为空表示影响所有 claim；否则只影响列出的 claim id / 指标名 / 方法 id（或 `*`、`all`）。
- 运行时补测（`with_runtime_probe`）：`required` 中缺失的 `observed` 键按实际运行时填写——`python`/`python_version` → `platform.python_version()`，`implementation` → `platform.python_implementation()`，`platform` → `sys.platform`，`float_mode`/`floating_point_mode` → `ieee754-binary64`，`system`/`os` → `platform.system()`，`machine`/`arch`/`architecture` → `platform.machine()`；`packages.<name>`/`package.<name>`/`packages_<name>`/`package_<name>` 或常见包名（numpy、scipy、pandas、torch、sklearn、scikit-learn、matplotlib、sympy、mpmath）→ `importlib.metadata.version(name)`。探测不到不写入（保持 `unknown`），已有 `observed` 值不覆盖。
- 每条 finding 附 `observed_source`：`runtime_probe`（本次补测）、`case`（case 自带 observed）或 `null`（缺失或未知）。

## 4. 归因规则

归因只在 `mismatch` 且尚无归因时进行，优先级如下：

| 顺序 | cause | confidence | 触发条件 |
| --- | --- | --- | --- |
| 1 | `parameter_conflict_sensitive` | `confirmed` | 冲突参数用文档化的备选值（含单位换算到代表值单位）做反事实重跑后该 claim 变为 `match` |
| 2 | `environment_mismatch` | `suspected` | 存在适用于该 claim 且状态为 `mismatch`/`unknown`/`invalid_spec` 的环境项 |
| 3 | `implementation_version_diff` | `suspected` | 方法元数据 `pinned_version`/`pinned_commit` 与候选 `version`/`commit` 不一致 |
| 4 | `paper_under_specified` | `suspected` | 方法用到了 `self_assigned` 参数（如随机种子、未报告默认值） |
| 5 | `unexplained` | `open` | 以上都不成立；不得断言论文有误，应升级人工复核 |

非 mismatch 的固定原因：`paper_rounding`（confirmed）、`floating_point_noise`（confirmed）、`non_finite_metric`（confirmed）、`paper_value_not_numeric`（open）、`paper_value_out_of_range`（open）、`tolerance_not_preregistered`（open）、`invalid_tolerance`（open）。`missing_measurement` 的原因均为 confirmed：`method_not_found`、`execution_disabled`、`parameter_unresolved`、`missing_required_parameter`、`method_run_failed`、`missing_implementation_output`。

敏感性重跑预算：整个 case 最多 6 次额外运行，每个冲突参数最多取前 3 个备选值；仅当方法未被阻塞时才运行。

## 5. 结论与置信度

只统计 `required` 不为 false 的 claim（默认全部必需）。

| 条件（按顺序判断） | verdict |
| --- | --- |
| 没有必需 claim，或必需 claim 中无 `match` 且无 `mismatch` | `cannot_determine` |
| 必需 claim 中无 `match` 但存在 `mismatch` | `not_reproduced` |
| 至少一条 `match`，但存在 mismatch/missing/indeterminate/tolerance/invalid 任一残留 | `partially_reproduced` |
| 全部必需 claim 为 `match`，但存在高严重度环境不一致、未决参数/缺失必需参数或阻塞性材料缺失 | `partially_reproduced` |
| 全部必需 claim 为 `match` 且无条件缺失 | `reproduced` |

`conditions` 会列出 `environment_mismatch:<key>=<status>`、`unresolved_parameters:<names>`、`blocking_materials_missing:<ids>`、必需收敛研究的 `convergence_match:<ids>` 与 `convergence_mismatch:<ids>`，以及在 `reproduced` 时的 `resolved_parameter_conflicts:<names>`。

置信度：存在未决或缺失的必需参数 → `low`；否则若弱状态（indeterminate/missing/tolerance 缺失或非法/invalid claim/invalid measurement）超过必需 claim 的一半 → `low`；否则若存在任一弱状态、环境 `unknown`/`invalid_spec`、open 归因，或任一必需收敛研究处于 `mismatch`/`indeterminate_roundoff_limited`/`missing_measurement`/`tolerance_missing`/`tolerance_invalid`/`invalid_study` → `medium`；否则 `high`。

## 6. 朴素基线（仅用于自测对照）

`baseline` 子命令把实测值与论文值四舍五入（`ROUND_HALF_UP`）到声称值的小数位数后直接判等：相等即 `match`，否则 `mismatch`，无测量即 `missing_measurement`，不给容差、舍入区间、噪声或归因。其结论规则：全 match → `reproduced`；全 missing → `cannot_determine`；其余 → `not_reproduced`。对收敛研究，`naive` 只看各层误差是否严格递减：递减即 `match`，否则 `mismatch`，层不足或方法失败记 `missing_measurement`；它不比对 `claimed_order`，也不检查噪声下限（误差已落入浮点噪声仍可能判 `match`）。`rigorous` 使用 `np_converge` 的噪声下限、观测阶与预注册容差。`baseline` 的 `convergence` 块给出两者的 `status_correct`、`cause_correct`、`studies_total`、`overclaim_studies`、`wrong_causes` 与逐研究 `rows`。该基线用于演示为何必须预注册容差并区分「论文舍入」「浮点噪声」与「阶不符」，不代表官方评分口径。

## 7. 收敛研究（np_converge.py）

### 7.1 误差、参考值与噪声下限

- 每层用独立运行（`run_tag=conv_<study_id>_L<k>`）调用方法，把解析出的参数值替换该层参数后取 `metric` 的实测值 `val`；`val`、`ref` 均按 `Fraction(repr(x))` 精确化。
- `reference` 声明时 `ref` 为声明值；省略时取最细层（`values` 排序后的最后一层）首个成功实测值作参考并标 `reference_source: "finest_level"`。此时该层误差 `e = 0`，必落入噪声下限（标记 `roundoff_limited`），因此不给出最细层的相邻观测阶，声明 `claimed_order` 时按 7.3 落 `indeterminate_roundoff_limited`；需要判阶时请显式给出 `reference`。
- 每层误差 `e = |val - ref|`；噪声下限 `noise = max(1, |ref|, |val|) * 2^-47`；`e <= noise` 即 `roundoff_limited`。

### 7.2 观测阶与拟合阶

- 层按「粗 → 细」排列：`refine=increase` 时参数升序，`refine=decrease` 时参数降序；相邻层参数比 `ratio = max(p_prev,p_cur) / min(p_prev,p_cur) > 1`（与细化方向无关）。
- 相邻层观测阶 `p = ln(e_prev / e_cur) / ln(ratio)`；要求 `e_prev > 0`、`e_cur > 0`、`ratio > 1`，否则该层对无观测阶。误差比 `error_ratio = e_prev / e_cur`（`e_cur = 0` 时为空）。参数比 `ratio`、误差比或其 float64 值超出可表示范围时该层对无观测阶。
- 一个相邻层对「可用」当且仅当：有观测阶，且当前层与上一层都未 `roundoff_limited`。`observed_order` 取最后一个可用对的观测阶（最细可用层），`median_order` 为可用观测阶的中位数；`order_gap = observed_order - claimed_order`。
- `fit_order`：在所有未 `roundoff_limited` 且 `e > 0` 的层上，对 `ln(e)` 关于 `ln(parameter)` 做最小二乘斜率；`refine=increase` 取斜率相反数、`refine=decrease` 取斜率本身，使细化方向上的收敛阶为正；有效层少于 2 个、或某层参数/误差的 float64 值非有限或不为正时为空。
- `stability.flags` 记录 `insufficient_levels`（有效误差层少于 2）、`non_monotonic_error`（细化方向上误差升高）、`roundoff_limited_fine_level`（最细层以外出现噪声受限层）、`error_exceeds_reference_scale`（某层误差大于 `max(1, |ref|)`）；`stability.monotone` 为是否无 `non_monotonic_error`。

### 7.3 研究状态与原因（按判断顺序）

| 顺序 | status | cause | 触发 |
| --- | --- | --- | --- |
| 1 | `invalid_study` | `invalid_study_spec` | 缺 `method`/`parameter`/`metric`、`values` 少于两个互异正数、`claimed_order` 非数值；或数值超出 float64 范围：层级值 `level_value_out_of_range`、`reference_out_of_range`、`claimed_order_out_of_range`（问题列表记在研究 `spec_problems` 与诊断中） |
| 2 | `missing_measurement` | 由首个失败层决定：`method_not_found`、`execution_disabled`、`parameter_unresolved`、`missing_required_parameter`、`study_budget_exceeded`（16 次研究运行预算耗尽）、`method_run_failed`（运行非 `ok`）、`non_finite_metric`（指标非有限）、`missing_implementation_output`（方法未输出该指标） | 任一层的 `run_status` 不是 `ok` |
| 3 | `invalid_study` | `missing_reference` | 未声明 `reference` 且没有可用实测值作参考 |
| 4 | `informational` | — | 未声明 `claimed_order`，只报告观测阶、拟合阶与稳定性 |
| 5 | `tolerance_invalid` | `invalid_tolerance` | `order_tolerance` 非法（负、非数值、非有限、非法对象、超出 float64 范围） |
| 6 | `tolerance_missing` | `tolerance_not_preregistered` | 声明了 `claimed_order` 但没有 `order_tolerance` |
| 7 | `indeterminate_roundoff_limited` | `floating_point_noise` | 没有可用的相邻观测阶，或最细层 `roundoff_limited` |
| 8 | `mismatch` | `non_monotonic_error` | 细化方向上误差未单调下降（且未被第 7 条截住） |
| 9 | `match` | — | `|observed_order - claimed_order| <= order_tolerance`（恰好边界算匹配） |
| 10 | `mismatch` | `order_outside_tolerance` | 观测阶与声称阶之差超出容差 |

每个研究附带 `action`（人工复核建议）；`sources` 收录研究的 `locator`（`used_for: study:<id>`）与 `reference_locator`（`used_for: study_reference:<id>`）。

### 7.4 与 verdict、置信度、产物的联动

- 只有 `required: true` 的研究影响结论：`match` 追加 `convergence_match:<ids>`，`mismatch` 追加 `convergence_mismatch:<ids>`，且当 verdict 当前为 `reproduced` 时降为 `partially_reproduced`（basis 记录说明）；其余情况 verdict 不变。
- 任一必需研究处于 7.3 的弱状态（第 7 条及以后除 `informational` 外的非 `match` 状态）时，`high` 置信度降为 `medium`。
- `report.summary` 增加 `convergence_total`、`convergence_match`、`convergence_mismatch`、`convergence_indeterminate`、`convergence_missing`；`uncertainty` 为每个状态不是 `match`/`informational` 的研究写一条 `{kind: "convergence", ref: study_id, status, cause, action}`；`limitations` 为每个状态不是 `match` 的研究写一行说明。
- `convergence.csv` 列固定为 `study_id,method,parameter,metric,level,parameter_value,run_status,metric_value,error,error_ratio,observed_order,noise_floor,roundoff_limited,study_status,cause`，每层一行，UTF-8 无 BOM、`
` 换行；没有收敛研究时不写该文件。

## 8. 输入包适配（np_intake.py）

`intake` 只做结构适配并保留溯源，不执行候选代码、不改写论文声称值，也不臆造容差。

- 别名映射（仅当主键不存在时使用，原键仍保留在草稿中）：`candidate_methods`/`method_list`/`candidates`/`implementations` → `methods`；`paper_claims`/`reported_results`/`reported_values`/`paper_results`/`table_values`/`reported_metrics`/`expected_metrics`/`targets` → `claims`；`parameter_entries`/`paper_parameters`/`params`/`hyperparameters` → `parameters`；`required_parameter_names` → `required_params`；`parameter_aliases` → `param_aliases`；`tolerances`/`default_tolerance`/`tolerance_default` → `tolerance_policy`；`env`/`runtime_environment` → `environment`；`files`/`artifacts`/`resources`/`inputs` → `materials`；`convergence_studies`/`grid_studies`/`studies`/`step_studies` → `convergence`；`source_ranks` → `source_priority`；`expected_audit` → `audit_expected`；`contract`/`output_requirements` → `output_contract`；`caseId` → `case_id`。
- 扫描规则：`os.walk` 输入包根（默认输入目录或 case 文件所在目录），跳过隐藏文件/目录（`.` 开头）、`__pycache__`、`node_modules`、符号链接与 case 文件自身，按名称排序累计最多 200 个文件，超出时停止并在 `warnings` 记录；对每个文件生成 `materials` 条目 `{id, kind, status: "provided", blocking: false, path, sha256, bytes, locator: {source: "input package", path}, note}`（`note` 为首行非空文本摘录；超过 4 MiB 的文件 `sha256` 为空串、只记字节数；已出现的同路径不重复登记）；`kind` 按扩展名映射为 `code`/`document`/`paper_or_document`/`table_or_data`/`config_or_data`/`config`/`notebook`/`log`/`file`。
- 候选脚本探测：`.py` 文件中同时出现（`__main__` 或 `def main`）、`json`、（`sys.argv` 或 `argparse`）、（`metrics` 或 `output`）的视为候选方法；方法 `path` 为相对草稿输出目录的路径（跨目录时可能以 `../` 开头，另存包内相对路径 `package_path`），`id` 取文件名主干，`params` 用正则嗅探 `params.get("name")` / `params["name"]` / `payload.get("params", ...).get("name")` 形式读取的参数名（最多 12 个）。仅当原 case 未声明 `methods` 时才用探测结果填充 `methods`。若 case 已声明 `methods`，`intake` 不做候选探测，但对缺 `command` 的声明方法读取脚本源码嗅探接口与参数名（补全 `command`/`params`），提供输出路径时把 `path` 改写为相对草稿输出目录（`_relative_method_path`）并记录包内相对路径 `package_path`，推断结果写入 `notes`。
- 接口嗅探：候选中匹配 `add_argument('--flag')` 的旗标里，名称含 `out`/`result`/`metric` 的取作输出旗标、含 `param`/`input`/`case`/`config` 的取作输入旗标；两者不同且都存在时写入 `interface: "cli-flags"` 与 `command: ["{python}", "{script}", <输入旗标>, "{input}", <输出旗标>, "{output}"]`；只有输入旗标时写入 `interface: "cli-flags-input"` 与 `command: ["{python}", "{script}", <输入旗标>, "{input}"]`（输出从 stdout JSON 解析）。`_intake.methods_in_draft` 同步记录 `command`。
- 草稿构建时 `claims` 映射由 `claims_from_mapping` 转成条目，`parameters` 映射由 `np_params.coerce_entries` 展开；`run` 阶段对未先跑 `intake` 的原始输入也会做同样归一，并在 `diagnostics` 记 `claims_coerced`/`parameters_coerced`。
- 补全 `environment.observed`（`python`、`implementation`、`platform`、`float_mode`，仅在缺失或为空时写入），保留已有 `required`；没有 claims 时写入提醒性 `notes`；草稿生成后必须人工核对 `_intake` 块（`source_case`、`scanned_files`、`methods_in_draft`、`discovered_candidate_scripts`、`discovered_material_ids`、`observed_env_filled`、`aliases_applied`、`notes`、`warnings`）再用于 `run`。
- 诊断：输入不存在或输入目录无 JSON 抛 `NumReproError`（退出码 2，`input_missing`/`case_json_missing`）；输出路径是文件抛 `intake_out_invalid`；非空输出目录未加 `--force` 抛 `intake_out_exists`。

## 9. 方法接口、参数嗅探与默认值审计（np_intake.py / np_runner.py）

- 运行器写入候选输入 JSON 时，除 `case_id, method_id, params, seed, run_tag` 外，还为每个参数附同名顶层扁平键（如 `payload['scale']`），兼容直接读取扁平键的脚本；运行记录新增 `params`（本次解析后的实际入参快照）、`script_sha256`/`script_bytes`（脚本文件内容哈希与字节数；内联代码为空）、`implicit_defaults`、`missing_params`。
- 已声明方法缺 `command` 时由 `recover_declared_methods` 解析 `argparse` 旗标：`cli-flags` → `["{python}", "{script}", in_flag, "{input}", out_flag, "{output}"]`；`cli-flags-input` → `["{python}", "{script}", in_flag, "{input}"]`（输出走 stdout JSON）。恢复结果写入 `_recovery`（`interfaces` 与 `original_methods`），原始 `methods` 保存在 `result.json.input_preserved`。
- 参数嗅探（`sniff_params`）只从 `params.get("name")`、`params["name"]`、`payload.get("params", ...).get("name")` 提取参数名（最多 12 个），用于补全空 `params`；不解析默认值。
- 参数使用审计（`sniff_param_usage`）额外识别默认值：正则匹配 `params.get("name", default)`、`payload.get("params", ...).get("name", default)` 与 `params["name"]`；`default` 经 `ast.literal_eval` 仅接受标量字面量（数字/布尔/字符串/None，非有限浮点忽略），否则视为无默认值。
- 审计在全部运行完成后对每个已运行方法执行（跳过 `blocked`/`missing_script`/`bad_spec`）：将嗅探到的参数名与本次 `params` 键按参数名归一规则比较。case 未提供且有字面默认值 → 写入 `implicit_defaults[name] = default`；未提供且无默认值 → 写入 `missing_params`。
- base 运行额外产生诊断：`method_default_used`（使用脚本默认值，附参数名与默认值文本）与 `method_param_unrecorded`（读取无默认值且未登记的参数）；存在默认值的 base 方法还会在报告 `limitations` 追加 `Implicit script defaults: ...` 一行。脚本默认值仅作审计提示，不写入参数台账、不参与优先级裁定，也不影响 verdict。

