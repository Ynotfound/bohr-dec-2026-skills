# 方法与规则

## 1. 拆解规则

从问题抽取槽位：`object`（研究对象/人群/材料）、`mechanism_or_method`、`time_range`（年份、`since YYYY`、`近N年`）、`comparison`（`vs/versus/compared with/相比/比较`）、`evidence_requirement`（RCT、meta-analysis、cohort、systematic review、定量、机制等）。确定性生成 5 个子问题（SQ1–SQ5）：

| ID | 维度 | 依赖 | 默认检索意图 |
| --- | --- | --- | --- |
| SQ1 | scope | 无 | 对象 + 时间范围的总体证据 |
| SQ2 | mechanism/method | SQ1 | 机制、方法或比较关系的证据 |
| SQ3 | effect/evidence | SQ1 | 定量效果、证据强度与适用条件 |
| SQ4 | conflict/boundary | SQ2,SQ3 | 相反结果、边界条件 |
| SQ5 | gap | SQ2,SQ3,SQ4 | 局限、空白与未来工作 |

问题含明确比较词时 SQ2 使用比较槽位；否则使用机制/方法词。无时间范围不设限制并在 `assumptions` 注明。

## 2. 检索规划与去重

每个子问题生成主检索式 `(t1 AND t2 ...) AND (syn1 OR syn2)`，同义词来自内置词表（中英对照），未命中词表时只做原词组合。若新检索式的词集合是前序某检索式的子集，则标记 `dedup_of` 并折叠为共享检索，不重复执行。分层（waves）按依赖拓扑排序，同层可并行；每层停止条件默认：纳入证据 ≥2 条独立来源，或筛完该层所有候选段落，或达到 `max_candidates` 预算。

## 3. 纳排与工具台账

- 输入可带 `inclusion_criteria`/`exclusion_criteria`（对象列表，支持 `field/op/value` 或纯文本）。对象型规则按来源元数据判定（op：`eq/ne/ge/le/in/contains/year_in_range`），记录命中与排除理由。
- 文本型纳入/排除规则作为检索词来源，不作隐式猜测。
- 默认规则：来源文本非空，且至少一个句子命中该子问题的匹配规则——`scope` 按聚焦词（对象概念与实体词）命中比例 ≥ `config.threshold`（默认 0.5）；`mechanism` 需命中机制词（无机制问法时命中比较词）；`effect` 需命中效果词或定量词且至少命中一个聚焦词；`conflict` 需命中边界词或无差异词；`gap` 需命中空白/局限词。来源标记 `status: error/failed`、空文本、解析失败或 `retrieved: false` 的来源被排除并记为失败来源。
- 每一步工具调用写台账；失败步骤状态 `failed`，附带 `reason` 与 `handling`（排除/降级），不伪造成功结果。

## 4. 证据回链

对每个纳入段落，按句子切分，取匹配词最多的句子作为 `quote`，计算其在段落原文中的精确 `char_start/char_end`。证据字段只从原文抽取：

- `direction`：`supports`（改善/增加/有效/显著正相关等）/`contradicts`（无效/无差异/降低/不显著等）/`neutral`/`unknown`。
- `metric`：`ratio`（OR/HR/RR）、`percent`、`mean_diff`、`p_value`、`sample_size`、`qualitative`。
- `value`、`unit`、`sample_size`、`population`、`year`、`source_type`：抽不到则为 `null`。
- 同一段落命中多个子问题时复用一个 `quote`，但每条证据记录 `sub_question_ids`。

## 5. 冲突处理

按 `metric_family`（同一指标名归一化：`response_rate`、`mortality`、`risk`、`effect` 等）分组。以下判为冲突：

- 定性相反：同组同时存在 `supports` 与 `contradicts`；
- 数值不相容：同组 `ratio` 一高于 1、一低于 1，或两组均值之差超过各自不确定度之和，或 `p_value` 一 <0.05 一 ≥0.05（需不同来源）。

冲突组记录双方证据、差异维度（人群/剂量/年份/方法）与 `handling: both_presented_unresolved`。不得自动择一。

## 6. 结论、空白与不确定性

- 结论按子问题生成：≥2 条同向且无冲突 → `supported`；有冲突 → `conflicting`；仅 1 条 → `single_source`；0 条 → `insufficient_evidence`。强度由来源类型与样本量决定。
- 空白只来自数据：检索缺口（0 纳入）、单来源、无定量证据、时间窗内无来源、来源失败；每条附 `counts`。
- 不确定性列出：无法确定项、偏倚提示（小样本、无置信区间、单一来源、冲突）、失败来源、假设。

## 限制

内置规则面向摘要/段落级语料；全文长文、表格图像、跨语言改写与统计口径换算需由执行 Agent 阅读原文后补充字段并重跑 `verify`。检索为对既有语料的确定性离线匹配，不联网、不声称覆盖数据库全量。
