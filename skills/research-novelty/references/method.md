# 方法与限制（research-novelty 1.1）

## 总览

评估流程是确定性的 9 步流水线：规范化与字段映射 → IDF 构建与来源筛选 → 证据矩阵与引文逐字核对 → 研究问题五要素可检验性与边界声明 → 创新陈述类型/覆盖/新颖性类别/置信度/补检方向 → 冲突证据登记 → 可行性前提审计与资源/后续动作规划 → 检索覆盖/输出契约/立项决策 → 状态/不确定性/四交付六内容自检（`verify` 21 项）。所有排序使用 `natural_key` + 原始顺序，重复运行结果字节一致。词面统计只用于提示“给定证据内是否已有对应工作”，不是语义或全球新颖性证明；所有筛选、类别、置信度、覆盖、决策均由输入文献与选题经确定性规则计算，换输入即变化。

## 1. 规范化与诊断

- 接受别名与对象/列表两种写法；对象映射转列表并记 `*_OBJECT_FORMAT`；非列表记 `*_NOT_LIST` 并按空列表处理。
- 缺失 `case_id` → `MISSING_CASE_ID`；无研究设想 → `MISSING_PROPOSAL`；陈述/前提重复 id 自动改名并记 `DUPLICATE_CLAIM_ID` / `DUPLICATE_PREMISE_ID`。
- 顶层记录按 `source` / `source_id` / `doc_id` / `paper_id` 并入来源 `passages`；找不到来源的引用保留为孤儿记录并记 `UNKNOWN_SOURCE`。顶层 `records` 可为列表或对象映射，对象键作为记录 id；显式 `verbatim: false` 会保留，用于把转述引文标为 `not_verbatim` 而非逐字核对。
- 来源正文兼容 `body` / `fulltext` / `fullText` / `body_text` / `bodyText` / `paper_text` / `extractedText` / `abstract_text` / `abstractText` / `full_content` / `raw_text` / `全文`；额外接受 `claim_text` / `innovation` / `contribution` 作为陈述文本，`premise_text` / `requirement` / `assumption` 作为前提文本，`evidence_ids` / `records` / `citations_list` 作为引用别名。`fields` 可为对象或 `[{field/name/dimension/aspect/key, value/text/content/description}]` 列表；内嵌段落兼容 `passages` / `evidence` / `findings` / `evidence_quotes` / `supporting_quotes` / `evidence_records`；显式 `excluded: true` 或 `disposition_decision` 等别名直接给出处置。
- `proposal` 的边界声明（`boundaries` / `boundary` / `scope_boundary` / `boundary_statements` / `claim_boundary` / `bounded_scope` / `scope_limits` / `not_claiming` / `non_claims` / `caveats` / `boundary_conditions` / `边界` / `边界声明` / `不声称`）转成列表存入 `proposal.boundaries` 与 `mapping.proposal_boundaries`。
- `scope` 支持顶层 `scope` / `retrieval` / `search_scope` / `protocol` / `review_scope` / `search_protocol` / `screening_protocol` / `retrieval_protocol` / `search_strategy` / `search` / `检索范围` / `检索协议` / `筛选方案`，可为字符串、列表或对象；递归读取嵌套 `screening` / `criteria` / `eligibility` / `rules` / `protocol_detail`（对象层或条目列表）。列表/协议字符串条目若以“纳入：/排除：/include:/exclude:”等开头会剥离前缀并分别并入纳入/排除条件；带分号/换行/顿号/竖线的关键词串会拆分，但检索式保持整条不拆。提取 `include_keywords`、`exclude_keywords`、`date_range`、`queries`、`databases`、`language`、`protocol_status`、原始纳排文本与 `protocol_note`。
- `premises` 支持类别键对象：字符串项生成 `id=P_<key>` 并带 `category_explicit=<key>`，对象项补该类别；证据引用只从列表/对象或形如 `[A-Za-z0-9_.:-]{1,32}` 的短 id 的 `basis` / `grounds` / `justification` 读取，避免把描述文本误报为 `UNKNOWN_SOURCE`。
- 输出契约提取（`nv_model.extract_required_fields`）：兼容 `required_fields` / `required_sections` / `result_fields` / `contract_fields` / `properties` / `required` / `deliverables` 等包装键与 json-schema 风格嵌套（`properties` 下列出的字段名进入必填列表，但纯 schema 的嵌套子属性不会被误当顶层字段）；字段条目含 `name` / `field` / `key` / `id` / `section` 取其值，否则取键名；字段名到说明的映射字典取键名（中文仅保留可映射到章节的短名）；自由文本取反引号内标识符或可别名中文短名，无字段名时兜底 snake_case；题面围栏 JSON 支持嵌套与 CRLF，散文仅在契约标记附近保留 schema 已知字段名（含中文别名），未知词不添加。`inclusion_criteria` 等字段可为 `{"include": [...], "exclude": [...]}` 字典，分别归入纳入/排除词。
- 若输入声明的输出契约字段无法映射到内置章节，记入 `contract_check.missing` 并记 `CONTRACT_FIELD_UNMAPPED`，使状态为 `partial` 且 `status_flags.contract_missing=true`。

## 2. IDF 构建与来源筛选

- 在筛选前基于全部来源全文（标题+正文+字段+段落）构建 IDF，后续 `match_terms`、`top_terms`、相似度与 `followup_search` 共用同一词典。
- 显式处置（`included` / `excluded` / `unclear`、`excluded: true` 或 `decision` / `eligibility` / `status` / `disposition_decision` 文本）优先于关键词；显式理由保存到 `reason`。
- 否则：命中排除词 → `excluded`；无纳入词表时 → `included`；命中纳入词 → `included`；有纳入词表但未命中 → `unclear`（若所有来源都未命中纳入词，则改标 `unclassified` 并保留在池中，同时记 `INCLUDE_CRITERIA_UNMATCHED`）。
- 匹配 `match_terms`：先做大小写不敏感、空白归一化后的子串命中（中文与大写缩写按字面）；对长度 ≥12 的长筛选标准句（如整句纳入标准），若字面无命中则按词元覆盖率兜底（陈述/来源 token 被标准句 token 覆盖比例 ≥ 0.6，停用词不计）；英文长句另按显著词元覆盖兜底：标准句去停用词后显著 token 数 ≥3 时，文本共享 token 数达到 `max(2, ceil(0.6*|sig|))`（`|sig|≥4` 时上限为 `max(3, ceil(0.5*|sig|))`）即命中；命中结果 `matched_terms` 始终记录原标准词；短词只做子串匹配，不放宽。
- 每条筛选记录输出 `source_id`、`title`、`disposition`、`reason`、`matched_terms`、`year` 与 `date_in_range`（无日期范围或无年份时为 `null`）。候选池 = `included` + `unclassified`；`excluded` / `unclear` 保留在矩阵和筛选记录中但不参与覆盖打分。日期范围仅记录展示与核对，不自动按年份剔除来源。

## 3. 证据矩阵与引文核对

- 每条来源段落、创新陈述引用、可行性前提引用生成一行，带 `source_id`、`locator`、`quote`、`field`、`polarity`、`linked_to`、`quote_status`、`quote_match`、`grounded`、`matched_field`。
- 引文匹配 `quote_found` / `quote_match`：两侧做 NFKC 归一化、大小写折叠、连字符断行合并（仅字母连字符跨行，如 `esti-` + 换行 + `mation` 合并为 `estimation`）、破折号/弯引号/软连字符与零宽字符归一、压缩连续空白并去掉首尾引号后比对；普通引文要求连续子串（`quote_match=exact`）；含省略号（`...` / `…` / `⋯`）的引文拆分为分片，至少一个强分片（长度 ≥3 或 ≥2 词元）且所有保留分片按原顺序在原文出现才记为 `ellipsis_fragments` 并视为逐字核实；空引文为 `empty`，其余未命中为 `none`。每条证据行记录 `quote_match` 便于抽查。
- 状态判定：来源不存在 → `unknown_source`；无原文文本 → `no_source_text`；逐字命中 → `verified`；未命中 → `mismatch`（并记 `QUOTE_NOT_FOUND`）；`verbatim=false` 且有引文 → `not_verbatim`；仅有 locator → `locator_only`；都没有 → `no_quote`。缺 locator 且非逐字命中 → `MISSING_LOCATOR`。
- `grounded` 仅当 `verified`、`locator_only`，或 `not_verbatim` 且带 locator 时为真；`mismatch` / 未知来源 / 无原文均不支撑前提。极性由引文与备注中的正向/负向线索词判定（supports/opposes/neutral），可由输入 `polarity` 显式覆盖。
- 定位证据片段 `_locate_evidence` 优先使用该陈述自身已核实的 grounded 引用（`verified` 优先于 `locator_only` / `not_verbatim`），没有时依次回退到该近似来源的段落、句子、标题，并在返回中记录 `matched_field` 与 `evidence_id`；这样 `nearest_sources[].evidence_id` 只在确有可回链证据时出现。

## 4. 研究问题可检验性与边界声明

- 五要素：对象 `object`、变量/指标 `variables`、比较基线 `baseline`、预期结论 `expected`、可证伪条件 `falsification`（每项支持多组中英文别名与 `proposal.components` 容器；如 `object_of_study`、`outcome_variables` / `primary_outcome` / `endpoints`、`control_group` / `baseline_method`、`research_hypothesis` / `expected_effect`、`falsification_criterion` / `refutation_criteria`，问题文本线索覆盖 `we test whether`、`是否/能否`、`若未提升/若低于/未下降`、`disprove/refute` 等）。
- 每项状态：`explicit`（显式字段非空）、`cue`（问题/设想文本命中该项线索词，如“基线/对照/相比”、“若…则不成立/证伪”等，属弱证据）、`missing`。
- `testable=true` 当且仅当五项均非 `missing`（`explicit` 或线索 `cue` 均可）且存在研究设想/要素文本；任一 `missing` 即 `false`。`score = (5 - |missing|) / 5`。线索项列入 `weak` 并提示人工确认。
- 输入自带的边界声明存入 `research_question.boundaries`；有边界时 `boundary_note` 为“设想自带边界声明：…”，无边界时为默认范围限定说明。边界声明同时进入 `decision.conditions`。
- 改写模板逐项填入已有文本，缺失项写 `【待补充：标签】`，不编造研究设计。

## 5. 创新陈述类型、覆盖判断、新颖性类别、置信度与补检方向

- 类型归为 `method` / `data` / `scenario_transfer` / `conclusion_revision` / `unspecified`；输入显式 `type` 优先并在 `type_basis` 说明是显式还是线索推断。线索规则中 `构建/搭建/开发/机制/策略/we develop/we present` 归 `method`，`data` 仅匹配明确的数据集/基准/语料/数据资源短语（`构建…模块` 不再误判为数据类）；`unspecified` 且文本非空记 `UNCLASSIFIED_CLAIM_TYPE`。
- 分词：拉丁词按字母数字串长度 ≥2；CJK 连续段取字符二元组（单字成段时保留单字）。IDF 基于全部来源全文（标题+正文+字段+引文），在筛选前构建。
- 相似度 = `0.5 * cosine(claim, 来源标题+正文+字段)` + `0.5 * max_chunk cosine(claim, 标题或最相近句子)`，采用 TF-IDF 向量余弦；空向量为 0。
- 每个陈述只与候选池来源比较；取正分前 3 作为 `nearest_sources`，每项含 `source_id`、`source_title`、`score`、`matched_field` 与可回链时的 `evidence_id`（定位优先见第 3 节）。
- 覆盖阈值与规则：
  - `best_score >= 0.55`（`HIGH_SIM`）→ `covered`；
  - `0.32 <= best_score < 0.55`（`PARTIAL_SIM`）：若陈述带 `quote_status=verified` 且 `source_id` 属于近似来源（`score >= 0.32`）的引用 → 升为 `covered`（`caveat` / `boundary_note` 注明“词面部分重合 + 已核实引文回链”）；否则 `partially_covered`；
  - `best_score < 0.32` 但陈述自身引用中存在 `quote_status=verified` 且来源属于候选池的引用 → `partially_covered`（`best_score` 保留实际低分；`nearest_sources` 追加对应来源并标 `evidence_basis=claim_ref`；`boundary_note` 注明“已逐字核实的来源引文：不按范围内未覆盖处理，也不能当作独立创新点”）；
  - 其余 `best_score < 0.32` → `not_found_in_scope`，强制附带范围限定 `SCOPE_CAVEAT`（“仅在给定证据范围内未见覆盖，不能推断全球首创”）并登录到 `uncertainties` 与 `research_gaps`；
  - 空文本或无候选来源 → `cannot_determine`（记 `MISSING_CLAIM_TEXT` / `NO_SOURCES_IN_SCOPE`）。
- 新颖性类别映射（`nv_policy.novelty_class(type, verdict)`）：
  - `cannot_determine` → `undetermined`（无法确定）；
  - `scenario_transfer` 且 `covered` / `partially_covered` → `cross_domain_transfer`（跨领域迁移）；
  - `covered` → `duplicate`（重复）；
  - `partially_covered` → `incremental`（增量）；
  - `not_found_in_scope` → `new_in_scope`（全新，仅限给定证据范围）。
  `novelty_assessment.novelty_classes` 为五类计数；原 `summary` 四项覆盖结论计数保持不变。
- 每条陈述输出 `overlap`（`nearest_source_id`、`best_score`、`overlap_dimensions`、`difference_dimensions`、`unknown_dimensions`、`evidence`）与 `difference_statement`（含可核查差异与“不得说成全球首创”的边界提示），以及类型化边界建议（场景迁移不能说成原理创新；数据类需核对分辨率/范围/许可/时间窗）。
- 置信度 `confidence`（确定性规则分数，非统计概率）：基准 0.85，`basis` 记录每条加减分原因。
  - `cannot_determine`：固定 0.2 / `low`；
  - `not_found_in_scope`：候选池 <3 篇 -0.3；`best_score >= PARTIAL_SIM - 0.08` -0.15；候选池 ≥5 且 `best_score < PARTIAL_SIM - 0.15` +0.05；
  - `covered` / `partially_covered`：`|best_score - 阈值| < 0.05` -0.2；最近来源已定位到具体证据记录 +0.05；没有任何字段维度重合 -0.1；
  - 陈述引用有问题 -0.2；涉冲突 -0.15；类型 `unspecified` -0.1；最终 clamp 到 0.05–0.95 并保留两位小数；
  - 等级：score ≥ 0.75 → `high`；0.45 ≤ score < 0.75 → `medium`；否则 `low`。`contested` 标记后按同一规则重算（含 -0.15）。
- 补检方向 `followup_search`：`keywords` 用 `top_terms` 取陈述最高权词（最多 6 个、排除停用词）；`queries` 生成“围绕最近来源补检其引文/被引/后续工作”“用关键词组合在更广数据库与最新时间窗复核”“按类型检索同任务/同数据/同评价口径对照工作”等方向；空陈述时提示先补写可检验陈述。`note` 说明不联网、不代表完整检索。

## 6. 冲突证据登记

- 同一 `field` 下存在 `supports` 与 `opposes` 两种极性的记录 → 登记一组冲突；显式 `contradicts` 按证据 id 或来源 id 匹配既有记录时登记显式矛盾，匹配不到记 `DANGLING_CONTRADICTS`。
- 冲突 `positions` 保留该字段下所有带极性的记录（含相反双方）的原文、定位、极性与核实状态；`resolution=retained_both_no_average`。不做多数表决、不平均、不擅自判定谁正确；摘要与不确定性提示需按材料质量与实验条件判断。
- 陈述的引用命中冲突证据/冲突来源/冲突字段，或最近来源（仅第 1 位）属于冲突来源，且结论为 `covered` / `partially_covered` 时标记 `contested=true`、追加边界说明并按含 -0.15 的规则重算置信度；未覆盖/无法确定的陈述不标记。

## 7. 可行性前提审计与资源/后续动作规划

- 前提类别由显式 `category` 别名（`data` / `compute` / `experimental` / `time` / `personnel` 等）或类别键对象给出，否则按文本线索推断，再否则归 `other`；`category_basis` 记录来源。
- 显式 `status` 先规范化为 supported / assumption / unsupported（含中英文同义词），并按下述规则审计最终状态：
  - 显式 `assumption` → `assumption`（若另有可核实证据，在 `basis` 中注明）；
  - 显式 `supported`：有可核实证据 → `supported_by_material`；有引用但均未通过核实 → 降级 `unverified`（`PREMISE_EVIDENCE_UNVERIFIED`）；没有任何引用 → 降级 `unsupported`（`PREMISE_SUPPORT_UNGROUNDED`）；
  - 显式 `unsupported` → `unsupported`；
  - 未给出或无法识别的显式状态（未知值记 `UNKNOWN_PREMISE_STATUS`）：有可核实证据 → `supported_by_material`；有引用但均未通过核实 → `unverified`；无引用时若命中假设线索词（“假设/假定/预计/估计/assume/estimate”等）→ `assumption`，否则 → `unsupported`。
- 每条前提输出 `status`、`basis`、`verified_evidence`、`rejected_evidence`（含未采用原因）、`contested`、问题列表与 `next_step`：`supported_by_material` 时为空字符串；否则按类别给出具体动作（数据→补数据规模/许可/获取定位或转显式假设并给替代方案；算力→补 GPU/时长依据或转假设并留余量；实验条件→补设备/场地/传感器来源；时间→补里程碑依据或转假设并设截止检查点；人员→补履历/分工或转假设并培训；其他→补来源或转假设并验证）。
- 可行性结论：无前提 → `cannot_determine`；存在 `unsupported` / `unverified` → `blocked_on_unverified_or_unsupported_premises`；仅存在 `assumption` → `feasible_conditional`（假设写入 `conditions`）；全部有据 → `feasible_evidence_backed`。`supported_by_material` 只表示给定材料中有可核实来源，不代表现实条件已独立证实。
- 资源与后续动作规划：`feasibility.resource_requirements` 按 `data` / `compute` / `experimental` / `time` / `personnel` / `other` 聚合存在的前提，输出 `count`、`status_counts`、`worst_status`（有 unsupported/unverified → `blocked`；否则有 assumption → `conditional`；否则 `supported`）、`premise_ids`、`blocking_premise_ids` 与类别级 `next_step`（`supported` 时为空）；`feasibility.next_steps` 按输入顺序列出每条未达 `supported_by_material` 的前提（`premise_id`、`status`、`category`、`action`）。

## 8. 检索覆盖、输出契约与立项决策

- `search_coverage` 完全由规范化 `scope`、筛选记录与来源计算：`queries` 取输入检索式，缺省时若纳入词多于 1 个用 ` AND ` 连接，否则取单条纳入词；`databases`、`language`、`protocol_status`（`protocol_status` / `review_status` / `registration` / `prisma` / `status` / `协议状态`，仅给协议文本时回退 `reported`，原文存入 `protocol_note`）；`criteria.include` / `criteria.exclude` 每项为 `{term, kind, matched_sources}`（来自筛选记录的 `matched_terms`），并保留原始纳排文本；`date_coverage` 对全部输入来源解析四位数年份，输出目标区间 `target`、`min_source_year`、`max_source_year`、`outside_target`、`unknown_year` 与 `source_years`；`field_coverage` 对任务/方法/数据/评价/结论五维统计 `present`、`total`、`missing_sources`；`pool_composition` 为筛选四类计数加 `pool_size`；附 `coverage_note` 与可复现核对步骤 `reproduce_steps`（核对纳排命中、日期、字段缺失、重复运行字节一致）。
- 输出契约经 `nv_policy.resolve_contract` 解析（与 `nv_result` 共用同一别名规则）：内置 26 个顶层键按原名接受；别名命中则映射到对应章节，并在结果顶层以原字段名写入同一内容、`contract_check.aliases` 记录映射；子字段别名按目标子载荷写入（`claims` / `innovation_claims` / `核心贡献` 等 → `novelty_assessment.claims`；`premises` / `可行性前提` → `feasibility.premises`；`boundaries` / `研究边界` → `research_question.boundaries`；`records` / `evidence_records` → `evidence_matrix`；`search_protocol` / `检索协议` → `search_coverage`；`prior_work` / `related_work` → `comparison_matrix`；`risks_and_mitigations` / `risk_register` → `uncertainties`；`检索关键词` / `queries` → `search_coverage.queries`；`screening_protocol` / `筛选方案` → `screening`；`resources` / `资源需求` → `feasibility`）；无法映射的字段记入 `contract_check.missing`、记 `CONTRACT_FIELD_UNMAPPED` 问题与不确定性、置 `status_flags.contract_missing=true` 与 `status=partial`。
- 立项决策 `decision` 由确定性规则从状态与各章节计算：
  - 五项门槛 `gate_checks`：`evidence_base`（候选池 >0）、`testable_question`（研究问题可检验）、`novelty_boundary`（并非全部陈述 covered）、`feasibility_premises`（可行性结论为 `feasible_evidence_backed` 或 `feasible_conditional`）、`output_contract`（无契约缺失字段）；每项含 `gate`、`label_zh`、`ok`、`detail`。
  - 建议 `recommendation` 按优先级：`status=insufficient_evidence` → `insufficient_evidence`；研究问题不可检验 → `revise_question`；契约缺失 → `fix_contract`；全部陈述 covered（且有陈述）→ `revise_claims`；存在 `unsupported` / `unverified` 前提 → `resolve_premises`；可行性为 `feasible_conditional`、存在假设、存在 `partially_covered` / `not_found_in_scope` 陈述、存在冲突或问题含弱要素 → `proceed_conditional`；否则 → `proceed`。每项带中文 `recommendation_zh`。
  - `rationale` 列出状态/证据数/陈述结论计数、可检验性得分/可行性结论/冲突组数/候选空白数、五类分布与范围声明；`conditions` 汇总可行性假设、补检条件与设想自带边界声明；`required_actions` 按问题拆解、覆盖重合、补检、前提补齐/假设验证、冲突核对与契约补齐生成行动清单；`scope_limit_note` 声明不声称全球首创或已完成实验。`summary` 末尾追加“立项建议：…”。

## 9. 总体状态、交付自检与 verify

- `insufficient_evidence`：无来源或候选池为空。
- `partial`：存在任一情况——研究问题缺失要素、无研究设想文本、有 `cannot_determine` 陈述、有 `unsupported` / `unverified` 前提、有需要上报的引文问题（mismatch / unknown_source / no_source_text）、有 `unclear` 或 `unclassified` 来源、缺失 `case_id`、输出契约缺失字段。`status_flags` 逐项给出 `missing_components`、`missing_proposal_text`、`undetermined_claims`、`ungrounded_premises`、`quote_issues`、`unclear_sources`、`unclassified_sources`、`missing_case_id`、`contract_missing`。冲突证据本身不强制降级，但会进入 `uncertainties`、置信度重算与摘要。
- `deliverable_check`（四交付六内容自检）：
  - `deliverables`：`problem_definition`（研究问题定义，`testable` / `needs_revision`）、`prior_work_comparison`（已有工作比较，`complete` / `missing_material`）、`innovation_identification`（创新点识别，`assessed` / `no_claims`）、`feasibility_judgment`（可行性判断，取可行性结论）；每项含 `label_zh`、`present`、`status`、`evidence_sections`、`summary`。
  - `content_coverage`：`question_decomposition`（问题拆解）、`search_coverage`（检索覆盖：检索式数/纳入词数/字段覆盖不完整维度数）、`evidence_backlinks`（证据回链：证据数与 grounded 数）、`conflicting_evidence`（冲突证据：冲突组数，无冲突时说明已输出空列表）、`synthesis`（综合结论：摘要前 180 字）、`research_gaps`（研究空白：候选空白数或未产生说明）；每项含 `label_zh`、`present`、`detail`。
  - 汇总 `all_four_deliverables_present`、`all_six_content_items_present` 与 `contract_missing`。
- `verify_result` 独立从输入重算，共 21 项检查：`case_id_matches_input`、`screening_counts_reconcile`、`claim_verdict_partition`、`claim_verdicts_grounded_and_bounded`、`novelty_classes_consistent`（每条 `novelty_class` 合法且与类型/结论一致、五类计数与 `novelty_classes` 一致）、`absence_claims_registered_as_uncertainty`、`conflicts_have_opposing_positions`、`premise_status_grounded`、`quote_verification_recomputed`、`contract_fields_present`、`required_sections_present`（含 `search_coverage` / `decision` / `deliverable_check`），以及重算一致性 `status_matches_recomputation`、`conflicts_match_recomputation`、`novelty_matches_recomputation`、`feasibility_matches_recomputation`、`search_coverage_matches_recomputation`、`decision_matches_recomputation`、`deliverable_check_matches_recomputation`、`question_matches_recomputation`、`evidence_matches_recomputation`、`summary_matches_recomputation`。任一失败退出码 3。
- `report.md` 由 `render_brief` 生成中文简报：案例与状态、验证结果、立项建议与门槛、契约缺口、研究问题与边界、逐条陈述（类别/结论/置信度/差异/补检方向）、类别分布、冲突/可行性/资源与后续动作、检索覆盖、输出校验与“不声称全球首创或已完成实验”的声明。
- 朴素基线（仅用于 `--labels` 对照）：覆盖 = 陈述文本是否为任一来源全文的子串（非空即 `not_found_in_scope` 并宣称 `declared_unique_without_boundary`）；可检验性 = 问题文本非空即视为可检验；前提状态直接信任输入 `status`；不核对引文、不登记冲突、不筛除来源。

## 9.5 目录自动发现与材料合并（nv_io / auto）

- 发现：按相对路径字典序递归扫描 `input_dir`，跳过隐藏目录、输出目录与 `__pycache__`；按可解析 JSON 的根形态识别 case 候选（对象含 `case_id` / `sources` / `proposal` 等键，`{case: ...}` 包装解包，根为列表取首个对象并记 `CASE_ROOT_LIST`）；无候选记 `CASE_JSON_MISSING`，无法解析记 `CASE_JSON_INVALID`，继续以最小/空案例分析。
- 题面：读取 task 文本中的 `output_contract` JSON 块并入 effective case（记 `CONTRACT_FROM_TASK`）；输入 case 已带契约时不覆盖。
- 附加材料：`.md` / `.txt` 追加为 `sources`（id 自动编号 `M01`…，`origin` 记相对文件名）；`.csv`（`source_id` / `quote` / `locator` / `field` 等列）追加到 `records`；`.json` 顶层键合并或追加 `sources` / `records`；`.html` 去标签取文本；PDF 由 `nv_pdf` 仅用标准库提取文本：支持未压缩与 FlateDecode / ASCII85Decode / ASCIIHexDecode / RunLengthDecode 过滤链（含间接 `/Length`）、ToUnicode CMap（`beginbfchar` / `beginbfrange`）与 `Tj` / `TJ` / `'` / `"` 文本操作符，清理断词连字符、连字与空行；显式跳过 `/Encrypt` 加密文档、图像流与 LZW/Crypt 等不支持编码并返回空串（标 `unreadable`，不猜测内容）；按内容哈希与文本去重（`skipped_duplicate`），二进制扩展名跳过（`skipped_binary`）；每个文件写入 `material_scan`（`file` / `status` / `note`），不静默丢弃。
- 合并与确定性：原 case 键保留，`_pre_issues` 由 `normalize_case` 合入 `issues`；`auto_run` 全程无时间戳、随机数、外部命令与网络，同一输入目录重复运行 `result.json` / `analysis.json` / `verification.json` / `report.md` / `effective_case.json` 字节一致。
- 诚实降级：normalize/audit 阶段异常时输出 `build_fallback_result` 完整 schema 骨架：`fallback.used=true`（含 `reason` / `note`）、`status=insufficient_evidence`、`decision.recommendation=insufficient_evidence`、`novelty_classes` 全 0、问题 `ANALYSIS_NOT_COMPLETED`、`verification={ok:false,failed:["analysis_not_completed"],checks:[]}`、`contract_check` 保留 `case_id` 并按契约列出 `present` / `aliases` / `missing`（可映射别名同样填充并写入 `input_summary.contract_missing_fields` 与 `deliverable_check.contract_missing`）；`report.md` 为诚实失败简报。

## 10. 已知限制

- 词面相似度对同义改写、缩写变体、跨语言材料与极短文本敏感；阈值 0.55/0.32 为合成样例校准的默认值，迁移到其他领域需人工抽检并可通过改动常量后重跑 `verify` 验证一致性。
- “部分 + 已核实引文”升级规则依赖输入引用确实指向近似来源；若引文核实但语义不相关，仍可能高估覆盖，需人工确认引文是否支持陈述的增量部分。
- 长筛选标准句的词元覆盖兜底（≥0.6）可能放宽字面匹配，`matched_terms` 保留原标准词供人工核对；短词不放宽。
- 置信度是确定性规则分数（0.05–0.95），不是统计置信概率；其加减分基于词面阈值边界、来源定位、冲突与引用问题，不能替代领域专家判断。
- 立项决策由五项门槛与固定优先级规则计算，仅反映输入证据与契约状态，不构成资助或伦理审查结论。
- 引文核对不做语义或模糊匹配：转述、翻译、OCR 噪声仍需标 `verbatim: false` 或修正引文；省略号分片与断行/弯引号归一已支持并记录 `quote_match`；`mismatch` 会触发 `partial` 状态。
- PDF 文本提取为 best-effort：支持 Flate/ASCII85/ASCIIHex/RunLength 过滤链与 ToUnicode CMap（bfchar/bfrange），不解析公式/表格版式、不执行 OCR；加密（`/Encrypt`）、纯图像与 LZW/Crypt 编码返回空并标 `unreadable`，公式、表格与多栏顺序需人工抽查。
- 日期范围用于覆盖汇总与 `date_in_range` 标记，不自动排除来源；前提类别未识别时归 `other`；`contradicts` 仅按证据/来源 id 匹配，不做跨语言语义矛盾检测；`followup_search` 只给补检方向，不联网检索。
- 全部结论受输入证据范围约束：`not_found_in_scope` 不是全球首创证明，`supported_by_material` 不是现实可行性证明。
