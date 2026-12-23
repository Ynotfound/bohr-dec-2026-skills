# 规则与阈值参考

适用版本 `library-annotations/1.0.0`。规则全部在脚本中实现；仅第 9 节列出的四个阈值可由 `case.json` 的 `rules` 覆盖。

## 1. 输入适配与文档清点

- `case.json` 为对象；缺 `case_id` 时结果记 `unknown-case`。
- 文档内容优先级：内联分页 `pages`/`page_texts`/`page_contents`（可含 `text`、`blocks`、`width`、`height`）→ 内联 `content`/`text`/`body`/`markdown`/`raw_text`/`html` → 相对 `case.json` 所在目录读取真实文件。
- 可读文本扩展名：`.md .markdown .txt .text .html .htm .json .csv .tsv .yaml .yml .log .rst .tex`。PDF 只做文本字面量回退抽取并标 `pdf_best_effort_text`；无内容时 `content_available=false`，标 `missing_file`、`pdf_text_unavailable` 等，绝不补造正文。
- 哈希：对实际读到的字节或内联文本计算 SHA-256。给了 `declared_sha256` 时比较得到 `match` 或 `mismatch`（标 `hash_mismatch`）；未给为 `not_declared`。文件名含 `副本`、`拷贝`、`复制`、`copy`、`backup`、`备份`、`duplicate`、`(1)`、`(2)` 记为副本候选。
- HTML 先转纯文本；分页按显式页标（`--- page N ---`、`[Page N]`、`Page N:` 等）或换页符切分，无页标则为单页。多栏块按声明的列顺序或几何位置排序（依据 `blocks`、`bbox`、`col`/`col_name` 与页宽），避免把双栏串成一行。
- 权限：`access`/权限字段含 `confidential restricted private secret internal embargo 机密 保密 受限` 之一即为受限文档，只保留路径与元数据；其批注、预置笔记、内容不进入 notes/links/answers，写入 `skipped` 的受限码。
- 文档元数据行归并为 `metadata_catalog`；路径生成 `directory_tree`；扩展名归一为 `doc_type`。
- 版本关系来源：文档字段 `alias_of`、`supersedes`，`version_notes`（文本或字典的 replaces/alias 关系），`aliases` 列表，以及 `documents`、`structured_notes`、`prior_state` 等别名解析。

## 2. 批注规范化

批注字段别名很多，脚本用 `pick()` 取首个非空值（如 `quote/selected_text/excerpt/span_text/anchor_quote`、`comment/note/remark/body`、`tags/tag_labels`、`page/page_number/page_no/page_index` 等）。

**类型映射**

| 规范类型 | 常见原始值（不区分大小写与空白） |
| --- | --- |
| `highlight` | highlight, highlighter, hl, 高亮 |
| `underline` | underline, underlining, 下划线 |
| `strikethrough` | strikethrough, strikeout, strike, 删除线 |
| `margin_note` | note, margin, margin_note, marginnote, sidenote, sticky, comment, 页边批注, 旁注, 批注 |
| `handwritten` | handwritten, handwriting, ink, pen, 手写, 手写批注 |
| `web_clip` | clip, web_clip, clipping, webclip, 剪藏, 网页剪藏 |

匹配不上时记为 `other:<规范化原文>`，`type_status=unknown`，并进入 `types.unknown_type_raw`。无类型但带颜色时推为 `highlight`，否则 `margin_note`，`type_status=inferred`，标 `type_inferred`。

**颜色与含义**

- 同义词归一到九种基本色：yellow、green、blue、red、purple、orange、pink、gray、cyan（grey→gray，teal→cyan 等）。
- 3 位或 6 位十六进制色在 RGB 空间找最近基本色；距离不超过 70 视为该已知色，否则保留十六进制字符串为 `color_name`，`color_known=false` 并标 `unknown_color`。
- 颜色含义优先级：批注自带的 `meaning`/`color_meaning`/`legend_label`/`semantic` → 案例 `legend.colors` 中该色的定义 → 已知色的默认含义。未知颜色不臆测含义（`color_meaning=null`）。

| 已知色 | 默认含义 |
| --- | --- |
| yellow | key point or important claim |
| green | method, definition or reusable procedure |
| blue | condition, parameter or protocol |
| red | caveat, limitation or open question |
| purple | finding to cite |
| orange | value or claim to verify |
| pink | secondary note or example |
| gray | background or context |
| cyan | supplementary detail |

**页码与其他字段**

- `page`/`page_number` 为 1 基；`page_index`/`page_idx`/`page0` 为 0 基，加 1 记为 `page_indexed`；数值 0 视为 1 并标 `page_zero_shifted`（`page_corrected` 时保留原始声明）。无法解析则 `page_claim=null`。
- 保留 `offset_claim`、`bbox`、`ocr_confidence`（0–1，超过 1 视为百分数再除 100；低于 0.5 标 `low_ocr_confidence`）、`tags`（逗号、分号、顿号、空格分隔）、`author`、`date`（规整到 `YYYY-MM-DD` 前缀）、`version_label`、`source_url`、声明实体。

## 3. 锚点定位

顺序尝试，命中即停（在声明页命中优先，其次其他页）：

| 步骤 | 匹配方式 | 典型 `match_mode` | `verified` | `confidence` |
| --- | --- | --- | --- | --- |
| 1 | 声明页（或任意页）归一化文本精确匹配 | `exact`；带 bbox 为 `exact_bbox`、`exact_bbox_line`、`exact_bbox_multi`；带偏移为 `exact_offset`、`exact_offset_nearest` | 是 | 0.99；带 bbox/偏移上限 0.97/0.92/0.85；`ambiguous_multiple` 为 0.65 |
| 2 | 其他页精确匹配 | `page_corrected` 或 `page_corrected_bbox` 等 | 是 | 不超过 0.8，并报 `page_corrected` |
| 3 | OCR 混淆折叠后精确匹配 | `ocr_corrected`、`page_corrected_ocr` 及带 bbox/offset 变体 | 是 | 0.7+0.25×相似度，上限 0.95 |
| 4 | 模糊匹配，相似度 ≥ `anchor_fuzzy_threshold` | `fuzzy`、`fuzzy_ocr_corrected`、`fuzzy_page_corrected` | 是，标 `fuzzy_anchor` | 0.6+0.35×相似度，上限 0.95 |
| 5 | 相似度在 `anchor_uncertain_floor` 与阈值之间 | `uncertain_candidate` | 否，标 `low_confidence_anchor` | 相似度×0.8 |
| 6 | 仍不满足 | `unanchored` | 否，标 `anchor_not_found` | 0 |

- 归一化折叠空白、大小写、常见标点；OCR 折叠把 `o→0`、`l/i/|/!→1` 等易混字符归一；同时保留到原始字符的映射，`resolved_quote` 返回原文切片，不用错别字替换原文。
- 同一页多处出现时：有 bbox 选落入或最近 bbox 的出现；有声明偏移选最近偏移且相差不超过 2 字符为 `offset_match`，否则标 `offset_claim_mismatch`；均无则取第一处并标 `ambiguous_anchor`。
- bbox 存在但未压中任何文本块，或锚定文本所在块不在 bbox 覆盖块内，标 `bbox_mismatch`。
- 无批注引文但有页时退化为 `page_level`（`verified=false`，`confidence=0.4`，标 `page_level_anchor`）；文档缺文本或没有可用页时 `unanchored` 并报 `anchor_no_source_text`。
- 锚点记录页码、块序号与列、`char_start/char_end`、行号列号、`resolved_quote`、`match_mode`、`confidence`、`verified`、`anchor_reason`、`anchor_sha256`；`anchor_sha256` 是该锚点的稳定摘要，供笔记证据引用。
- 锚点不确定性码：`anchor_no_source_text`、`anchor_not_found`、`page_level_anchor`、`fuzzy_anchor`、`low_confidence_anchor`、`ambiguous_anchor`、`page_corrected`、`ocr_normalized_match`、`bbox_mismatch`、`offset_claim_mismatch`。

## 4. 笔记结构化

- 每条批注生成一条笔记（`N001` 起），字段含 `annotation_id`、`annotation_ids`、`logical_id`、文档与文档组、`category`、`claim`、`claim_source`、`evidence_quote`、`evidence_status`、`evidence_anchor`、页码、标签、实体、批注类型与颜色含义、作者日期、置信度与传播的 `flags`。
- `claim` 优先取批注评论（`claim_source=comment`），否则取已锚定引文或原始引文（`quote_only`），截断到 300 字符。
- 分类关键词检查顺序：`question`（问号、待确认、待验证、是否、为什么、怎么等）→ `caveat`（局限、不足、待核、疑点、risk 等）→ `method`（method、protocol、threshold、步骤、流程、阈值等）→ `reusable`（reusable、definition、复用、要点等）→ `finding`（finding、result、conclusion、结论、发现等）；都不命中为 `other`。
- `evidence_status`：锚点已核实为 `verified`；仅到页为 `page_level`；模糊候选为 `uncertain`；否则 `not_found`。只有 `verified` 的笔记才带可验证的 `evidence_anchor` 证据。
- 实体来自案例 `entities` 词表（支持 canonical/name 与 aliases/synonyms）、批注声明实体与文本匹配，大小写不敏感；标签原样保留。
- `structured_notes`/`provided_notes` 逐条回原文定位其引文或页码：找到则按锚点结果给证据状态并标 `provided_note`；找不到标 `not_found`、`provided_note`、`evidence_unverified`，同时生成冲突 `note_evidence_not_found`。

## 5. 版本组、副本与跨版本合并

- 版本组由 replaces/supersedes 方向、`alias_of`、`aliases`、编号后缀（v1、v2、版本 1 等）、文件名主干与内容哈希共同确定；组内按旧到新排序，`canonical_doc` 为最新的替代者，其余为 `older_version`。
- 内容哈希一致或副本命名的重复文件挂到原文档：内容相同为 `alias_copy`，否则 `duplicate`；重复文件不另立版本组，其批注归入原文档组。
- 跨版本批注合并只在同一版本组、来自不同文档、且双方锚点已核实并有引文时考虑，同文档批注不合并：
  - 归一化引文完全相同 → 合并；
  - 数字骨架相同但数值列表不同且相似度不低于 `value_drift_floor` → 不合并，写冲突 `value_changed_across_versions`（含新旧文档、批注、数值列表、相似度）；
  - 相似度不低于 `merge_similarity_threshold` → 合并。
- 合并组编号 `LA-<组序号2位>-<序号3位>`，规范批注取规范版本中的成员（没有则取最新版本成员）；组内所有笔记写入相同 `logical_id` 与完整 `annotation_ids`。旧版本独有且规范版本中无对应的批注标 `only_in_version`，同时列入 `version_specific`。

## 6. 关联规则

- 候选为笔记两两配对，跳过同一逻辑组内的对。信号：显式引用（`LA-xxx` 或 `A01` 形式的编号互指）、共享实体、共享标签（大小写不敏感）、共享词项与 Jaccard 系数。
- 接受条件按优先级：

| 条件 | 类型 | 权重 |
| --- | --- | --- |
| 显式引用 | `explicit_reference` | 1.0 |
| 共享实体 ≥ 2 | `shared_entities` | 0.6 + 0.1×实体数 + 0.1×Jaccard |
| 共享实体 ≥ 1 且共享标签 ≥ 1 | `shared_entity_tag` | 0.55 + 0.05×(实体数+标签数) + 0.1×Jaccard |
| 共享标签 ≥ 2 | `shared_tags` | 0.5 + 0.05×标签数 + 0.1×Jaccard |
| 无上述信号但 Jaccard ≥ 0.35 且共享词项 ≥ 3 | `lexical_overlap` | min(0.85, 0.3 + Jaccard) |

- 不满足则写入 `suppressed`（`type=weak_candidate`，`weight=0`），原因码：单个共享实体且无标签、词项不足为 `single_shared_entity`；仅 1 个共享标签且无共享实体且共享词项不超过 1 个为 `single_shared_tag`；有共享词项但未达词面阈值（包括只有 1 个共享标签但另有多个零散共享词，或共享了标签但词项数不足以接受）为 `low_lexical_overlap`；其余为 `single_shared_signal`。
- 每条关联保留 `basis`（共享实体、标签、词项前 8 个及总数、Jaccard、显式引用依据）；接受边排在抑制边之前，其余按笔记顺序稳定排序。

## 7. 索引、检索与结构化查询

- 索引方法 `field_weighted_tf_idf_lite`；字段权重：claim 2.0、evidence 1.0、tags 3.0、entities 2.5、doc_title 1.5、category 1.0；词项得分 = 权重×(1+ln(tf))×idf，idf = ln(1+(N-df+0.5)/(df+0.5))；只发布排序后的倒排表与统计，并给出 `postings_sha256`。
- 过滤键：`tags/tag`、`entities/entity`、`annotation_type/types/type`、`doc/doc_id/docs`、`category/categories`、`color/colors`、`date_from`、`date_to`、`page`、`doc_group/group`，可平铺或放在 `filters` 中。
- 意图：优先读显式 `intent`/`kind`（含 search、versions、permissions、colors、types、summary、recovery、artifacts、index 及常见别名）；否则按中英文线索词识别版本、权限、颜色、类型、恢复、产物、索引、总结；均无则按关键词 `search`。
- 关键词检索：中英文分词、去停用词与中文问句套话、实体别名扩展与类型同义词；按得分降序、同分按笔记顺序稳定排序；同一逻辑组的命中合并为一条，`hits[].annotation_ids` 升序；`limit`/`top_k` 限制在 1–50，默认 10。没有任何得分命中时返回 `status=not_found`、`answer=null`、`hits=[]`，并给出 `suggestions.did_you_mean` 与 `relaxed_match_count=0`，不硬凑答案。
- 结构化意图从 `versions/permissions/colors/types/summary/recovery/artifacts/index` 章节取 `answer` 与 `items`；没有对应内容时为 `not_found`。权限回答只列受限文档 ID 与元数据，不透露正文。

## 8. 操作与恢复

- 支持的操作（归一化并允许复数）：`ingest/extract/load`、`rebuild_index/index`、`search/query/find`、`recover/resume`、`verify_checksums/checksum`、`verify_index`、`verify`、`self_check`、`permissions`、`links`、`versions`、`notes`，实际执行并记录 `result`。
- 名称含 `delete remove purge drop erase destroy overwrite reset` 之一：跳过，状态 `skipped`，追加 `destructive_operation_skipped`。
- 名称含 `publish upload sync share email send post tweet external remote deploy submit export_web` 或不在支持列表：状态 `unsupported`，不改任何数据，追加 `unsupported_operation`。
- `search` 类型操作返回 `not_found` 时另写 `operation_search_not_found` 并附建议。
- `prior_state` 逐项核对：状态为完成类（completed/complete/done/finished/已完成/完成）→ `already_complete`；引用能解析到当前文档或批注 → `resumed`（文档记录产出批注/笔记，批注记录 `anchor_mode`）；解析不到 → `pending_unresolved` 并追加 `prior_state_unresolved`。

## 9. 阈值一览

| 配置键（`case.json.rules`） | 默认值 | 作用 |
| --- | --- | --- |
| `anchor_fuzzy_threshold` | 0.82 | 模糊匹配可接受下限 |
| `anchor_uncertain_floor` | 0.55 | 低置信候选下限 |
| `merge_similarity_threshold` | 0.97 | 跨版本批注合并下限 |
| `value_drift_floor` | 0.85 | 数值漂移冲突判定的相似度下限 |

固定阈值：颜色最近距离 ≤ 70；低 OCR 置信度 < 0.5；偏移差超过 2 字符报不一致；词面关联 Jaccard ≥ 0.35 且共享词 ≥ 3；分页/栏宽等几何判定按声明值。
