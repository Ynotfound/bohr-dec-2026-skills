# 方法与规则

## 1. 问题拆解

从问题抽取槽位：`object`/`population`（对象、人群、材料）、`mechanism_or_method`、`time_range`（年份、`since YYYY`、`近N年`）、`comparison`（`vs/versus/compared with/相比/比较`）、`evidence_requirement`（RCT、meta-analysis、cohort、systematic review、定量、机制等）与交付物（筛选协议、趋势、候选方案、约束）。确定性生成 5 个子问题（SQ1–SQ5）：

| ID | 维度 | 依赖 | 默认检索意图 |
| --- | --- | --- | --- |
| SQ1 | scope | 无 | 对象 + 时间范围的总体范围与定义 |
| SQ2 | mechanism | SQ1 | 机制、方法或比较关系的证据 |
| SQ3 | effect | SQ1 | 定量效果、证据强度与适用条件 |
| SQ4 | conflict | SQ2,SQ3 | 相反结果、边界条件与安全/适用边界 |
| SQ5 | gap | SQ2,SQ3,SQ4 | 局限、空白与未来工作 |

问题含明确比较词时 SQ2 使用比较槽位；否则使用机制/方法词。无时间范围不设限制并在 `assumptions` 注明；不把领域标签当作已验证事实。问题中的干预/对照/结局/人群短语被抽取为 `entities`（中英文规则，保留原大小写），用于聚焦排序（先结局族与实体概念，再语言概念词）、子问题文本与检索词；未命中领域词表时以结局短语生成通用 `metric_family` 并在抽取时统一提示。

## 2. 检索规划与去重

每个子问题生成主检索式，由概念词与同义词（中英对照词表）布尔组合；未命中词表时用原词组合。若新检索式的词集合是前序某检索式的子集，则标记 `dedup_of` 并折叠为共享检索，不重复执行。`waves` 按依赖拓扑排序，同层可并行；每层停止条件默认：纳入证据 ≥2 条独立来源，或筛完该层所有候选段落，或达到 `max_candidates` 预算。检索为离线确定性匹配，不联网，不声称数据库全量覆盖。检索式在概念词之外并入问题实体短语（干预/对照/结局，保留原大小写）。

## 3. 输入归一化、去重与纳排

- 适配 `sources/records/documents/papers` 等布局及 `doc_id/abstract/pub_year` 等别名；保留 `orig_id` 与定位字段。`ingest` 读取目录或单文件，合并 JSON/JSONL/TXT/MD，PDF 记录为解析不可用，不抽取伪造文本。来源仅提供相对文件引用（`file`/`path`/`filename`/`source_file`/`local_path`/`file_path`/`text_file`）时，按案例目录读取 `.txt/.md/.markdown/.csv/.tsv/.htm/.html/.json/.jsonl`（不超过 4MB；HTML 去 `script/style` 与标签；JSONL 逐行分段）；PDF 记 `pdf_text_not_extracted`，缺失记 `referenced_file_not_found`，绝对路径或 `..` 越界记 `unsupported_file_reference`，无案例目录的 API 调用记 `referenced_file_unresolved`，空文件记 `empty_referenced_file`，不支持扩展名记 `unsupported_file_extension`；成功时仅将 basename 写入 `locator.file` 与元数据，结果不含完整路径。
- 重复记录按 `id:`、`doi:`、`title_year:`、`text:sha256` 键合并，保留首次出现记录并记录重复来源计数。
- 纳排规则来自 `inclusion_criteria`/`exclusion_criteria`（对象或文本），对象规则支持 `field/op/value`，`op` 为 `eq/ne/ge/le/gt/lt/in/contains/year_in_range`；规则命中记录 `rule_ids` 与理由。排除来源不得进入证据矩阵。
- 默认规则：来源文本非空，且至少一个句子命中该子问题匹配规则——`scope` 按聚焦词命中比例 ≥ `config.threshold`（默认 0.5）；`mechanism` 需命中机制词；`effect` 需效果词或定量词并命中聚焦词；`conflict` 需边界词或差异词；`gap` 需空白/局限词。来源状态 `error/failed`、空文本、解析失败或 `retrieved:false` 记为失败来源（`failed_sources`），不编造内容。
- 记录级会计恒等式：`total_records == included + excluded_by_criteria + failed_sources + duplicates_removed`；PRISMA 计数需平衡（识别总数 = 纳入 + 排除 + 不可用 + 去重）。
- 每一步工具调用写台账：`step/tool/status/summary/counts/handling`；失败步骤状态 `failed` 并附原因与处置，输入自带 `tool_log` 规范化到 `ingested_log`。不伪造成功结果。

## 4. 证据回链与抽取

对每个纳入段落按句子切分，选择命中匹配词且含实质陈述的句子作为 `quote`，计算其在来源原文中的精确 `char_start/char_end`。证据字段只从原文抽取：

- `direction`：`supports`（改善/增加/有效/显著正相关等）/`contradicts`（无效/无差异/降低/不显著/负向等）。
- `metric`：`mean_diff`、`ratio`、`percent`、`event_rate`、`p_value`、`qualitative` 等；归一化 `metric_family` 与结局族。
- `value`、`unit`、`ci_low`、`ci_high`、`sample_size`、`study_count`、`p_value`、`population`、`study_design`、`year`、`source_type`：抽不到则为 `null`，不补 0、不猜单位。
- 同一段落命中多个子问题时记录多个 `sub_question_ids`，但引文与跨度保持一致；不相关句子不生成证据行。

## 5. 冲突处理

按 `metric_family` 分组。同时存在支持侧与矛盾侧且至少来自两个不同来源时判为冲突：

- 定性相反：同组同时存在 `supports` 与 `contradicts`，`kind` 含 `direction`；
- 区间不相容：同指标可比较的 95% CI 不相交，`kind` 追加 `+ci_non_overlap`，且 `quantitative_comparison.any_ci_disjoint=true`（所有配对均相交才是 `false`）；
- 效应量不同：同组存在多个效应指标时追加 `+different_effect_measures`。

冲突组列出双方证据 ID、来源、并列文本、范围因素（人群、研究设计、时长、年份、效应量）与定量 CI 配对，`handling` 固定为 `both_presented_unresolved`。不得按多数、年份、样本量或平均值自动择一；冲突证据必须全部保留在证据矩阵中。

## 6. 结论、强度与结构化综述

- 结论按子问题生成：存在相关冲突 → `conflicting`；有证据且无冲突 → `supported`；0 条证据 → `insufficient_evidence`。
- 每条结论包含 `statement`、`status`、`claim_type`（无证据 `insufficient`；冲突或多来源推断 `inference`；单来源事实 `material_fact`）、`evidence_ids`、`citations`（含引文与跨度）、`counts`、`scope`、`strength_grade`、`strength_basis`、`consistency`、`conflict_ids`、`gap_ids`。
- 强度分级：冲突固定 `low`；仅定性证据 `low`；无证据 `none`；合并 meta 分析且 ≥3 独立来源、合并研究数 ≥10 为 `high`；有 meta 分析且 ≥2 来源或 ≥5 合并研究为 `moderate`；≥2 个实验/对照来源且最大样本量 ≥100 为 `moderate`，否则 `low`；多来源方向一致但无合并/充分把握证据为 `low`；单来源为 `low`。
- 冲突类结论按维度（scope/mechanism/effect/conflict）生成不同的 `statement`，从冲突组 `supporting_evidence_ids`/`contradicting_evidence_ids` 取代表证据（`EV`、来源、年份与数值/CI）列出双方；无冲突时机制/空白/效应分别表述。`synthesis.direct_answer` 汇总 `short_answer`（证据基础、关键分歧双方数值、机制线索、空白、趋势与有界情景）、`key_findings[]`、`conflict_summary[]`、`gap_summary[]` 与 `recommended_id`，`review.executive_summary` 等同 `short_answer`，`review.narrative`/`abstract` 以其开头；`direct_answer` 字段在预算压缩时只缩短不删除。
- `review.themes` 与各子问题结论的 `status`、`strength_grade`、`evidence_ids`、`conflict_ids` 及摘要保持一致；另含 `outcome_themes`、`method_comparison`（逐来源方法/设计/样本/定量行/强度）、`consensus_and_disagreement`（共识与分歧并列）、`research_agenda`、`sections`、`narrative`、`abstract`、`boundary_notes`、`citation_policy`。

## 7. 空白与不确定性

空白只来自数据，每条附 `basis`、`counts` 与 `inference_label=data_derived_from_counts`：

- `retrieval_gap`：某子问题 0 条纳入证据；
- `no_quantitative_gap`：有证据但无定量估计（计数该子问题证据行与定量行）；
- `source_unavailable_gap`：存在失败/不可用来源（关联失败来源 ID）；
- `candidate_data_gap`：候选缺少约束所需字段（计数未知检查数）；
- `temporal_coverage_gap`：请求的时间窗内存在无来源年份（计数缺失年份）。

不确定性列出：无法确定项、偏倚提示（小样本、无区间、单一来源、冲突、缺字段）、假设、失败来源、外部工具失败、重复记录、`missing_contract_fields`、离线声明与冲突计数。

## 8. 趋势分析

`trend` 按时间窗逐列年份，汇总纳入来源数、证据行、支持/矛盾行与定量结果；`observed_years_with_sources` 与 `missing_years` 明确列出，不插值、不补造。比较早期与晚期年份的支持占比给出 `trend_direction`（如 `decreasing_support_over_time`）与 `trend_basis`（早晚期行数与占比），样本不足时为 `insufficient_evidence`。问题未要求趋势时仍如实计算 `requested=false`。

## 9. 有约束的候选方案

- 只评估输入提供的约束与候选，不发明候选、预算或安全结论。约束支持对象、字符串与简写形式，`op` 归一化为 `le/ge/lt/gt/eq/ne`，并映射规范字段（如 `budget_usd`、`duration_months`、`safety`）；无法解析/评估的约束标记 `evaluable=false`。
- 每个候选逐项检查并给出 `pass/fail/unknown` 与理由；判定：全部 `pass` → `within_constraints`；任一 `fail` → `violates_constraints`；无 `fail` 但存在 `unknown` → `needs_verification`；无任何约束时 → `unverified_no_constraints`。
- `recommended_id` 只能指向 `within_constraints` 候选；否则为 `null` 并在 `bounded_statement` 说明原因。`derived_implications` 与 `recommendation_basis` 仅基于给定约束与关联证据，关联到证据行并注明其中矛盾/支持行数；不声称已做实验或达到全局最优。

## 10. verify 与限制

`verify` 独立重算检查：`case_id` 与契约保留、引文区间逐字一致、回链与 `citations`、结论状态/强度/类型、冲突组与 `any_ci_disjoint` 一致性、会计/PRISMA、协议与 8 个必需章节、空白计数、主题对齐、趋势年度行、方案逐项检查与推荐、`status` 与 `verification.ok`。任一篡改报错并退出 1；`--allow-empty-question` 可放宽缺问题检查。运行环境 Python 3.8+、仅标准库。限制：内置规则面向摘要/段落级语料；全文长文、表格图像、跨语言改写与统计口径换算需由执行 Agent 阅读原文后补充字段并重跑 `verify`。

## 11. 输出预算、兜底与复核

- 默认 `output_budget` 上限 700000 字节（缩进 JSON 计），可在输入 `config.output_budget` 覆盖；正常案例不触发裁剪，超限时按 `contract.md` 所列顺序压缩可选细节并记录 `steps`，不改变任何计数、回链或会计恒等式。证据行与 `citations` 的逐字 `quote` 与 `char_start/char_end` 永不截断、永不省略，`verify` 始终按原文逐字校验。
- `output_budget` 附带 `final_bytes` 与 `limit_met`（压到最简可校验形态仍超限时如实标 `false` 并保留最简形态）。`run` 成功后 stdout 为单行摘要；stderr 错误文本过长时截断至 600 字符。
- 意外异常（非 `SynthError`）时 `run` 写出 `status=insufficient`、`verification.ok=false`、带 `error` 字段的诚实兜底 `result.json` 并返回 1；错误文本中的本机路径替换为 `<path>`。
- 运行环境为 Python 3.8+ 仅标准库（两脚本均可按 3.8 语法解析）；来源文件引用缺失或越界时不读取案例目录外文件，仅记为失败来源；stdout 摘要末尾附 `brief=`（`short_answer` 前 400 字符）。
