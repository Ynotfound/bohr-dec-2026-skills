# 筛选与排序规则（ruleset 1.0.0）

本文件说明 `scripts/ss_core.py` 实际执行的规则，供复核、调参和撰写不确定性说明。所有步骤只使用输入 JSON 中的内容，离线、纯标准库、无时间戳，同一输入字节得到同一输出。

## 1. 输入归一化

- 候选集：按 `CANDIDATE_CONTAINER_KEYS` 顺序查找，常见键包括 `candidates`、`records`、`papers`、`documents`、`search_results`、`results`、`items`、`hits`、`candidate_records`、`articles`、`entries`、`corpus`、`候选文献` 等；也支持嵌套在 `input` / `data` / `case` 下一层，以及查询容器 `queries`/`searches`/`search_queries`/`query_records`/`query_log`/`search_log`/`query_inputs`/`retrieval_queries` 下的 `candidates`/`results` 列表。顶层直接是数组时整体作为候选列表，`case_id` 取文件名。
- 记录字段：每个规范字段有一组同义词（下划线与 camelCase 均映射），例如 `id`/`record_id`/`paperId`、`title`/`display_name`、`abstract`/`abstractText`/`abstract_inverted_index`（倒排索引按位置重建为文本）、`year`/`publicationYear`、`venue`/`journal`/`containerTitle`/`primary_location.source.display_name`、`authors`/`authorNames`/`authorships[].author.display_name`（含 `raw_author_name`/`family`+`given` 拆分）、`type`/`publicationType`、`keywords`/`indexTerms`（字符串列表或 `[{display_name}]` 对象列表合并为分号分隔文本）、`source`/`database`/`query`、`url`/`landing_page_url`。
- 查询容器：`queries` 等容器中的查询文本汇总到结果顶层 `queries`（`query`、`sources`、`record_refs`）；若查询条目只给出只含 `id` 的候选引用且同一 ID 在别处有完整记录，则该引用不生成重复占位记录，而是把查询文本作为该记录的 `query` 线索保留；查询条目自带完整候选记录时照常纳入候选；只含 ID 且找不到对应完整记录的引用会被忽略并写入 warning，不生成占位记录。输入没有显式研究问题键时，按 `queries` 容器中的查询文本作为研究问题来源；已有显式研究问题键（含嵌套容器）时不会被查询文本或题面替代。
- 任务说明（`task.md`）：`scripts/screen.py` 自动读取输入文件同目录的 `task.md`（或 `--task-md <path>` 显式指定），存入 `_external_task_text`。当输入字段缺失时，从 `Research question:` 行提取研究问题（宽松匹配只接受带问号或祈使主题的片段，泛泛说明文字不充当研究问题），从 `Include:` / `Inclusion criteria:` / `纳入:` 与 `Exclude:` / `排除:` 行提取标准（一行可含多条标准），并识别时间范围与 “top N” 提示（`top_k_source=text_hint`）；输入中显式给出的研究问题、纳入/排除标准与时间范围优先，对应字段已给出时不再从题面追加或覆盖，行式匹配使用完整分组，不会把 `Exclude:` 误当作标准文本。题面年份区间只在含时间/出版语义的行上解析（`_TASK_TIME_CUE_RE`：publish*/publication/year/date/time/period/range/since/from/between/after/before/prior/within/recent/last/past 及 发表/出版/年份/时间/期间/范围/自/从/以来/最近等），支持 `between 2015 and 2025`、`2015-2025`、`since 2015` 等写法；无时间提示的行（如编号窗口说明）不触发范围。此外解析 `Inclusion criteria` / `Exclusion criteria`（含 `纳入标准` / `排除标准` 等）标题行之后的项目符号（`-`、`*`、`+`、`•`、`·`、`–`、`—`）或编号（`1.`、`1)`、`1、`、`(1)`）列表，每项作为一条独立标准（来源 `task_text.criteria_section`），缩进续行并入前一项，空行或非缩进正文行结束该列表；并解析单行散文模式 `eligible if ...` / `included if ...` / `were included if ...` / `inclusion criteria are|were|include ...` 与 `excluded if ...` / `were excluded if ...` / `not eligible if ...` / `exclusion criteria are|were|include ...`（来源 `task_text.criteria_prose`，随后按逗号、分号与 and 再切分为多条条款）。冒号后的行式匹配只取同一行内容，不会吞掉下一行的首个列表项或正文；仅在输入未显式给出对应标准时启用标题列表与散文解析。
- 缺失或重复的 ID：缺少 ID 时生成 `rec-001` 形式；重复 ID 的第二条起加 `__dup2` 后缀并记录 `duplicate_input_id` 标记与 warning。非对象候选（`null`、字符串等）保留为待定记录 `malformed_record`，不静默丢弃，也不编造标题。
- 研究问题：按 `research_question`、`research_query`、`question`、`query`、`topic`、`objective`、`aim`、`pico`、`研究问题` 等强键（不含泛用 `title`）在顶层与嵌套容器（`input`/`data`/`case`/`task`/`task_data`/`task_spec`/`spec`）中查找，支持字符串/列表/字典形态；缺省时依次采用 `task.md` 中带疑问/祈使主题的问题片段、查询容器的查询文本、泛用 `title` 字段，最后才用宽松的题面/字段文本。
- 纳入/排除标准：`include_criteria`、`inclusion_criteria`、`criteria`（对象或字符串）、`population`、`design`/`method`/`intervention`、`exclude_criteria`、`exclusion_criteria`、`排除标准` 等；`criteria` 为对象时按 `KEY_GROUPS` 把 `population`/`participants` 归入人群组、`design`/`method`/`study_types` 归入设计组，其余键值作为包含条目归入主题组；嵌套 `criteria` 对象逐键展开，嵌套字符串按 `Include`/`纳入` 与 `Exclude`/`排除` 标签再解析；同一子句（来源+文本+组别）去重只计一次。
- 时间范围：`time_range`、`year_range`、`publication_year_range`、`year_min`/`year_max`、`时间范围` 等，支持 `"2015-2025"`、`[2015, 2025]`、`{"start":…,"end":…}`、`"since 2015"`、`"2015 至 2025"`、`"between 2015 and 2025"` 及 `2020年` 等中文后缀年份写法；年份提取要求前后不紧邻 ASCII 字母或数字（`YEAR_RE`），避免把编号片段当成年份。
- `top_k`：按 `top_k`、`topk`、`k`、`top_n`、`cutoff`、`review_budget`、`budget`、`rank_k` 查找，缺省 10；命令行 `--top-k` 覆盖时 `top_k_source` 记为 `cli_override`。
- 标注（fixture）：候选内联的 `annotations` / `labels` / `opinions` / `decision`，以及匹配 `reviewer`、`reviewer_N`、`reviewer_a`、`annotator`、`rater`、`opinion`/`opinion_N` 形态的键（`screening_status`、`reviewer_note` 等元数据键不当作标注），以及顶层 `screening_annotations`、`annotations`、`opinions`、`manual_labels`、`fixture_opinions`、`人工标注` 等；取值统一归一为 `keep` / `exclude` / `pending` / `unknown`。引用不存在记录 ID 的标注保留在 `unmatched_annotations` 并给出 warning，不参与判定。

## 2. 条款解析与词项

- 分句：按 `;`、`；`、换行、`。`、`,`、`，`、`、` 切分；英文 ` or ` / ` and ` 与中文“或/和”再切一次（问题文本不切 or/and）。去掉 `include:`、`排除` 等前缀。
- 分组：含随机/队列/病例对照/试验/观察性/定性/实验/方案/综述等词归 `design`；含成人/儿童/青少年/老年/患者/动物/人群等词归 `population`；其余归 `topic`。
- 词项生成（英文）：小写化、停用词过滤、轻量词干（复数、`-ed`、`-ing`、长词尾 `e`）；生成单词项、相邻双词短语项；2 至 5 个内容词的整句作为一个高权重短语项。中文按连续汉字段生成二元组；2 至 4 字连续段额外生成整段短语项。同一输入中 3–4 词的全称短语会生成 3–4 字母缩写别名（如 cognitive behavioral therapy → cbt）；缩写单词项会复用这些短语别名反向匹配全称文本。不内置外部医学缩写词表。
- 基础权重：问题文本 2.0；纳入条款中主题/设计 3.0、人群 4.0；短语 +1（整句 +2）；同一词项出现在多个来源时权重累加 1.0。排除条款权重 4.0，并丢弃 `study`、`studies`、`result`、`data`、`population` 等泛词（多词排除条款要求所有剩余词项命中）；同义组/缩写别名扩展只作用于问题与纳入词项，不作用于排除条款，避免排除词的同义词误伤合法记录。
- 排除条款匹配：先尝试短语项，再尝试单词项；多词条款要求所有词项均出现。匹配位置的三词窗口内出现否定词（`no` / `not` / `without` / `non` 等）则跳过该次命中。排除条款只在标题、类型、摘要、期刊、关键词中查找，且词项不做同义组/缩写扩展。
- 标准冲突提示：生成词项后，只统计来源包含 `include` 的词项（纳入条款及其同义/缩写别名）；若排除条款某个词干同时出现在该集合中（仅研究问题或题面中的词不触发），则记入 `criteria_interpretation.criteria_conflicts`（每项 `{term, stems, clause, note}`，`term` 为纳入侧展示词）。该提示不改变逐条判定（硬性排除 `EX1` 仍优先），但会写入 warning、`uncertainty`（`level=medium, issue=criteria_conflict`）与 `limitations`，把 `status` 降为 `partial`，并在 `status_detail` 说明需人工确认标准是否矛盾。

## 3. 覆盖度

- 字段权重：摘要 1.0，关键词 0.9，标题 0.6（摘要优先；同一词项只取最佳字段一次）。
- 覆盖率 `coverage = Σ(命中词项权重 × 字段权重) / Σ(词项权重)`，按 `topic`、`population`、`design` 分别计算。
- 综合覆盖度 `combined`：三组都存在时 `0.60×topic + 0.20×population + 0.20×design`；只有一组辅助组时 `0.65/0.35`；仅有主题组时等于主题覆盖率。

## 4. 判定规则（按顺序，先命中先定基础标签）

| 规则码 | 条件 | 标签 / 去向 |
| --- | --- | --- |
| EX4 | 记录标记撤稿（`retracted` / `retraction` 等） | `excluded` |
| EX1 | 命中任一排除条款 | `excluded` |
| EX2 | 出版年超出时间范围 | `excluded` |
| P0 | 未识别到研究问题或纳入标准（`no_criteria`；仅有排除条款不算具备纳入条件） | `pending`（`criteria_missing`，置信度 ≤ 0.25） |
| P1 | 缺少摘要（正常模式） | `pending` |
| EX3 | 主题覆盖度 < 0.24（标题/摘要未支持问题） | `excluded` |
| P9 | 主题覆盖度 ≥ 0.24 但 < 0.30 的综述 | `pending` |
| R3 | 综述/荟萃分析且主题覆盖度 ≥ 0.30 | `background` |
| R2 | 间接设计（定性、二次分析、验证、过程评价、方案等）且主题覆盖度 ≥ 0.35 | `method` |
| P5 | 主题覆盖度 ≥ 0.58，设计覆盖度 < 0.30（存在设计组时） | `method` |
| P4 | 主题覆盖度 ≥ 0.58，人群覆盖度 < 0.34（存在人群组时） | `pending` |
| R1 | 主题覆盖度 ≥ 0.58，其余纳入检查通过 | `core` |
| R4 | 主题覆盖度在 [0.24, 0.58) | `method` |
| P2 | 基础标签为保留但年份缺失且存在时间范围 | 升级 `pending` |

说明：

- 研究问题本身在问综述/荟萃分析时，不把综述降为背景（`is_review` 关闭）。
- 硬性排除优先于保留；`P0` 位于硬性排除之后、其余判定之前：若研究问题与纳入条款均未解析出正向词项（仅解析出排除条款也按无纳入条件处理），则不臆测排除或排序，全部非硬排除记录置 `pending`，并写入 warning、uncertainty（`criteria_missing`）、limitations 与 `criteria_interpretation.criteria_missing=true`；命中 EX4/EX1/EX2 的记录仍按硬排除处理。缺失摘要优先于主题判断（正常模式）。年份缺失且无时间范围时只加 `missing_year` 标记，不升级。
- 标题模式（`title_only_mode`）：当候选数 ≥ 2 且全部缺少摘要时启用，仅依据标题与元数据筛选，阈值放宽为 EX3 < 0.14、core ≥ 0.35、设计 ≥ 0.18、人群 ≥ 0.20；置信度上限 0.55，加 `title_only_evidence` 标记、warning 与高等级不确定性条目。混合语料中缺摘要记录仍按 P1 待定。
- 标准冲突（`criteria_conflicts` 非空）只做提示与状态降级，不触发 `P0`，也不跳过任何规则；`criteria_missing` 仍只由研究问题与纳入词项是否为空决定。

## 5. 评分（0–100，确定性百分位整数用于排序与并列）

| 分项 | 上限 | 计算 |
| --- | ---: | --- |
| relevance | 45 | `45 × combined` |
| evidence | 15 | 有摘要 +8；摘要 ≥ 200 字符 +2；摘要含数字/统计线索 +3；摘要命中 ≥ 2 个相关词项 +2 |
| criteria_fit | 15 | 基准 15；人群覆盖不足 −6；设计覆盖不足 −5；缺年份 −4（下限 0） |
| metadata | 10 | 标题 2、摘要 3、年份 2、期刊 1、DOI 1、作者 1 |
| source_quality | 5 | 正式发表且有 DOI 5 / 正式发表 4 / 预印本 3 或无 DOI 2 / 未知 1 |
| type_fit | 5 | 原始研究 5；无类型 3；间接设计 2；综述 2 |
| annotation_consistency | 5 | 输入标注与自动结论一致（`annotation_agrees`）+5 |

总分截断到 [0, 100]，保留两位小数；`score_hundredths = round(score × 100)`。合并副本不评分（`score = null`）。

## 6. 排序与并列

- 仅 `decision = keep` 的记录进入 `ranking`，按标签层级 `core < method < background`，同层按 `score_hundredths` 降序，再按证据条数降序、年份新者优先、ID 字典序升序。
- 同层且同分共享 `tie_group`（`G01`、`G02`…），名次按上述稳定次序连续编号；`top_k_ids` 为 `ranking` 前 k 个 ID。
- `pending` 与 `excluded` 只列清单，不占用名次；`pending` 按分数降序、ID 升序给 `review_priority`，并写入 `handoff.review_queue`。
- `ranking`、`top_k_entries`、`pending`、`excluded` 与 `screened_records` 每条记录都带 `record_id`（等于 `id`）与 `rationale`（把 `reasons` 中每条格式化为 `[规则码] 说明` 后用 `；` 连接；重复记录使用合并说明）。结果顶层另有 `time_range`（`{start, end, sources}`）与 `human_review_ids`（按 `pending` 顺序的 ID 列表，与 `handoff.human_review_ids` 相同）。

## 7. 去重与版本

- 合并条件（并查集）：规范化 DOI 相同（去掉 `https://doi.org/`、`doi:`、小写、去尾 `/` 与 `.`）；规范化标题完全相同；标题内容词集合 Jaccard ≥ 0.92 且（第一作者姓氏相同或年份相差 ≤ 1）；标题 Jaccard ≥ 0.85 且第一作者姓氏相同、年份一致且双方均无试验注册号；或摘要内容词集合 Jaccard ≥ 0.90（双方摘要至少 12 个词项）且第一作者姓氏相同、年份相差 ≤ 1 且双方均无试验注册号。带试验注册号的多篇报告不满足上述近似条件（按同一研究的不同报告处理）。近似合并在候选数 ≤ 2000 时启用，标题/摘要词项、第一作者姓氏与注册号检测缓存一次计算，避免重复开销。
- 代表记录选择顺序：非预印本优先 → 正式发表优先（有期刊/会议/类型且非预印本）→ 元数据完整度（标题 2、摘要 3、年份 2、期刊 1、DOI 1、作者 1）→ 有摘要 → ID 字典序 → 输入顺序。代表缺失的字段用副本补齐，证据记录 ID 指向实际字段来源。
- 副本身份 `duplicate_relation`：`duplicate_record_same_doi`、`preprint_of_published`、`duplicate_title_record`、`near_duplicate_same_study`；副本标签 `duplicate`、去向 `merged`、`merged_into` 指向代表。
- 同一试验注册号（NCT / ISRCTN / ChiCTR / EudraCT 等）的多篇报告不合并，只在 `linked_reports` 中关联并进入不确定性说明，避免把随访或二次分析当成重复。

## 8. 输入标注（fixture）处理

- 候选内联标注键只认 `annotations` / `labels` / `opinions` / `decision` 与 `reviewer`、`reviewer_N`、`annotator`、`rater`、`opinion`/`opinion_N` 等形态，`screening_status`、`reviewer_note` 等元数据键不误判为标注。
- 同一记录的标注归一后出现 ≥ 2 种不同去向（`keep` / `exclude` / `pending`）：不按多数或平均裁决，升级为 `pending`，原因 `P6`，标记 `annotation_conflict`，记入 `conflicts.items`（`escalated_to_pending`）。
- 标注一致为 `keep` 且自动结论为保留：加 `annotation_agrees` 与 `R5`，评分 +5。
- 标注为 `exclude` 但自动保留：升级 `pending`，原因 `P7`，标记 `annotation_disagrees`。
- 标注为 `keep` 但命中硬性排除（EX1/EX2/EX4）：维持 `excluded`，原因 `P7`，并记录 `fixture_keep_vs_hard_exclusion` 分歧。
- 标注为 `pending`/不确定：保持或升级 `pending`，原因 `P8`，标记 `annotation_uncertain`。
- 标注只作为输入 fixture 记录，不当作标准答案，也不会绕过硬性排除或缺失证据。

## 9. 状态、不确定性与交接

- `status`：无候选为 `empty`；存在待定、标注冲突、未匹配标注、缺失摘要/年份、标题模式、未识别标准（P0）、标准冲突（`criteria_conflicts`）或输出契约缺字段为 `partial`；否则 `complete`；`run` 在输入文件缺失、非 UTF-8、非法 JSON 或顶层既非对象也非数组时写出 `status="error"` 的诚实结果（`pipeline_completed=false`、契约形态字段与空清单、`sources=[]`、`change_records` 含 `input_error`、错误说明）并返回退出码 2。状态只描述筛选完成度，不代表官方得分。
- 没有任何记录通过纳入判定（`keep=0`）时 `ranking=[]`，并在 `warnings`、`status_detail`（“无保留项”）与 `limitations` 中说明，提示核对研究问题与标准解析。
- `uncertainty.level`：`unknown`（无有效记录）/ `high`（存在标注冲突或待定占比高）/ `medium`（有缺失、未匹配标注或标准冲突）/ `low`。
- `evidence` 每条包含 `record_id`、`field`、`start`、`end`、`quote` 与 `locator`（`record_id#field[start:end]`），`quote` 是归一化字段文本的精确切片（上下文填充约 30 字符、最长约 170 字符；文本溢出时回退到 40 字符内切片），可用 `verify` 回查原记录；`matched_terms` 只输出前 8 条命中预览（含 `term`、`group`、`field`、`weight`、`factor`、`start`、`end`、`quote`），避免结果膨胀。
- 结果顶层含 `sources`（逐条输入来源与 `locator`）和 `change_records`（`seq`/`type`/`target`/`detail`，覆盖 `input_read`、`criteria_interpretation`、`merge_duplicate`、`metadata_enrichment`、`pending_review`、`screen_and_rank`、`editorial_note`、`contract_alias` 与错误时的 `input_error`）。
- 输出契约检查：`output_contract_check` 同时做顶层别名与嵌套字段别名回填（见 `references/contract.md` 第 4 节），嵌套检查结果在 `nested_checks`；未补齐的嵌套字段列入 `missing_from_result` 并把状态降级。`ss_verify.py` 第 17 项同时核对顶层必需字段与嵌套条目字段是否存在。
- 不生成内容缺失字段，不补造文献、摘要、年份、作者或结论；真实研究质量只做启发式提示，最终科学判断交人工复核。

## 10. 已知限制

- 词项匹配是词法级的，不做受控词表或语义同义词扩展（例如 `mice` 不会自动等同于 `animal`）；域外缩写、拼写变体可能漏配。
- 中文没有分词器，依赖连续汉字二元组与短语；跨标点或语序变化可能降低召回。
- 启发式阈值（0.24 / 0.58 等）在随附合成样例上校准，不是官方标准；隐藏案例中若标准写法差异很大，可能把边界记录置为 `pending`，需要 Agent 或人工按任务材料复核。
- 只在离线本地处理 JSON，不访问网络、数据库或在线检索；不声称全局召回。
- `title_only_mode` 的排序只反映标题证据，置信度刻意压低。
- 任务说明提取支持 `Research question:` / `Include:` / `Exclude:` / `纳入:` / `排除:` 等行式写法、标题下的项目符号/编号列表、`eligible if`/`excluded if` 等散文句与 “top N” 提示；显式字段优先，题面年份只在含时间/出版提示语的行上解析（无提示的编号/窗口说明不当作范围）；非缩进的普通正文行会结束列表，嵌套表格或极自由的长段落仍可能提取不全，此时若没有解析出研究问题或纳入标准会触发 P0（非硬排除记录全部 pending），需要 Agent 读取 `task.md` 后无损补齐标准字段重跑。
- `criteria_conflicts` 仅基于纳入条款与排除条款之间的词干重叠（含同义/缩写别名）判断，研究问题中的词不参与，可能对合理措辞给出提示，也可能漏掉语义矛盾；它只触发 warning/uncertainty 与 `status=partial`，不改变逐条判定。
- `worksheet` 导出的 CSV 只有机器结论与留空的人工列，不回写结果；`demo` 的 `ablation.json` 只在虚构样例上逐项削去单一能力做对照，不代表真实案例中的因果贡献或官方评分。
- 缩写与全称的双向匹配只在同一输入内成对出现时生效（短语生成缩写别名、缩写词项复用短语别名），不内置外部医学缩写词表。
- 查询容器中只有 ID 的候选引用只作为查询线索并入记录 `query`，不生成独立记录；找不到完整记录的引用忽略并写 warning；若同一候选在多个查询中重复出现且未带 ID/内容，可能无法关联到原记录。

## 11. 复核工作表与自测对照

- `python3 -B scripts/screen.py worksheet [result.json] [out.csv]` 从结果 JSON 只读导出 21 列复核工作表（列定义与队列见 `references/contract.md` 第 7 节，模板 `assets/review_template.csv`），不修改结果文件。
- `demo` 额外生成 `ablation.json`：在随附虚构样例上依次关闭输入标注意见、去重、排除条款、时间范围与摘要（仅标题压力测试），输出各变体相对完整规则的指标差，仅用于自测能力贡献。
