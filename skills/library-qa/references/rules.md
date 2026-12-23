# library-qa 判定规则

## 1. 资料扫描与分类

- 遍历：`os.walk` 不跟随符号链接，跳过隐藏文件/目录；资料库根下的 `metadata.json`/`manifest.json`/`index.json`/`library.json`/`inventory.json` 视为角色清单（提供元数据/别名/权限/条目），不计入文档清单。
- 根目录选择：case 中的库目录键按 `library_root`、`library_dir`、`library_path`、`library`、`materials_dir`/`materials_root`/`materials`/`materials_path`、`corpus_dir`/`corpus`、`files_dir`/`files_root`、`documents_dir`/`docs_dir`、`data_dir`、`input_dir`、`root_dir`/`root`/`workspace` 的固定优先级依次尝试（先到先得，大小写不敏感）；指向文件系统根或 case 目录严格祖先的目录被跳过并记 `library_key_skipped_not_library_root`。资料库根解析为 case 目录本身时，根下的 `case.json`、`task.md`、`expected.json`、`answers.json`、`schema.json` 自动跳过（`skip_rel`）。
- 文件类型 kind：markdown、text、csv/tsv、json、jsonl、html、xml、docx、xlsx、pptx、pdf、image、other。
- 元数据字段归一化：title、authors、year、date、version、status、doc_id/doc_group、alias_of、supersedes、superseded_by、tags、source、notes 等。优先级：清单条目 > 侧车 metadata.json > 文档内嵌（YAML front matter / `Key: value` 头部 / Office 属性）> 文件名。
- 权限：来自清单 `permissions`/`restricted` 或元数据 `restricted`/`readable=false`/`access=restricted` 等。受限文件只做 `stat`，**不读取字节内容**：`sha256=null`、`hash_status=skipped_permission`、`permission=restricted`、`authority=unavailable`，在 `library.gaps` 中记为 `permission_restricted`。
- 读取上限：可读非受限文件先 `stat`，大小超过 64MB（`MAX_READ_BYTES`）时不读字节：`text_status=too_large`、`hash_status=skipped_too_large`、`readable=false`，记为 `too_large` 缺口（问题/输出层映射为 `oversized_file`）。
- 路径重映射：清单/元数据/别名/权限给出的路径按「精确匹配 → 大小写不敏感 → 唯一后缀 → 唯一基名」顺序映射到磁盘实际文件，并记录 `entry_path_resolved_*`/`metadata_path_*`/`alias_path_*`/`alias_target_*`/`permission_path_*` 警告；无法唯一匹配则保持原样并记为 `missing_file` 缺口。

## 2. 重复文件与别名

- 可读且非空文件按 SHA-256 分组，多于一个成员时归并：代表文件（canonical）选择顺序为 文本可读优先 > 显式 active 优先 > 名称非副本优先 > 版本号高优先，平手按路径升序；其余成员 `duplicate_of=canonical`、`version_state=duplicate`，不参与检索。`duplicates` 记录 sha256/size/canonical/copies。
- 别名来自清单 `aliases` 映射或元数据 `alias_of`。若别名与目标哈希相同记为重复（`alias_hash_match`），否则 `alias_only`、`authority=alias`，不参与检索；目标若自身是副本会自动解析到 canonical。证据写入 `aliases[].evidence`。

## 3. 版本族与权威

- `doc_group`：元数据 `doc_id`/`doc_group` 归一化为 `id:<值>`，否则为 `stem:<基名>`（去掉版本/副本后缀，如 report-v2、report_v1.0、report(1) → report）。
- 版本号来自元数据 `version` 或文件名（v1、v2、version-1.0、rev2、final 等）。
- `version_state`：active（当前权威）、superseded（旧版）、draft、duplicate、alias、unavailable。
- 判定顺序：
  1. 元数据 `supersedes`/`superseded_by` 显式关系；
  2. 元数据 `status`（active/current/final 等为当前；superseded/archived/old/deprecated 等为旧版；draft 为草稿）；
  3. 行政备注（如 `Version 2.0 supersedes version 1.0`、`v1.0 被 v2.0 取代`、`report-v2 supersedes report-v1`）仅在无歧义且属于同一 doc_group 时生效；来源包括文档段落与 case 的 `version_notes`/`admin_notes`（输入项带 `source: version_notes`、`input_note: true`，结构项 `{newer, older, file, note}` 优先，否则解析关系句式；仅含版本语汇的备注记为 `informational`）；无文档组上下文的版本号关系仅在唯一匹配时采用；
  4. 否则同族中版本号最高的非副本文档为 active，其余为 superseded，并生成 `diffs`（段落级增删改及样例）。
- 历史意图：问题含 previous/prior/earlier/old/original/first version/superseded/archived/旧版/历史/上一版/之前/早期/原始版本 等时，仅在 superseded/draft 文档中检索，引用标记 `historical=true`，附 `historical_version_used`；若旧版已有新版取代再附 `newer_version_exists`。旧版不存在时回退当前版并记录 `no_historical_version_found`。
- 显式版本：问题含 `v1`、`version 2.0`、`ver 3` 等时按版本号过滤；无匹配则 `insufficient` + `version_not_found`。

## 4. 缺口（gaps）

| code | 触发条件 | 默认级别 |
|---|---|---|
| permission_restricted | 权限受限，内容未读 | high |
| missing_file | 清单列出但磁盘不存在 | high |
| scanned_no_text | PDF 无可抽取文字层（可能为扫描件） | medium；命中问题时 high |
| encrypted_pdf | PDF 含 /Encrypt | medium；命中问题时 high |
| empty_file | 文本为空 | medium |
| unreadable_file | 读取/解析失败或不支持格式 | medium |
| too_large | 文件超过 64MB 读取上限，未读内容（输出层映射为 oversized_file） | medium |

PDF 抽取顺序：系统 `pdftotext`（若可用）→ 同名 `.txt`/`.ocr.txt`/`.pdf.txt` → 内置流文本扫描（尽力而为，并提示需人工核对）。

## 5. 检索与回答

- 分词：小写化；英文/数字按 `[a-z0-9]+` 并做轻量词干（ies→y、ing/ed 去除、复数 s 去除、末尾 e 归一）；中文按二元组；停用词与提问套话（what/recorded/reported/current/first/value 等）权重乘 0.35。
- 打分：BM25（k1=2.2，b=0.75）；小节标题命中 ×1.5；标题/路径/标签等额外词命中按 0.35×0.7 计入；引号短语匹配 +3，整句原样出现 +4。
- 默认只检索权威（active）文档；副本、别名、受限、不可用文件不进入索引。
- 覆盖度：支持候选（分数 ≥ 0.5×最高分）匹配到的查询词权重之和 / 全部查询词权重；未登录词权重 = log(2+N)，套话词 0.35×。
- 判定：无候选、或 coverage < 0.5、或无强匹配词（df>0 且 idf≥0.8）→ `insufficient`；0.5 ≤ coverage < 0.75 → `partial`（附 `partial_coverage`）；否则 `answered`。
- 冲突检测（answered/partial 时）：取每个不同 doc_group 的最高分支持段落，抽取最佳句中的数值断言（数值 + 最近语境词/查询词作为键）与否定极性；不同文档同键数值不同，或高词重叠但极性相反 → `conflict`：双方 claim 标 `stance=conflicting`，附 `evidence_conflict`（含 key、双方 file/paragraph/value/unit/quote），不强行裁决。
- 引用：`quote` 为段落文本中按句子挑选的逐字子串；定位符包含 `paragraph`（从 1 开始）、可用的 `line_start`/`line_end`/`page`/`pointer`（JSON 指针）/`row`/`sheet`，以及 `char_start`/`char_end` 与 `match=exact_substring`；`sha256` 为文件字节哈希。
- 缺口联动：问题词与缺口文件（名称/标题/标签/备注）去掉提问套话后重合：≥2 个词，或单个非泛化词（不在 `GENERIC_GAP_TERMS`，如 file/data/report/version/field 等）且为稀有词（df=0 或 idf≥3.0）时记为强关联。`insufficient` 题：命中缺口按 high/medium 写入不确定项（并列入 `missing_evidence.related_gaps`），未命中的缺口以 low 级别列作未检索来源；`answered`/`partial`/`conflict` 题：只附加强关联缺口（permission_restricted/scanned_no_text/encrypted_pdf/missing_file 为 medium，其余 low），单个泛化词重合不产生缺口不确定项，避免“field/report”这类词造成噪声。
- 问题可用 `scope`（路径/glob/文档组/版本标签列表）限定文件，`top_k` 控制候选数量。
- 置信度：insufficient 0；conflict 0.25；其余 0.5+0.4×coverage（多文件引用 +0.05，历史版 ≤0.6，partial ≤0.45，上限 0.95）。

## 6. 不确定项代码

- 问题级：insufficient_evidence、partial_coverage、evidence_conflict、historical_version_used、newer_version_exists、no_historical_version_found、version_not_found、permission_restricted、scanned_no_text、encrypted_pdf、missing_file、empty_file、unreadable_file、scope_not_found、empty_library、question_processing_error。
- 运行级：contract_field_unfilled、operation_request_limited、empty_library、self_verify_failed、verify_unavailable、run_in_progress、input_error、skill_internal_error、scan_warning。
- 检索/空问题：empty_query（检索请求为空文本）、empty_question（空问题，问题级附 empty_query 与 insufficient_evidence）、no_search_hits（检索请求无命中）、historical_version_used、no_historical_version_found。
- 操作请求：不新增问题级代码；`performed`/`performed_staged` 不产生不确定项；`unsupported`（或无输出目录绑定时的 `planned_staged`）在 `operation_requests[]` 中标注并追加运行级 `operation_request_limited`（使状态为 `partial`）。
- 每项含 `code`/`level`（low|medium|high）/`message`，可选 `file`、`question_id`、`overlap_terms`、`missing_terms`、`conflicts`。

## 7. 输出卫生

- `result.json` 只写相对路径（资料库根记为 `.`），不写本机绝对路径、时间戳或随机数；同一输入重复运行应得到字节一致的结果。
- JSON 采用确定性紧凑可读格式（短标量与短容器与键同行，长容器逐键换行，键顺序固定，UTF-8 无 BOM），在保持 diff 可读的同时控制体积（样例 result.json 约 89KB；顶层按 case_id/status/summary/questions/citations/uncertainty 在前、library 在后排序，便于先读答案）。
- 受限文件的内容永不出现在 result.json、report.md、日志或引用中。
- 回答文本内联引用：`answered`/`partial`/`conflict` 的每个证据句后附 `[cNNN]`（可与多条引用并列 `[c001, c002]`），`verify` 对缺失标记给出 `answer_missing_citation_marker` 警告。

## 8. 边界情形确定性规则

- 空问题：`status=insufficient`，`confidence=0.0`，无 claim 与引用，`uncertainties` 含 `empty_query`（high）与 `insufficient_evidence`（high），`search_log.mode=empty_question`，`missing_evidence` 列出已登记但不可检索的缺口文档（最多 5 个）。
- 空检索请求：`search_results` 中该请求 `mode=empty_query`、`status=no_match`、`hit_count=0`，附 `empty_query` 不确定项。
- 无匹配：问题 `insufficient` 并在 `answer` 中写明缺失查询词、仍需核查的文档（`Documents that still need checking ...` / `仍需核查的文档…`）与低于阈值的弱候选段落；`missing_evidence` 给出同样信息的结构化版本。
- 多文档冲突：`conflict`，双方引用都保留并在 `claims[].stance=conflicting` 标注，`answer` 末尾附全部 `[cNNN]`，附 `evidence_conflict`。
- 超长文档：见 §1 读取上限，登记 `too_large`/`oversized_file` 缺口，不参与检索，问题涉及时按缺口联动给出不确定项。
- 操作请求：输出/只读类映射到已执行步骤记 `performed`（附 `artifact`）；变更类（delete/remove/purge/overwrite/move/rename/merge/dedupe/archive/copy/repair/modify 等）不改输入，在输出目录 `recovered_library/` 暂存副本上演练并记 `performed_staged`（`input_untouched=true`、`staged_copy`、`changes[]` 带 `sha256`：staged_delete/staged_rename/staged_move/staged_copy/staged_merge/staged_remove_duplicate/staged_repair_alias/staged_write_mapping/staged_queue_edit）；受限文件不进入暂存副本（记入 `staged_copy.skipped`）；目标按精确路径→唯一后缀/基名→语义名（duplicates/aliases/old_versions）解析，改名/移动/复制从 `new_name`/`to`/`destination`/`dir` 等参数取目标；无法推断具体改动时只准备暂存副本或写待人工确认队列，不虚构改动；无法识别记 `unsupported`。`compose_result` 未绑定输出目录时变更类记 `planned_staged`；输入资料库始终只读。
- 运行兜底：`run` 启动即写诚实占位（`status=partial`、`run_in_progress`、契约字段 null 占位），结束时覆盖；输入错误（缺失/非 JSON/非对象）写诚实兜底（能解析出 case 对象时为 `partial`，否则 `blocked`，不确定项 `input_error`）并返回 2；未预期异常写 `partial` 兜底（`skill_internal_error`）并返回 0（兜底写出成功时）。`verify` 内部异常转为结构化 `verify_internal_error`；`run` 遇此保留原状态并记 `verify_unavailable`（不降级），只有真实自查错误才降为 `partial` 并记 `self_verify_failed`。
- 检索体积上限：显式 `searches` 请求每个 `top_k` 上限 5；由问题派生的 `s-<qid>` 请求每个上限 3；`search_log.top_candidates` 最多 3 条且每条 `matched_terms` 最多 8 个。

## 9. 派生章节

- `summary`：问题状态计数、引用总数与逐字子串引用数、文件/可检索/权威/受限计数、重复/别名/版本族/行政备注/缺口/警告计数、文件类型分布。
- `metadata`：`fields[]`（每字段出现文件数与样例值）、`field_names[]`、`by_file{}`（title/authors/date/year/version/status/doc_group/source/doi/tags/type/permission）、`sources[]`、`admin_version_notes[]`。
- `permissions`：`policy=restricted_sources_are_never_read`、`restricted_files[]`、`unreadable_files[]`、`by_file{}`、`counts{}`。
- `index`：`query_mode`、`indexed_files[]`（含 sha256/authority/version_state/version/doc_group/paragraphs）、`excluded_files[]`（含 reason）、计数、词表规模、字段列表与阈值。
- `search_results`：`source`（search_requests | questions）、`requested`、`entries[]`、`counts{requests, with_hits, no_match, total_hits}`；每个命中均可用 `verify` 重新抽取核对。
- `recovery`：`actions[]`（deduplicate/redirect_alias/record_gap/record_failure/abstain/report_conflict/partial_answer_with_caveat/stage_requested_change/report_unfulfilled_request 等，状态 auto_recovered | recorded | staged | open）、`counts{actions, auto_recovered, recorded, staged, open, unresolved}`、`unresolved[]`（source_gap、alias_unresolved、version_ambiguity、insufficient_evidence、evidence_conflict 等）。
- `operation_requests`：每个请求的 `id`、`requested_action`、`target`、`params`、`source`、`mapped_step`、`status`（performed | performed_staged | planned_staged | unsupported）、`detail`；`performed` 附 `artifact`；`performed_staged` 附 `input_untouched`、`staged_root`、`staged_copy{files, total_bytes, skipped_count, skipped}`、`changes[]`（`change`、`path`/`from`/`to`、`sha256`，合并/映射类另有 `sources`/`entries`/`canonical`）。
- 输出目录侧文件（确定性，无绝对路径）：`report.md`、`inventory.json`（`case_id`+`library` 全量）、`catalog.json`（`metadata`+`permissions`）、`index.json`（`index` 摘要）、`answers.json`（`status`+`questions`+`citations`+`uncertainty`+`search_results`）、`recovery_plan.json`（`recovery`+`operation_requests`+`staged_copy` 汇总+请求步 `operations`）；暂存副本位于 `recovered_library/`，其 `_recovery/` 下可含 `alias_map.json`（去重/别名映射）与 `pending_edits.json`（待人工确认的改写队列）。
