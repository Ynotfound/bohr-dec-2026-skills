# library-qa 判定规则

## 1. 资料扫描与分类

- 遍历：`os.walk` 不跟随符号链接，跳过隐藏文件/目录；资料库根下的 `metadata.json`/`manifest.json`/`index.json`/`library.json`/`inventory.json` 视为角色清单（提供元数据/别名/权限/条目），不计入文档清单。
- 文件类型 kind：markdown、text、csv/tsv、json、jsonl、html、xml、docx、xlsx、pptx、pdf、image、other。
- 元数据字段归一化：title、authors、year、date、version、status、doc_id/doc_group、alias_of、supersedes、superseded_by、tags、source、notes 等。优先级：清单条目 > 侧车 metadata.json > 文档内嵌（YAML front matter / `Key: value` 头部 / Office 属性）> 文件名。
- 权限：来自清单 `permissions`/`restricted` 或元数据 `restricted`/`readable=false`/`access=restricted` 等。受限文件只做 `stat`，**不读取字节内容**：`sha256=null`、`hash_status=skipped_permission`、`permission=restricted`、`authority=unavailable`，在 `library.gaps` 中记为 `permission_restricted`。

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
  3. 行政备注（文档内或清单/侧车的 `version_notes`/`admin_version_notes`，如 `Version 2.0 supersedes version 1.0`、`新版取代旧版`）仅在无歧义且属于同一 doc_group 时生效，并记录在 `library.admin_version_notes`；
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

PDF 抽取顺序：系统 `pdftotext`（若可用）→ 同名 `.txt`/`.ocr.txt`/`.pdf.txt` → 内置流文本扫描（尽力而为，并提示需人工核对）。

## 5. 检索与回答

- 分词：小写化；英文/数字按 `[a-z0-9]+` 并做轻量词干（ies→y、ing/ed 去除、复数 s 去除、末尾 e 归一）；中文按二元组；停用词与提问套话（what/recorded/reported/current/first/value 等）权重乘 0.35。
- 打分：BM25（k1=2.2，b=0.75）；小节标题命中 ×1.5；标题/路径/标签等额外词命中按 0.35×0.7 计入；引号短语匹配 +3，整句原样出现 +4。
- 默认只检索权威（active）文档；副本、别名、受限、不可用文件不进入索引。
- 覆盖度：支持候选（分数 ≥ 0.5×最高分）匹配到的查询词权重之和 / 全部查询词权重；未登录词权重 = log(2+N)，套话词 0.35×。
- 判定：无候选、或 coverage < 0.5、或无强匹配词（df>0 且 idf≥0.8）→ `insufficient`；0.5 ≤ coverage < 0.75 → `partial`（附 `partial_coverage`）；否则 `answered`。
- 冲突检测（answered/partial 时）：取每个不同 doc_group 的最高分支持段落，抽取最佳句中的数值断言（数值 + 最近语境词/查询词作为键）与否定极性；不同文档同键数值不同，或高词重叠但极性相反 → `conflict`：双方 claim 标 `stance=conflicting`，附 `evidence_conflict`（含 key、双方 file/paragraph/value/unit/quote），不强行裁决。
- 引用：`quote` 为段落文本中按句子挑选的逐字子串；定位符包含 `paragraph`（从 1 开始）、可用的 `line_start`/`line_end`/`page`/`pointer`（JSON 指针）/`row`/`sheet`，以及 `char_start`/`char_end` 与 `match=exact_substring`；`sha256` 为文件字节哈希。
- 缺口联动：问题词与缺口文件（名称/标题/标签/备注）重合，且重合 ≥2 个词或含稀有词（df=0 或 idf≥2.5）时，把该缺口按 high/medium 写入问题不确定项；`insufficient` 时未命中的缺口以 low 级别列作未检索来源。
- 问题可用 `scope`（路径/glob/文档组/版本标签列表）限定文件，`top_k` 控制候选数量。
- 置信度：insufficient 0；conflict 0.25；其余 0.5+0.4×coverage（多文件引用 +0.05，历史版 ≤0.6，partial ≤0.45，上限 0.95）。

## 6. 不确定项代码

- 问题级：insufficient_evidence、partial_coverage、evidence_conflict、historical_version_used、newer_version_exists、no_historical_version_found、version_not_found、permission_restricted、scanned_no_text、encrypted_pdf、missing_file、empty_file、unreadable_file、scope_not_found、empty_library、question_processing_error。
- 运行级：contract_field_unfilled、operation_request_limited、self_verify_failed、verify_unavailable、scan_warning、run_in_progress、input_error、skill_internal_error。
- 每项含 `code`/`level`（low|medium|high）/`message`，可选 `file`、`question_id`、`overlap_terms`、`missing_terms`、`conflicts`。

## 7. 输出卫生

- `result.json` 只写相对路径（资料库根记为 `.`），不写本机绝对路径、时间戳或随机数；同一输入重复运行应得到字节一致的结果。
- 受限文件的内容永不出现在 result.json、report.md、日志或引用中。

## 8. 要求的操作（operation_requests）

- 每条请求给出 `id`、`requested_action`、`target`、`status`、`detail`、`input_untouched` 等；输入资料库始终保持只读。
- `performed`：只读/索引类请求（build_index、index、search、report 等）映射为确定性管线步骤记录。
- `performed_staged`：修改类请求（delete/rename/move/merge/archive/copy/repair/modify/dedupe 等）在输出目录的 `recovered_library/` 暂存副本上演练，副本只包含可读且非受限文件；每项变更记录路径与前后 SHA-256，别名映射与待处理编辑写入 `_recovery/alias_map.json` 与 `_recovery/pending_edits.json`。
- `planned_staged`/`unsupported`：无法分类或超出容量/安全限制的请求如实记录，并把运行状态降为 `partial`（`operation_request_limited`）。
- 运行日志新增 `run_log.requested_operations` 摘要；附加清单 `inventory.json`、`catalog.json`、`index.json`、`answers.json`、`recovery_plan.json` 写入输出目录。
