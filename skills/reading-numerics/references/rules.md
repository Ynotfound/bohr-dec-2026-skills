# 规则参考 · 参数、容差、环境、归因与结论

本文件是实现 `scripts/np_params.py`、`scripts/np_compare.py` 与 `scripts/numrepro.py` 中判定逻辑的权威说明。规则全部离线、确定性，数值比较尽量使用 `fractions.Fraction` 做精确运算，不使用浮点近似去「碰运气」。

## 1. 参数溯源与单位（np_params.py）

### 1.1 名称与别名

- 参数名归一：转小写，非字母数字字符替换为 `_`，合并重复 `_`，去首尾 `_`。
- case 可提供 `param_aliases`（如 `{"timeout": "timeout_s"}`），在归一并判定来源之前应用，用来把同一量的不同写法合并。
- 每个条目必须带 `name`、`value`；`source`、`locator`、`unit`、`scope`/`method`、`priority`、`note` 可选。`value` 为对象或数组时记诊断 `param_value_unsupported` 并跳过该条。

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
- 未提供显式作用域的参数归入 `global`；带 `scope`/`method` 的参数与该方法的全局参数放入同一组，按同样的「归一化 + 单位换算 + 优先级」规则解析，解析结果与全局不同的方法记入 `resolved_by_method`，并单独生成该上下文下的冲突记录。若任一方法上下文中某必需参数缺失，该参数进入 `missing_required`。

## 2. 声称值、预注册容差与比较（np_compare.py）

### 2.1 声称值录入

- claim 字段别名：`id`/`claim_id`；`method`/`method_id`/`candidate`；`metric`/`name`/`key`/`quantity`；`value`/`paper_value`/`reported_value`/`target`；`value_text`/`literal`/`display`/`reported_text`；`tolerance`/`tol`；`locator`/`location`/`evidence`/`source`；`required` 默认 true。
- 声称值必须是有限数值（整数、浮点或可解析的十进制字符串）。无法解析时状态 `invalid_claim`，原因 `paper_value_not_numeric`；保留原文本作证据，不猜测数字。
- 缺少 `id` 时自动生成 `<method>::<metric>`；重复 id 依次加后缀 `#2`、`#3`。
- `value_text` 决定显示的十进制位数：如 `"0.1839072"` 表示 7 位小数，半 ulp = `5e-8`；科学计数法 `"1e-12"` 最后一位单位为 `1e-12`，半 ulp = `5e-13`。

### 2.2 容差解析

- `abs`（别名 `abs_tol`/`absolute`，默认 0）与 `rel`（别名 `rel_tol`/`relative`，默认 0）必须是非负有限数。
- `mode`：`sum`（默认，`abs + rel*|ref|`）或 `max`（`max(abs, rel*|ref|)`）。
- `direction`：`two_sided`（默认）、`upper_bound`、`lower_bound`；可在 claim 或其 tolerance 内给出，或用 case 的 `tolerance_policy.direction` 作为默认。
- 容差来源：claim 自带 → `claim`；否则用 `tolerance_policy.default` → `policy`；都没有 → `tolerance_missing`（原因 `tolerance_not_preregistered`）。
- 非法容差（负数、非法 mode/direction、非对象）→ `tolerance_invalid`（原因 `invalid_tolerance`），并附诊断 `tolerance_invalid`。

### 2.3 精确比较流程

记 `ref` 为论文声称值（精确分数），`meas` 为实测值（float 经 `Fraction(repr(x))` 精确化），`err = meas - ref`，`abs_err = |err|`。

1. `allowed = abs + rel*|ref|`（sum）或 `max(abs, rel*|ref|)`（max）。
2. 超出量 `excess`：`two_sided` 为 `abs_err - allowed`；`upper_bound` 为 `err - allowed`；`lower_bound` 为 `-err - allowed`。
3. `excess <= 0` → `match`（恰好等于边界算匹配）。
4. 否则若 `excess <= half_ulp`（声称值显示位数的一半单位）→ `indeterminate_within_paper_rounding`，原因 `paper_rounding`：论文显示精度不足以区分匹配与不匹配，应保留未决并请求更多位数，不得硬判。
5. 否则判 `mismatch`；再检查 float64 噪声下限 `noise_floor = max(1, |ref|, |meas|) * 2^-47`。若 `abs_err <= noise_floor` → 原因 `floating_point_noise`（容差设得比浮点噪声还紧）。
6. 其余进入归因流程（见第 4 节）。

实测值非有限（NaN/Inf/非数值）→ `invalid_measurement`，原因 `non_finite_metric`。

### 2.4 状态一览

| status | 含义 |
| --- | --- |
| `match` | 在预注册容差与方向内 |
| `mismatch` | 超出容差且超出论文舍入半 ulp，需要归因 |
| `indeterminate_within_paper_rounding` | 超出容差但落在论文显示舍入不确定区间内 |
| `missing_measurement` | 方法未找到/被阻塞/运行失败/未输出该指标 |
| `tolerance_missing` | 没有预注册容差 |
| `tolerance_invalid` | 容差对象非法 |
| `invalid_claim` | 论文声称值不可解析为数值 |
| `invalid_measurement` | 实测指标非数值或非有限 |

## 3. 环境规格比对

- `environment.required`（对象或 `{key, spec, severity, affects, locator}` 列表）对比 `environment.observed`；`observed` 支持点号嵌套查找（如 `packages.numpy`）。
- 规格语法：逗号分隔的多个子句按 AND 组合；操作符 `==`、`!=`、`>=`、`<=`、`>`、`<`、`~=`；`==3.11.*` 为前缀通配。无操作符时按文本/数值版本比较（`3.11` 与 `3.11.0` 视为相等）；完全相等（如种子 `2024`）直接匹配。
- 版本解析：提取字符串中的整数序列；`~=X.Y.Z` 表示 `>=X.Y.Z` 且前缀 `X.Y` 相同；版本段数不同时右侧补零。
- 结果状态：`match`、`mismatch`、`unknown`（observed 缺失或为 null）、`invalid_spec`（规格无法解析）。
- 严重度默认：key 含 `python`、`seed`、`numpy`、`scipy`、`torch`、`float`、`backend`、`device`、`cuda`、`package` 之一为 `high`，其余 `medium`；可显式覆盖。
- `affects` 为空表示影响所有 claim；否则只影响列出的 claim id / 指标名 / 方法 id（或 `*`、`all`）。

## 4. 归因规则

归因只在 `mismatch` 且尚无归因时进行，优先级如下：

| 顺序 | cause | confidence | 触发条件 |
| --- | --- | --- | --- |
| 1 | `parameter_conflict_sensitive` | `confirmed` | 冲突参数用文档化的备选值（含单位换算到代表值单位）做反事实重跑后该 claim 变为 `match` |
| 2 | `environment_mismatch` | `suspected` | 存在适用于该 claim 且状态为 `mismatch`/`unknown`/`invalid_spec` 的环境项 |
| 3 | `implementation_version_diff` | `suspected` | 方法元数据 `pinned_version`/`pinned_commit` 与候选 `version`/`commit` 不一致 |
| 4 | `paper_under_specified` | `suspected` | 方法用到了 `self_assigned` 参数（如随机种子、未报告默认值） |
| 5 | `unexplained` | `open` | 以上都不成立；不得断言论文有误，应升级人工复核 |

非 mismatch 的固定原因：`paper_rounding`（confirmed）、`floating_point_noise`（confirmed）、`non_finite_metric`（confirmed）、`paper_value_not_numeric`（open）、`tolerance_not_preregistered`（open）、`invalid_tolerance`（open）。`missing_measurement` 的原因均为 confirmed：`method_not_found`、`execution_disabled`、`parameter_unresolved`、`missing_required_parameter`、`method_run_failed`、`missing_implementation_output`。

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

`conditions` 会列出 `environment_mismatch:<key>=<status>`、`unresolved_parameters:<names>`、`blocking_materials_missing:<ids>`，以及在 `reproduced` 时的 `resolved_parameter_conflicts:<names>`。

置信度：存在未决或缺失的必需参数 → `low`；否则若弱状态（indeterminate/missing/tolerance 缺失或非法/invalid claim/invalid measurement）超过必需 claim 的一半 → `low`；否则若存在任一弱状态、环境 `unknown`/`invalid_spec` 或 open 归因 → `medium`；否则 `high`。

## 6. 朴素基线（仅用于自测对照）

`baseline` 子命令把实测值与论文值四舍五入（`ROUND_HALF_UP`）到声称值的小数位数后直接判等：相等即 `match`，否则 `mismatch`，无测量即 `missing_measurement`，不给容差、舍入区间、噪声或归因。其结论规则：全 match → `reproduced`；全 missing → `cannot_determine`；其余 → `not_reproduced`。该基线用于演示为何必须预注册容差并区分「论文舍入」与「超差」，不代表官方评分口径。
