# 规则表 · Library Ingest

本文件说明 `library_ingest.py` 的默认规则；`case.json` 的 `rules` 可覆盖目录模板与字段别名。

## 1. 目录模板与命名

- 默认模板 `{project}/{year}/{doc_type}/{filename}`。可用占位符：`project`、`year`、`doc_type`、`access`、`filename`、`title`、`version`。
- 目录组件只保留字母、数字、`-`、`_`（其余转 `_`，最长 60）；缺失值分别落到 `_unfiled` / `_undated` / `other` / `internal`。
- 文件名先规范化：NFKC、去除控制字符、空白与不安全符号转 `_`、ASCII 转小写、保留 Unicode 字母与数字、折叠重复分隔符、主干最长 100、扩展名小写且不超过 10 位字母数字。规范化结果与原名不同时写入 `change_log(action=rename)`。
- 规范化后目标路径相同但内容不同的文件：按 `(is_latest, version_index, file_id)` 保留第一个，其余在扩展名前加 `__<sha256前8位>`，记录 `conflicts(type=name_collision, status=resolved)` 与 `change_log(action=path_disambiguated)`。

## 2. 元数据与来源追溯

- 规范字段见 [field_dictionary.json](../assets/field_dictionary.json)。大小写、下划线、连字符、中文别名均归一（如 `Author/作者 → authors`，`Access/密级/权限 → access`，`Version/版本 → version`）。
- 来源与权重：`case.default` 0.3 < `filename_stem` 0.4 < `filename_pattern` 0.6 < `content_header` 0.78 < `case.doc_metadata` 0.82 < `front_matter` 0.86 < `case.record_field` = `extension_map` 0.9 < `sidecar` 0.96 < `case.metadata_table` 0.98 < `case.metadata` 1.0。同一字段取权重最高者；并列时按置信度、出现顺序稳定裁决。
- 每个入选字段在 `provenance` 记录 `{source, raw, confidence, field_key}`；`metadata_catalog.summary` 汇总每个字段的填充率与来源分布。
- 值归一：`authors`/`keywords` 拆分为列表；`year` 取 4 位年份；`date` 解析为 ISO（日/月/年精度）；`doc_type` 映射为 `data/document/pdf/image/code/archive/slides/other`；`access` 归一为 `public/internal/restricted`（`confidential`/`private`/`机密` 等归入 `restricted`）；`retention_class` 映射为 `long/standard/short`。
- `access` 缺失时默认 `internal`，来源记为 `default_policy`（不计入显式来源）。

## 3. 身份、重复与版本

- 内容身份：SHA-256。相同哈希的文件归入同一版本条目，选 `file_id` 最小者为 `primary_file`，其余计入 `alias_files`（别名），不重复存放；`duplicates` 按 `dup-<sha8>` 分组。
- 版本边：类型 `supersedes` / `alias` / `rename`，来源包括行政备注（中英文句式）、结构化备注、`aliases` 映射、条目字段 `supersedes/replaces/alias_of/copy_of/...`，以及库内行政备注类文本文件（文件名含 admin/version_notes/history/rename/alias/备注/版本说明等且为 txt/md/log/tsv）逐行解析出的关系；这些文件同时照常入库归档。
- 分组：显式组（`doc_group_id`、`series`、`document_id`）与相同哈希直接合并；中等证据要求去掉版本标记后的主名 `base_key` 相同，并且至少具备一项信号：文件名版本号/标记（v2、rev3、第2版、final、终稿、new、draft 等）、元数据 `version`、显式共同标题。仅有同名而无信号时各自成文档。
- 排序：对版本边做 Kahn 拓扑排序；可选集合按 `(rank, date, file_id)` 出堆。`rank`：final=1e9、new=1e6、数字版本=数值、revised=数值+0.25、无标记=0.5、old=-1、draft=-2。存在环时对剩余节点按同键回退并写入 `uncertainty`。
- 版本标签：取文件名版本号（`v2`）、`final`、或元数据 `version`，冲突时追加 `-2` 等后缀。
- 差异：相邻版本按文本行比较（`difflib.SequenceMatcher`），输出增删行数、相似度、大小变化与变更预览；二进制或超限内容只记大小变化。

## 4. 保留策略

- 类别与年限：`long` 10 年（`data` 缺省），`standard` 5 年（`document/pdf/image/code/archive/slides`），`short` 3 年（`other`）；复核周期 `long` 2 年，其余 1 年。
- 基准日：`metadata.date` → `metadata.year`（按当年 12 月 31 日）→ 文件 mtime。`retain_until = 基准日 + 年限`；`as_of` 晚于 `retain_until` 标 `expired`，否则 `active`。
- 无任何日期依据：`retain_until=null`、`status=undetermined`，写入 `warn` 级 `retention_date_undetermined`。

## 5. 源解析与冲突

- 查找顺序：清单路径相对 `case.json` 目录 → case 子目录 → `LIBRARY_INGEST_ROOTS`（或 `LIBRARY_INGEST_ROOT`）；绝对路径（不含 `..`）若存在即直接读取（`resolved_from=absolute_path`）；相对路径精确未命中时按 basename 在允许根目录内做有界搜索（深度 ≤6，条目预算 3000）。`../` 越界相对路径直接拒绝为 missing。
- 核对声明哈希（`sha256`/`sha1`/`md5`）：一致则 `declared_hash_verified=true`；不一致为 `hash_mismatch`，记 `conflicts(type=hash_mismatch, status=open)`、`skipped(status=quarantined)`，不归档。
- 其余状态：`missing`（记 `skipped(file_not_found)` 与 warn）、`permission_denied`、`unreadable`（均跳过并告警）。
- 未解析到版本链的文件仍会生成占位文档（`chain=[]`, `unresolved_members=[...]`），保留其元数据与保留期。

## 6. 查询、恢复与操作

- 查询类型：显式 `kind` 优先；否则按关键词推断——缺失/跳过/missing/skipped/failed → `skipped`；冲突/同名/conflict → `conflicts`；恢复/续传/recovery → `recovery`；版本/version/最新/替代 → `versions`；重复/副本/duplicate → `duplicates`；权限/access/confidential/restricted → `access`；归档/archive/manifest/checksum → `archive`；保留/过期/retention → `retention`；其余为全文检索。检索对 ASCII 词与中文二元组打分，直接点名文件有加分。
- 无命中：`status=not_found`，`matches=[]`，不补造内容。
- 先前进度 `state`：`complete` 且哈希一致 → `confirmed_existing`；`complete` 但哈希不同 → `content_changed`（保留现内容并告警）；`complete` 但源不可用 → `prior_complete_but_source_*`；`pending/in_progress/failed/...` 且现在通过校验 → `recovered_incomplete`；仍不可用 → `still_incomplete`；引用不匹配 → `unresolved_state_entry`。
- 先前进度里的中文状态（已完成/完成/已归档、待处理/进行中/失败/中断/上传中/部分完成等）与英文状态同等归一后处理。
- `operations` 支持：`ingest`、`index/rebuild_index`、`dedupe`、`versions`、`archive/verify_archive/checksum`、`search/query`、`recover/resume`；其他记 `status=unsupported` 并写入 `uncertainty`。

## 7. 状态判定

`failed`：无文件或全部不可用；`partial`：存在 warn 级不确定项、未解决冲突、非别名跳过项或未映射契约字段；`complete`：其余。任何情况下都不隐瞒缺口。
