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

每个子问题生成主检索式 `(t1 AND t2 ...) AND (syn1 OR syn2)`，同义词来自内置词表（中英对照），未命中词表时只做原词组合。若新检索式的词集合是前序某检索式的子集，则标记 `dedup_of` 并折叠为共享检索，不重复执行。分层（waves）按依赖拓扑排序，同层可并行；每层停止条件默认：纳入证据 ≥2 条独立来源，或筛完该层所有候选段落，或达到 `max_candidates` 预算（默认 120）。

## 3. 来源去重、纳排与工具台账

- **来源去重（在纳排之前）**：按以下任一键相同即判为同一记录的重复副本——DOI（忽略 `https://doi.org/`、`http://dx.doi.org/`、`doi:` 前缀与大小写）、PMID、PMCID、arXiv 编号、规范化「标题+年份」（NFKC、小写、去非字母数字与 CJK、≥12 字符）、归一化全文 SHA-256（NFKC、小写、空白折叠后 ≥120 字符）。首次出现者保留并参与后续流程；后续副本不筛选、不抽证，记入 `evidence_matrix.excluded`（`rule_id: DUP`）、`uncertainty.duplicate_records`、台账 `source.dedup` 与 `limitations: duplicate_records_removed`。重复记录不算独立证据，结论与冲突不得引用。
- 输入可带 `inclusion_criteria`/`exclusion_criteria`（对象列表，支持 `field/op/value` 或纯文本）。对象型规则按来源元数据判定（op：`eq/ne/ge/le/in/contains/year_in_range`），记录命中与排除理由（`rule_id: EXC1/INC1…`）。
- 文本型纳入/排除规则作为检索词来源，不作隐式猜测。
- 默认规则：来源文本非空，且至少一个句子命中该子问题的匹配规则——`scope` 按聚焦词（对象概念与实体词）命中比例 ≥ `config.threshold`（默认 0.5）；`mechanism` 需命中机制词（无机制问法时命中比较词）；`effect` 需命中效果词或定量词且至少命中一个聚焦词；`conflict` 需命中边界词或无差异词；`gap` 需命中空白/局限词。来源标记 `status: error/failed`、空文本、解析失败或 `retrieved: false` 的来源被排除并记为失败来源。
- 每一步工具调用写台账；失败步骤状态 `failed`，附带 `reason` 与 `handling`（排除/降级），不伪造成功结果。

## 4. 证据回链

对每个纳入段落，按句子切分，取匹配词最多的句子作为 `quote`，计算其在段落原文中的精确 `char_start/char_end`。证据字段只从原文抽取：

- `metric`：`ratio`（OR/HR/RR/risk ratio）、`percent`、`mean_diff`、`p_value`、`sample_size`、`qualitative`。
- `value`、`unit`、`ci_low`、`ci_high`、`sample_size`、`p_value`、`population`、`year`、`source_type`：抽不到则为 `null`。
- `metric_family`：先匹配内置家族（`hba1c`、`weight`、`inflammation`、`mortality`、`remission`、`response` 等）；未命中时用**英文通用结果短语**推断中心词——效果/变化动词 + 短语（`improved maize yield` → `yield`）、比较级 + 短语（`lower grain yield` → `yield`、`greater retention` → `retention`）、结果名词 + 介词 + 短语（`no difference in zeta potential` → `potential`）、`no …` 否定 + 名词 + 介词 + 短语、形容词 + 短语、短语 + 系动词 + 形容词（`Yields were similar across treatments` → `yield`）。抽不出中心词时归 `general`。
- `direction` 规则（按顺序）：
  1. 无效应线索（`no significant difference/improvement/change`、`did not …`、`failed to …`、`not improved`、`non-significant`、`unchanged`、`comparable/equivalent`、`无明显差异/无改善/未见改善` 等）→ `contradicts`。
  2. 效果词（`improved/better/superior/effective/benefit/改善/有效` 等）→ `supports`；否则看变化词：内置越优方向（`hba1c/weight/inflammation/mortality` 越低越好，`remission/response` 越高越好）或由研究问题提问极性决定（`improve/increase/enhance/提高` → 越高越好；`reduce/lower/decline/降低/减少` → 越低越好）：升高→支持、降低→相反，二者同时出现→`unknown`；极性无法判定→`unknown`。
  3. 覆盖规则：**95% 置信区间跨过无效值**（均值/差值类含 0，比值类含 1）→ `contradicts`；方向仍为 `unknown` 且为 `mean_diff`/`ratio` 时按点估计符号回退（比值 <1 对「越低越好」为支持，>1 对「越高越好」为支持）；`p_value` 不显著（≥0.05）时把 `supports` 降为 `contradicts`。
  4. 仍无法判定 → `unknown`（不参与冲突，但会被记录）。
- 同一段落命中多个子问题时复用一个 `quote`，但每条证据记录 `sub_question_ids`。

## 5. 冲突处理

按 `metric_family` 分组（同一指标名归一化后比较，通用家族中心词如 `yield`/`capability` 同样成组）。以下判为冲突：

- 定性相反：同组同时存在 `supports` 与 `contradicts`；
- 数值不相容：同组 `ratio` 一高于 1、一低于 1，或两组均值之差超过各自不确定度之和，或 `p_value` 一 <0.05 一 ≥0.05（需不同来源）。

冲突组记录双方证据、差异维度（人群/剂量/年份/方法）与 `handling: both_presented_unresolved`。不得自动择一。

## 6. 结论、空白与不确定性

- 结论按子问题生成：≥2 条同向且无冲突 → `supported`；有冲突 → `conflicting`；仅 1 条 → `single_source`；0 条 → `insufficient_evidence`。强度由来源类型与样本量决定。
- 空白只来自数据：检索缺口（0 纳入）、单来源、无定量证据、时间窗内无来源、来源失败；每条附 `counts`。
- 不确定性列出：无法确定项、偏倚提示（小样本、无置信区间、单一来源、冲突、重复记录已剔除）、失败来源、假设。

## 限制

内置规则面向摘要/段落级语料；全文长文、表格图像、跨语言改写与统计口径换算需由执行 Agent 阅读原文后补充字段并重跑 `verify`。通用 `metric_family` 与方向线索只覆盖英文结果短语：中文未知指标仍归 `general`，方向仅靠中文线索与内置家族/极性判断；冲突与方向启发式基于词表与正则，不等同于统计审评，关键结论应由执行 Agent 复核原文。检索为对既有语料的确定性离线匹配，不联网、不声称覆盖数据库全量。
