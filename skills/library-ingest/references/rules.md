# 规则表 · Library Ingest

本文件说明 `library_ingest.py` 的默认规则；`case.json` 的 `rules` 可覆盖目录模板与字段别名。

## 1. 目录模板与命名

- 默认模板 `{project}/{year}/{doc_type}/{filename}`。可用占位符：`project`、`year`、`doc_type`、`access`、`filename`、`title`、`version`；占位符别名 `type/category→doc_type`、`access_scope/permission→access`、`name→filename`、`project_id/project_code→project`。
- 目录组件只保留字母、数字、`-`、`_`（其余转 `_`，最长 60）；缺失值分别落到 `_unfiled` / `_undated` / `other` / `internal`。
- 文件名先规范化：NFKC、去除控制字符、空白与不安全符号转 `_`、ASCII 转小写、保留 Unicode 字母与数字、折叠重复分隔符、主干最长 100、扩展名小写且不超过 10 位字母数字。规范化结果与原名不同时写入 `change_log(action=rename)`。
- 规范化后目标路径相同但内容不同的文件：按 `(is_latest, version_index, file_id)` 保留第一个，其余在扩展名前加 `__<sha256前8位>`，记录 `conflicts(type=name_collision, status=resolved)` 与 `change_log(action=path_disambiguated)`。

## 2. 元数据与来源追溯

- 规范字段见 [field_dictionary.json](../assets/field_dictionary.json)。大小写、下划线、连字符、中文别名均归一（如 `Author/作者 → authors`，`Access/密级/权限 → access`，`Version/版本 → version`）。
- 来源与权重：`case.default` 0.3 < `filename_stem` 0.4 < `filename_pattern` 0.6 < `content_header` 0.78 < `case.doc_metadata` 0.82 < `front_matter` 0.86 < `case.record_field` = `extension_map` 0.9 < `sidecar` 0.96 < `case.metadata_table` 0.98 < `case.metadata` 1.0。同一字段取权重最高者；并列时按置信度、出现顺序稳定裁决。
- 每个入选字段在 `provenance` 记录 `{source, raw, confidence, field_key}`；`metadata_catalog.summary` 汇总每个字段的填充率与来源分布。
- 元数据表每行可用单个 `file` 引用，也可用 `files: [id1, id2]` 这类列表把同一行字段套用到多个文件；引用列也接受中文名（`文件`/`文件名`/`路径`/`文档`/`编号`/`文件路径` 等），front matter 值两端引号与 `[a, b]` 列表写法会去掉外层符号。
- 值归一：`authors`/`keywords` 拆分为列表；`year` 取 4 位年份；`date` 解析为 ISO（日/月/年精度）；`doc_type` 映射为 `data/document/pdf/image/code/archive/slides/other`；`access` 归一为 `public/internal/restricted`（`confidential`/`private`/`机密` 等归入 `restricted`；否定写法 `不公开`/`非公开`/`不对外`/`not public`/`non-public` 优先判为 `restricted`，`内部公开` 判为 `internal`）；`retention_class` 映射为 `long/standard/short`，支持 `10 年`/`5年`/`3 years`/`24个月` 等写法（≥10 年或 ≥120 个月为 `long`，≥5 年或 ≥60 个月为 `standard`，其余为 `short`）以及 `长期/中期/短期` 与纯数字年数（`10`/`5`/`3` 等同理）。
- `access` 缺失时默认 `internal`，来源记为 `default_policy`（不计入显式来源）；`rules.access_default` 可改缺省权限（来源仍记 `default_policy`）。

## 3. 身份、重复与版本

- 内容身份：SHA-256。相同哈希的文件归入同一版本条目，选 `file_id` 最小者为 `primary_file`，其余计入 `alias_files`（别名），不重复存放；`duplicates` 按 `dup-<sha8>` 分组。
- 版本边：类型 `supersedes` / `alias` / `rename`，来源包括行政备注（中英文句式，含终稿/定稿/草稿/修订版/`更新了`/别名/箭头 `A -> B`、`A <- B`）、结构化备注、`aliases` 映射、条目字段 `supersedes/replaces/alias_of/copy_of/...`，以及库内行政备注类文本文件（文件名含 admin/version_notes/history/rename/alias/备注/版本说明等且为 txt/md/log/tsv）逐行解析出的关系；这些文件同时照常入库归档。备注与备注文件行会先按 `;；。`、句末 `. ! ?` 与换行拆成子句再解析，避免跨句误连；字典形式备注（`{"final.md": "replaces draft.md"}`）会把键名作为引用前置（`final.md: replaces draft.md`）。
- 分组：显式组（`doc_group_id`、`series`、`document_id`）与相同哈希直接合并；中等证据要求去掉版本标记后的主名 `base_key` 相同（长度 2 的纯中文主名如 `报告` 同样参与），并且至少具备一项信号：文件名版本号/标记（v2、rev3、第2版、第二版、版本三、final、终稿、new、draft 等）、元数据 `version`、显式共同标题。仅有同名而无信号时各自成文档。
- 排序：对版本边做 Kahn 拓扑排序；可选集合按 `(rank, date, file_id)` 出堆。`rank`：final=1e9、new=1e6、数字版本=数值、revised=数值+0.25、无标记=0.5、old=-1、draft=-2。存在环时对剩余节点按同键回退并写入 `uncertainty`。
- 版本标签：取文件名版本号（`v2`）、`final`、或元数据 `version`，冲突时追加 `-2` 等后缀。
- 差异：相邻版本按文本行比较（`difflib.SequenceMatcher`），输出增删行数、相似度、大小变化与变更预览；二进制或超限内容只记大小变化。

## 4. 保留策略

- 类别与年限：`long` 10 年（`data` 缺省），`standard` 5 年（`document/pdf/image/code/archive/slides`），`short` 3 年（`other`）；复核周期 `long` 2 年，其余 1 年。`rules.retention_policy` 可按 `doc_type`（或 `default`）覆盖默认类别，显式元数据 `retention_class` 仍优先。
- 基准日：`metadata.date` → `metadata.year`（按当年 12 月 31 日）→ 文件 mtime。`retain_until = 基准日 + 年限`；`as_of` 晚于 `retain_until` 标 `expired`，否则 `active`。
- 无任何日期依据：`retain_until=null`、`status=undetermined`，写入 `warn` 级 `retention_date_undetermined`。

## 5. 源解析与冲突

- 查找顺序：清单路径相对 `case.json` 目录 → case 子目录 → `LIBRARY_INGEST_ROOTS`（或 `LIBRARY_INGEST_ROOT`）；绝对路径（不含 `..`）若存在即直接读取（`resolved_from=absolute_path`）；相对路径精确未命中时按 basename 在允许根目录内做有界搜索（深度 ≤6，条目预算 3000）。`../` 越界相对路径直接拒绝为 missing。
- 核对声明哈希（`sha256`/`sha1`/`md5`）：一致则 `declared_hash_verified=true`；不一致为 `hash_mismatch`，记 `conflicts(type=hash_mismatch, status=open)`、`skipped(status=quarantined)`，不归档。
- 其余状态：`missing`（记 `skipped(file_not_found)` 与 warn）、`permission_denied`、`unreadable`（均跳过并告警）。
- 未解析到版本链的文件仍会生成占位文档（`chain=[]`, `unresolved_members=[...]`），保留其元数据与保留期。

## 6. 查询、恢复与操作

- 查询类型：显式 `kind` 优先（`integrity/verify/manifest→archive`、`expiry/lifecycle→retention`、`collision/clash/mismatch→conflicts`、`revision→versions`；无法识别的非英文 `kind` 退回按文本推断）；文本推断顺序——带检索意图（`检索/搜索/查找/search/find/关键词/提到/mention` 等）时先剥离引号内容与关键词后的载荷文本，剩余文本不含结构词 → `search`；否则 `无权限/权限不足/没有…权限/无法访问/无法读取/不能访问` 且未提权限范围 → `skipped`；版本/version/最新/替代/终稿/定稿/replac/revised → `versions`；重复/副本/duplicate/内容相同/完全一致/哈希相同 → `duplicates`；权限/密级/access/confidential/restricted/公开 → `access`；归档/archive/manifest/checksum/校验 → `archive`；保留/过期/retention → `retention`；恢复/续传/上次进度/checkpoint/recovery → `recovery`；冲突/同名/内容不同/哈希不匹配/conflict/mismatch → `conflicts`；缺失/跳过/missing/skipped/failed → `skipped`；清单类问法（`有哪些文件？`、`列出所有文件`、`list all files`）→ `inventory`；其余为全文检索。访问类查询可按 `公开/public`、`内部/internal`、`机密/受限/restricted` 过滤，`不公开/非公开/不对外/未公开/不可公开/禁止公开/不是公开/不开放` 按受限处理、`内部公开` 按内部处理；`哪些文件缺失…` 这类问法只列非别名的异常跳过项（`details.rows`），另记 `details.alias_suppressed`，不把别名去重说成缺失。
- 内容匹配只用于检索类查询：对标题、元数据、文件名、路径以及文本类文件（md/txt/csv/json/py 等，至多取前 10000 字符，权重 0.5，低于标题/元数据/文件名/路径；二进制与别名副本不读入）内容打分，ASCII 词与中文二元组匹配，直接点名文件有加分；结构类查询（重复/版本/权限/归档/保留/恢复等）的 `matches` 只按标题、元数据、文件名与路径打分，`index.json` 词项仍覆盖文本类文件内容。
- 无命中：`status=not_found`，`matches=[]`，不补造内容。
- 先前进度可位于 `state/prior_state/previous_state/prior_progress/recovery/checkpoint/index` 等多个小节（同时存在时按此优先级合并，`index` 等元信息字典里的 `path/schema/generated` 不会被误当状态）：支持条目列表、`ref: status` 或 `ref status` 字符串、`{文件: 状态}` 映射、`{文件: {status, sha256}}`、`{files: {文件: 状态}}`、`{completed: [...], pending: [...]}`（字典条目缺 `status` 时按所在小节补状态）等形式；只有像状态值的字符串才会成为状态条目（含 `partially_uploaded`、`已修复`、`已索引` 等）。
- 先前进度 `state`：`complete` 且哈希一致 → `confirmed_existing`；`complete` 但哈希不同 → `content_changed`（保留现内容并告警）；`complete` 但源不可用 → `prior_complete_but_source_*`；`pending/in_progress/failed/...` 且现在通过校验 → `recovered_incomplete`；仍不可用 → `still_incomplete`；引用不匹配 → `unresolved_state_entry`。
- 先前进度里的中文状态（已完成/完成/已归档、待处理/进行中/失败/中断/上传中/部分完成等）与英文状态同等归一后处理。
- `operations` 常见别名均支持：`ingest/import/ingest_files/ingest_library`、`index/rebuild_index/repair_index/update_index/verify_index`、`dedupe/find_duplicates/detect_duplicates`、`versions/version_chain/link_versions`、`archive/verify_archive/verify/verify_checksums/verify_manifest/checksum/integrity`、`search/query/search_documents/run_search`、`recover/resume/recover_incomplete/recover_state/retry`；也接受 `{操作名: 参数}` 映射与中文操作词（入库/修复索引/校验归档/恢复/去重/版本/检索/查询等）；其他记 `status=unsupported` 并写入 `uncertainty`。

## 7. 状态判定

`failed`：无文件或全部不可用；`partial`：存在 warn 级不确定项、未解决冲突、非别名跳过项或未映射契约字段；`complete`：其余。任何情况下都不隐瞒缺口。
