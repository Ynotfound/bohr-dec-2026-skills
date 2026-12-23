# 方法与限制（research-novelty）

## 总览

评估流程是确定性的 8 步流水线：规范化 → 来源筛选 → 证据矩阵与引文核对 → 研究问题可检验性拆解 → 创新陈述覆盖判断 → 冲突证据登记 → 可行性前提审计 → 状态与输出契约。所有排序使用 `natural_key` + 原始顺序，重复运行结果字节一致。词面统计只用于提示“给定证据内是否已有对应工作”，不是语义或全球新颖性证明。

## 1. 规范化与诊断

- 接受别名与对象/列表两种写法；对象映射转列表并记 `*_OBJECT_FORMAT`；非列表记 `*_NOT_LIST` 并按空列表处理。
- 缺失 `case_id` → `MISSING_CASE_ID`；无研究设想 → `MISSING_PROPOSAL`；陈述/前提重复 id 自动改名并记 `DUPLICATE_CLAIM_ID` / `DUPLICATE_PREMISE_ID`。
- 顶层记录按 `source`/`source_id` 并入来源 `passages`；找不到来源的引用保留为孤儿记录并记 `UNKNOWN_SOURCE`。
- 若输入声明的输出契约字段无法映射到内置章节，记入 `contract_check.missing` 并使状态为 `partial`。

## 2. 来源筛选

- 显式处置（`included`/`excluded`/`unclear` 字段或 `decision`/`eligibility`/`status` 文本）优先于关键词；显式理由保存到 `reason`。
- 否则：命中排除词 → `excluded`；无纳入词表时 → `included`；命中纳入词 → `included`；有纳入词表但未命中 → `unclear`（若所有来源都未命中纳入词，则改标 `unclassified` 并保留在池中，同时记 `INCLUDE_CRITERIA_UNMATCHED`）。
- 匹配为大小写不敏感的空白归一化子串命中（中文与大写缩写均按字面），返回命中词列表。候选池 = `included` + `unclassified`；`excluded`/`unclear` 保留在矩阵和筛选记录中但不参与覆盖打分。日期范围仅记录展示，不自动按年份剔除（输入若给年份，结果在 `sources` 保留供人工核对）。

## 3. 证据矩阵与引文核对

- 每条来源段落、创新陈述引用、可行性前提引用生成一行，带 `source_id`、`locator`、`quote`、`field`、`polarity`、`linked_to`、`quote_status`、`grounded`。
- 引文匹配 `quote_found`：两侧统一换行/空白（压缩连续空白、去首尾），要求引文作为连续子串出现；空引文不作核对。
- 状态判定：来源不存在 → `unknown_source`；无原文文本 → `no_source_text`；逐字命中 → `verified`；未命中 → `mismatch`（并记 `QUOTE_NOT_FOUND`）；`verbatim=false` 且有引文 → `not_verbatim`；仅有 locator → `locator_only`；都没有 → `no_quote`。缺 locator 且非逐字命中 → `MISSING_LOCATOR`。
- `grounded` 仅当 `verified`、`locator_only`，或 `not_verbatim` 且带 locator 时为真；`mismatch` / 未知来源 / 无原文均不支撑前提。极性由引文与备注中的正向/负向线索词判定（supports/opposes/neutral），可由输入 `polarity` 显式覆盖。

## 4. 研究问题可检验性

- 五要素：对象 `object`、变量/指标 `variables`、比较基线 `baseline`、预期结论 `expected`、可证伪条件 `falsification`。
- 每项状态：`explicit`（显式字段非空）、`cue`（问题/设想文本命中该项线索词，如“基线/对照/相比”、“若…则不成立/证伪”等，属弱证据）、`missing`。
- `testable=true` 当且仅当五项均非 `missing`（`explicit` 或线索 `cue` 均可）且存在研究设想/要素文本；任一 `missing` 即 `false`。`score = (5 - |missing|) / 5`。线索项列入 `weak` 并提示人工确认。
- 改写模板逐项填入已有文本，缺失项写 `【待补充：标签】`，不编造研究设计。

## 5. 创新陈述类型与覆盖判断

- 类型归为 `method` / `data` / `scenario_transfer` / `conclusion_revision` / `unspecified`；输入显式 `type` 优先并在 `type_basis` 说明是显式还是线索推断。`unspecified` 且文本非空记 `UNCLASSIFIED_CLAIM_TYPE`。
- 分词：拉丁词按字母数字串长度 ≥2；CJK 连续段取字符二元组（单字成段时保留单字）。IDF 基于全部来源全文（标题+正文+字段+引文）。
- 相似度 = `0.5 * cosine(claim, 来源标题+正文+字段)` + `0.5 * max_chunk cosine(claim, 标题或句子)`，采用 TF-IDF 向量余弦；空向量为 0。
- 每个陈述只与候选池来源比较；取正分前 3 作为 `nearest_sources`，附定位与匹配片段（优先用陈述自身引用，其次来源段落，再退回句子/标题）。
- 覆盖阈值与规则：
  - `best_score >= 0.55` → `covered`；
  - `0.32 <= best_score < 0.55`：若陈述带 `quote_status=verified` 且 `source_id` 属于近似来源（`score >= 0.32`）的引用 → 升为 `covered`（`caveat`/`boundary_note` 注明“词面部分重合 + 已核实引文回链”）；否则 `partially_covered`；
  - `best_score < 0.32` → `not_found_in_scope`，强制附带范围限定 `SCOPE_CAVEAT`（“仅在给定证据范围内未见覆盖，不能推断全球首创”）并登录到 `uncertainties` 与 `research_gaps`；
  - 空文本或无候选来源 → `cannot_determine`（记 `MISSING_CLAIM_TEXT` / `NO_SOURCES_IN_SCOPE`）。
- 输出重合维度、差异维度、未知维度（任务/方法/数据/评价/结论五维的词面命中情况），以及类型化边界建议（场景迁移不能说成原理创新；数据类需核对分辨率/范围/许可/时间窗）。

## 6. 冲突证据登记

- 同一 `field` 下存在 `supports` 与 `opposes` 两种极性的记录 → 登记一组冲突；显式 `contradicts` 按证据 id 或来源 id 匹配既有记录时登记显式矛盾，匹配不到记 `DANGLING_CONTRADICTS`。
- 冲突 `positions` 保留该字段下所有带极性的记录（含相反双方）的原文、定位、极性与核实状态；`resolution=retained_both_no_average`。不做多数表决、不平均、不擅自判定谁正确；摘要与不确定性提示需按材料质量与实验条件判断。
- 陈述的引用命中冲突证据/冲突来源/冲突字段，或最近来源（仅第 1 位）属于冲突来源，且结论为 `covered`/`partially_covered` 时标记 `contested=true` 并追加边界说明；未覆盖/无法确定的陈述不标记。

## 7. 可行性前提审计

- 前提类别由显式 `category` 别名（`data` / `compute` / `experimental` / `time` / `personnel` 等）给出，否则按文本线索推断，再否则归 `other`；`category_basis` 记录来源。
- 显式 `status` 先规范化为 supported / assumption / unsupported，并按下述规则审计最终状态：
  - 显式 `assumption` → `assumption`（若另有可核实证据，在 `basis` 中注明）；
  - 显式 `supported`：有可核实证据 → `supported_by_material`；有引用但均未通过核实 → 降级 `unverified`（`PREMISE_EVIDENCE_UNVERIFIED`）；没有任何引用 → 降级 `unsupported`（`PREMISE_SUPPORT_UNGROUNDED`）；
  - 显式 `unsupported` → `unsupported`；
  - 未给出或无法识别的显式状态（未知值记 `UNKNOWN_PREMISE_STATUS`）：有可核实证据 → `supported_by_material`；有引用但均未通过核实 → `unverified`；无引用时若命中假设线索词（“假设/假定/预计/估计/assume/estimate”等）→ `assumption`，否则 → `unsupported`。
- 每条前提输出 `status`、`basis`（判定依据）、`verified_evidence`、`rejected_evidence`（含未采用原因）、`contested` 与问题列表；`supported_by_material` 仅表示给定材料中存在可核实来源。
- 可行性结论：无前提 → `cannot_determine`；存在 `unsupported`/`unverified` → `blocked_on_unverified_or_unsupported_premises`；仅存在 `assumption` → `feasible_conditional`（假设写入 `conditions`）；全部有据 → `feasible_evidence_backed`。`supported_by_material` 只表示给定材料中有可核实来源，不代表现实条件已独立证实。

## 8. 总体状态

- `insufficient_evidence`：无来源或候选池为空。
- `partial`：存在任一情况——研究问题缺失要素、无研究设想文本、有 `cannot_determine` 陈述、有未支持/未核实前提、有需要上报的引文问题（mismatch/unknown_source/no_source_text）、有 `unclear` 或 `unclassified` 来源、缺失 `case_id`。
- `complete`：以上均无。注意冲突证据本身不强制降级，但会进入 `uncertainties` 与摘要；状态为 `partial` 时 `status_flags` 列出具体原因。

## 9. 自查（verify）与朴素基线

- `verify_result` 独立从输入重算，核对 17 项：`case_id` 与输入一致、筛选计数守恒、覆盖结论划分计数一致、覆盖结论有据且有界、`not_found_in_scope` 均有不确定性登记、冲突保留双向、前提状态有引文依据、引文状态重算一致、契约字段齐全、主要章节类型正确、状态/冲突/覆盖/可行性/问题拆解/证据/摘要与重算一致。任一失败退出码 3。
- 朴素基线（仅用于对照）：覆盖 = 陈述文本是否为任一来源全文的子串（非空即 `not_found_in_scope` 并宣称 `declared_unique_without_boundary`）；可检验性 = 问题文本非空即视为可检验；前提状态直接信任输入 `status`；不核对引文、不登记冲突、不筛除来源。

## 10. 已知限制

- 词面相似度对同义改写、缩写变体、跨语言材料与极短文本敏感；阈值 0.55/0.32 为合成样例校准的默认值，迁移到其他领域需人工抽检并可通过改动常量后重跑 `verify` 验证一致性。
- “部分 + 已核实引文”升级规则依赖输入引用确实指向近似来源；若引文核实但语义不相关，仍可能高估覆盖，需人工确认引文是否支持陈述的增量部分。
- 引文核对不做模糊匹配：转述、翻译、省略号、OCR 差异需标 `verbatim: false` 或修正引文；`mismatch` 会触发 `partial` 状态。
- 日期范围不参与自动排除；前提类别未识别时归 `other`；`contradicts` 仅按证据/来源 id 匹配，不做跨语言语义矛盾检测。
- 全部结论受输入证据范围约束：`not_found_in_scope` 不是全球首创证明，`supported_by_material` 不是现实可行性证明。
