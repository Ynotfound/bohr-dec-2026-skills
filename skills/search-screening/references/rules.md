# 筛选与排序规则（ruleset 1.0.0）

本文件说明 `scripts/ss_core.py` 实际执行的规则，供复核、调参和撰写不确定性说明。所有步骤只使用输入 JSON 中的内容，离线、纯标准库、无时间戳，同一输入字节得到同一输出。

## 1. 输入归一化

- 候选集：按 `CANDIDATE_CONTAINER_KEYS` 顺序查找，常见键包括 `candidates`、`records`、`papers`、`documents`、`search_results`、`results`、`items`、`hits`、`candidate_records`、`articles`、`entries`、`corpus`、`候选文献` 等；也支持嵌套在 `input` / `data` / `case` 下一层，以及查询容器 `queries`/`searches`/`search_queries`/`query_records`/`query_log`/`search_log`/`query_inputs`/`retrieval_queries` 下的 `candidates`/`results` 列表。顶层直接是数组时整体作为候选列表，`case_id` 取文件名。
- 记录字段：每个规范字段有一组同义词（下划线与 camelCase 均映射），例如 `id`/`record_id`/`paperId`、`title`/`display_name`、`abstract`/`abstractText`/`abstract_inverted_index`（倒排索引按位置重建为文本）、`year`/`publicationYear`、`venue`/`journal`/`containerTitle`/`primary_location.source.display_name`、`authors`/`authorNames`/`authorships[].author.display_name`（含 `raw_author_name`/`family`+`given` 拆分）、`type`/`publicationType`、`keywords`/`indexTerms`（字符串列表或 `[{display_name}]` 对象列表合并为分号分隔文本）、`source`/`database`/`query`、`url`/`landing_page_url`。
- 查询容器：`queries` 等容器中的查询文本汇总到结果顶层 `queries`（`query`、`sources`、`record_refs`）；若查询条目只给出只含 `id` 的候选引用且同一 ID 在别处有完整记录，则该引用不生成重复占位记录，而是把查询文本作为该记录的 `query` 线索保留；查询条目自带完整候选记录时照常纳入候选。
- 任务说明（`task.md`）：`scripts/screen.py` 自动读取输入文件同目录的 `task.md`（或 `--task-md <path>` 显式指定），存入 `_external_task_text`。当输入字段缺失时，从 `Research question:` 行提取研究问题，从 `Include:` / `Inclusion criteria:` / `纳入:` 与 `Exclude:` / `排除:` 行提取标准，并识别时间范围与 “top N” 提示（`top_k_source=text_hint`）；输入中显式给出的字段优先，行式匹配使用完整分组，不会把 `Exclude:` 误当作标准文本。
- 缺失或重复的 ID：缺少 ID 时生成 `rec-001` 形式；重复 ID 的第二条起加 `__dup2` 后缀并记录 `duplicate_input_id` 标记与 warning。非对象候选（`null`、字符串等）保留为待定记录 `malformed_record`，不静默丢弃，也不编造标题。
- 研究问题：按 `research_question`、`query`、`question`、`topics`、`pico`、`title`、`研究问题` 等键查找，支持嵌套与字符串/列表/字典形态。
- 纳入/排除标准：`include_criteria`、`inclusion_criteria`、`criteria`（对象）、`population`、`design`/`method`/`intervention`、`exclude_criteria`、`exclusion_criteria`、`排除标准` 等；`criteria` 为对象时按 `KEY_GROUPS` 把 `population`/`participants` 归入人群组、`design`/`method`/`study_types` 归入设计组，其余归主题组。
- 时间范围：`time_range`、`year_range`、`publication_year_range`、`year_min`/`year_max`、`时间范围` 等，支持 `"2015-2025"`、`[2015, 2025]`、`{"start":…,"end":…}`、`"since 2015"`、`"2015 至 2025"` 等写法。
- `top_k`：按 `top_k`、`topk`、`k`、`top_n`、`cutoff`、`review_budget`、`budget`、`rank_k` 查找，缺省 10；命令行 `--top-k` 覆盖时 `top_k_source` 记为 `cli_override`。
- 标注（fixture）：候选内联的 `annotations` / `labels` / `opinions` / `decision` 等，以及顶层 `screening_annotations`、`annotations`、`opinions`、`manual_labels`、`fixture_opinions`、`人工标注` 等；取值统一归一为 `keep` / `exclude` / `pending` / `unknown`。引用不存在记录 ID 的标注保留在 `unmatched_annotations` 并给出 warning，不参与判定。

## 2. 条款解析与词项

- 分句：按 `;`、`；`、换行、`。`、`,`、`，`、`、` 切分；英文 ` or ` / ` and ` 与中文“或/和”再切一次（问题文本不切 or/and）。去掉 `include:`、`排除` 等前缀。
- 分组：含随机/队列/病例对照/试验/观察性/定性/实验/方案/综述等词归 `design`；含成人/儿童/青少年/老年/患者/动物/人群等词归 `population`；其余归 `topic`。
- 词项生成（英文）：小写化、停用词过滤、轻量词干（复数、`-ed`、`-ing`、长词尾 `e`）；生成单词项、相邻双词短语项；2 至 5 个内容词的整句作为一个高权重短语项。中文按连续汉字段生成二元组；2 至 4 字连续段额外生成整段短语项。同一输入中 3–4 词的全称短语会生成 3–4 字母缩写别名（如 cognitive behavioral therapy → cbt）；缩写单词项会复用这些短语别名反向匹配全称文本。不内置外部医学缩写词表。
- 基础权重：问题文本 2.0；纳入条款中主题/设计 3.0、人群 4.0；短语 +1（整句 +2）；同一词项出现在多个来源时权重累加 1.0。排除条款权重 4.0，并丢弃 `study`、`studies`、`result`、`data`、`population` 等泛词（多词排除条款要求所有剩余词项命中）。
- 排除条款匹配：先尝试短语项，再尝试单词项；多词条款要求所有词项均出现。匹配位置的三词窗口内出现否定词（`no` / `not` / `without` / `non` 等）则跳过该次命中。排除条款只在标题、类型、摘要、期刊、关键词中查找。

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
| P0 | 未识别到研究问题、纳入或排除标准（`no_criteria`） | `pending`（`criteria_missing`，置信度 ≤ 0.25） |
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
- 硬性排除优先于保留；`P0` 位于硬性排除之后、其余判定之前：若研究问题、纳入条款与排除条款都未解析出任何词项，则不臆测排除或排序，全部非硬排除记录置 `pending`，并写入 warning、uncertainty（`criteria_missing`）、limitations 与 `criteria_interpretation.criteria_missing=true`。缺失摘要优先于主题判断（正常模式）。年份缺失且无时间范围时只加 `missing_year` 标记，不升级。
- 标题模式（`title_only_mode`）：当候选数 ≥ 2 且全部缺少摘要时启用，仅依据标题与元数据筛选，阈值放宽为 EX3 < 0.14、core ≥ 0.35、设计 ≥ 0.18、人群 ≥ 0.20；置信度上限 0.55，加 `title_only_evidence` 标记、warning 与高等级不确定性条目。混合语料中缺摘要记录仍按 P1 待定。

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

## 7. 去重与版本

- 合并条件（并查集）：规范化 DOI 相同（去掉 `https://doi.org/`、`doi:`、小写、去尾 `/` 与 `.`）；规范化标题完全相同；标题内容词集合 Jaccard ≥ 0.92 且（第一作者姓氏相同或年份相差 ≤ 1）；标题 Jaccard ≥ 0.85 且第一作者姓氏相同与年份相差 ≤ 1；或摘要内容词集合 Jaccard ≥ 0.90（双方摘要至少 12 个词项）且第一作者姓氏相同与年份相差 ≤ 1。近似合并在候选数 ≤ 2000 时启用，标题/摘要词项与第一作者姓氏缓存一次计算，避免重复开销。
- 代表记录选择顺序：非预印本优先 → 正式发表优先（有期刊/会议/类型且非预印本）→ 元数据完整度（标题 2、摘要 3、年份 2、期刊 1、DOI 1、作者 1）→ 有摘要 → ID 字典序 → 输入顺序。代表缺失的字段用副本补齐，证据记录 ID 指向实际字段来源。
- 副本身份 `duplicate_relation`：`duplicate_record_same_doi`、`preprint_of_published`、`duplicate_title_record`、`near_duplicate_same_study`；副本标签 `duplicate`、去向 `merged`、`merged_into` 指向代表。
- 同一试验注册号（NCT / ISRCTN / ChiCTR / EudraCT 等）的多篇报告不合并，只在 `linked_reports` 中关联并进入不确定性说明，避免把随访或二次分析当成重复。

## 8. 输入标注（fixture）处理

- 同一记录的标注归一后出现 ≥ 2 种不同去向（`keep` / `exclude` / `pending`）：不按多数或平均裁决，升级为 `pending`，原因 `P6`，标记 `annotation_conflict`，记入 `conflicts.items`（`escalated_to_pending`）。
- 标注一致为 `keep` 且自动结论为保留：加 `annotation_agrees` 与 `R5`，评分 +5。
- 标注为 `exclude` 但自动保留：升级 `pending`，原因 `P7`，标记 `annotation_disagrees`。
- 标注为 `keep` 但命中硬性排除（EX1/EX2/EX4）：维持 `excluded`，原因 `P7`，并记录 `fixture_keep_vs_hard_exclusion` 分歧。
- 标注为 `pending`/不确定：保持或升级 `pending`，原因 `P8`，标记 `annotation_uncertain`。
- 标注只作为输入 fixture 记录，不当作标准答案，也不会绕过硬性排除或缺失证据。

## 9. 状态、不确定性与交接

- `status`：无候选为 `empty`；存在待定、冲突、未匹配标注、缺失摘要/年份、标题模式、未识别标准（P0）或输出契约缺字段为 `partial`；否则 `complete`；`run` 在输入文件缺失、非 UTF-8、非法 JSON 或顶层既非对象也非数组时写出 `status="error"` 的最小诚实结果（空清单、`pipeline_completed=false`、错误说明）并返回退出码 2。状态只描述筛选完成度，不代表官方得分。
- 没有任何记录通过纳入判定（`keep=0`）时 `ranking=[]`，并在 `warnings`、`status_detail`（“无保留项”）与 `limitations` 中说明，提示核对研究问题与标准解析。
- `uncertainty.level`：`unknown`（无有效记录）/ `high`（存在冲突或待定占比高）/ `medium`（有缺失或未匹配标注）/ `low`。
- `evidence` 每条包含 `record_id`、`field`、`start`、`end`、`quote`，`quote` 是归一化字段文本的精确切片（最长约 220 字符），可用 `verify` 回查原记录。
- 不生成内容缺失字段，不补造文献、摘要、年份、作者或结论；真实研究质量只做启发式提示，最终科学判断交人工复核。

## 10. 已知限制

- 词项匹配是词法级的，不做受控词表或语义同义词扩展（例如 `mice` 不会自动等同于 `animal`）；域外缩写、拼写变体可能漏配。
- 中文没有分词器，依赖连续汉字二元组与短语；跨标点或语序变化可能降低召回。
- 启发式阈值（0.24 / 0.58 等）在随附合成样例上校准，不是官方标准；隐藏案例中若标准写法差异很大，可能把边界记录置为 `pending`，需要 Agent 或人工按任务材料复核。
- 只在离线本地处理 JSON，不访问网络、数据库或在线检索；不声称全局召回。
- `title_only_mode` 的排序只反映标题证据，置信度刻意压低。
- 任务说明提取依赖 `Research question:` / `Include:` / `Exclude:` 等行式写法与 “top N” 提示；自由散文式标准可能提取不全，此时若完全没有解析出标准会触发 P0 全部 pending，需要 Agent 读取 `task.md` 后无损补齐标准字段重跑。
- 缩写与全称的双向匹配只在同一输入内成对出现时生效（短语生成缩写别名、缩写词项复用短语别名），不内置外部医学缩写词表。
- 查询容器中只有 ID 的候选引用只作为查询线索并入记录 `query`，不生成独立记录；若同一候选在多个查询中重复出现且未带 ID/内容，可能无法关联到原记录。
