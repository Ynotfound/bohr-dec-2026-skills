# 输出契约 · Library Ingest

`run --out DIR` 写入以下文件：`result.json`（主交付）、`manifest.json`、`checksums.sha256`、`archive.tar`、`organized/`（入库副本）、`index.json`。全部为 UTF-8 文本，tar 为二进制归档。

## 1. result.json 顶层键

`schema`、`case_id`、`status`、`as_of`、`summary`、`inventory`、`directory_tree`、`metadata_catalog`、`versions`、`duplicates`、`permissions`、`retention`、`archive`、`query_results`、`operations`、`operation_log`、`change_log`、`skipped`、`conflicts`、`recovery`、`sources`、`uncertainty`、`search_index`、`contract`，以及与 `output_contract` 同名的契约字段（见第 3 节）。

## 2. 主要段落字段

- `summary`：计数与配置——`input_files`、`verified`、`aliases`、`stored_files`、`missing`、`hash_mismatch`、`permission_denied`、`unreadable`、`documents`、`versioned_documents`、`versions_total`、`version_links`、`duplicate_groups`、`aliases_deduplicated`、`collisions`、`conflicts_total`、`conflicts_open`、`skipped`、`skipped_non_alias`、`metadata_entries`、`metadata_fields`、`metadata_fields_total`、`metadata_fields_with_explicit_provenance`、`queries`、`queries_answered`、`queries_not_found`、`operations`、`operations_unsupported`、`recovery_actions`、`recovered_incomplete`、`confirmed_existing`、`still_incomplete`、`archive_entries`、`archive_total_bytes`、`warnings`、`uncertainty_entries`、`name_changes`、`as_of`、`directory_template`、`contract_fields_required/mapped/missing`。
- `inventory[]`：`file_id`、`source_index`、`source_id`、`source_path`、`original_name`、`normalized_name`、`doc_id`、`status`（`verified`/`alias`/`missing`/`hash_mismatch`/`permission_denied`/`unreadable`）、`status_reason`、`sha256`、`size_bytes`、`declared_hash`、`declared_hash_algo`、`declared_hash_verified`、`source_kind`（`disk`/`inline`/`none`）、`resolved_from`、`alias_of`、`version_index`、`version_label`、`is_latest`、`stored`、`archive_path`、`intended_path`、`store_reason`、`doc_type`、`project`、`year`、`access_scope`、`on_disk_mode`、`mtime`。
- `directory_tree`：`template`、`directories`、`files[]`、`tree_lines`（ASCII 树）。
- `metadata_catalog`：`entries[]`（`file_id`、`doc_id`、`title`、`doc_type`、`status`、`fields`、`provenance`、`provenance_sources`、`missing_fields`、`completeness`）、`summary`（每字段 `filled`/`files`/`rate`/`sources`）、`field_count`、`fields_total`、`fields_with_explicit_provenance`。
- `versions[]`（文档）：`doc_id`、`title`、`members`、`version_count`、`alias_count`、`chain[]`（`version_index`、`version_label`、`primary_file`、`file_ids`、`alias_files`、`sha256`、`size_bytes`、`supersedes`、`superseded_by`、`is_latest`、`diff_from_previous`、`evidence`）、`unresolved_members`、`link_evidence`、`base_keys`、`version_labels`、`latest_file`。
- `duplicates[]`：`group_id`（`dup-<sha8>`）、`doc_id`、`sha256`、`size_bytes`、`primary_file`、`primary_name`、`alias_files`、`alias_names`、`version_index`、`reason`（`identical_sha256`）。
- `permissions[]`：`doc_id`、`file_id`、`archive_path`、`stored`、`access_scope`、`access_source`、`retain_until`、`status`。
- `retention[]`：`doc_id`、`title`、`doc_type`、`retention_class`、`retention_years`、`review_every_years`、`basis_date`、`basis_source`、`retain_until`、`review_after`、`expired`、`status`（`active`/`expired`/`undetermined`）、`access_scope`、`access_basis`。
- `archive`：`schema`、`manifest_file`、`checksums_file`、`archive_file`、`organized_dir`、`entries_count`、`total_bytes`、`manifest_sha256`、`checksums_sha256`、`tar_sha256`、`tar_size_bytes`、`entries[]`（`archive_path`、`file_id`、`doc_id`、`version_index`、`version_label`、`is_latest`、`sha256`、`size_bytes`、`doc_type`、`project`、`year`、`access_scope`、`retention_until`、`original_name`）、`materialized_count`、`materialization_skipped`、`notes`。
- `query_results[]`：`query_id`、`query`、`kind`（`duplicates`/`versions`/`access`/`archive`/`retention`/`skipped`/`conflicts`/`recovery`/`inventory`/`search`）、`status`（`answered`/`not_found`）、`answer`、`matches`、`details`。`details` 随类型不同：`access` 含 `filter`（`restricted`/`public`/`internal`/`all`）与 `rows`；`inventory` 含 `total`/`stored`/`rows`（`file_id`/`source_path`/`status`/`archive_path`/`sha256`/`size_bytes`）；`skipped` 含 `total`/`shown`/`alias_suppressed`/`rows`（询问缺失或无法读取时只列非别名异常项）；`conflicts`、`recovery` 含 `total`/`rows`；`search` 含 `searched_docs` 与 `tokens`（`matches` 匹配字段可含 `content`，即文本类文件内容，权重 0.5 且仅检索类查询启用；结构类查询只按标题/元数据/文件名/路径打分）。
- `operations[]`：`index`、`op`、`args`、`status`（`ok`/`skipped`/`failed`/`unsupported`）、`detail`，归档校验类附带 `checks`。
- `operation_log[]` 与 `change_log[]`：带连续 `seq` 的步骤/变更（`rename`、`path_disambiguated`、`alias_deduplicated`、`version_linked`、`archived` 等）。
- `skipped[]`：`file_id`、`source_path`、`reason`（`alias_of_primary`/`hash_mismatch`/`file_not_found`/`permission_denied`/`unreadable`）、`status`、`detail`、`recovery`。
- `conflicts[]`：`type`（`name_collision`/`hash_mismatch`）、`status`（`resolved`/`open`）、相关 `file_ids`、`target_path`、`resolution`、`detail`、`recovery`。
- `recovery[]`：`ref`、`file_id`、`previous_state`、`action`、`current_state`、`detail`。
- `sources[]`：`file_id`、`source_path`、`source_kind`、`resolved_from`、`abs_path`、`bytes_known`、`sha256`、`size_bytes`、声明哈希字段、`status`、`on_disk_mode`、`mtime`。
- `uncertainty[]`：`code`、`scope`、`detail`、`severity`（`info`/`warn`）。
- `search_index`：`file`、`doc_count`、`term_count`、`sha256`。
- `contract`：`fields`、`mapping`（契约字段 → 规范键或 null）、`missing`、`source`。

## 3. 契约字段回填

1. 显式映射：`--map-field 名字=canonical` 或 `rules.field_aliases`。
2. 规范名/别名表：如 `files→inventory`、`queries→query_results`、`metadata→metadata_catalog`、`ops→operations`、`changes→change_log`、`evidence→sources`、`limitations→uncertainty`。
3. 关键词回退（英文子串，或字段名含中文时按中文关键词）：`metadata`→`metadata_catalog`；`version`→`versions`；`duplicate/alias/dedup`→`duplicates`；`archive/checksum/manifest`→`archive`；`retention/expire/lifecycle`→`retention`；`query/question/answer/search`→`query_results`；`permission/access`→`permissions`；`skip/unprocessed/exclud`→`skipped`；`conflict/collision`→`conflicts`；`recover/resume`→`recovery`；`sourc/evidence/provenance`→`sources`；`uncertain/limitation/unresolved`→`uncertainty`；`summary/stat/count/metric`→`summary`；`director/tree/folder`→`directory_tree`；`inventor/file/catalog/list`→`inventory`；`log/operation/action`→`operations`；`status`→`status`；`case`→`case_id`。

中文关键词示例：`文件清单→inventory`、`版本链/版本关系→versions`、`重复组→duplicates`、`权限表→permissions`、`归档清单→archive`、`保留期→retention`、`查询结果→query_results`、`操作记录→operations`、`变更记录→change_log`、`跳过/缺失→skipped`、`冲突→conflicts`、`恢复→recovery`、`来源/证据→sources`、`不确定→uncertainty`、`摘要/统计→summary`、`目录树→directory_tree`、`元数据清单→metadata_catalog`、`状态→status`。英文另有 `document_inventory`、`folder_layout`、`version_chain`、`access_scope`、`archive_entries`、`retention_classes`、`operation_records`、`change_history`、`recovery_log` 等别名。

映射成功时 `result[原字段名]` 与规范键同值并在 `contract.mapping` 记录；失败时置 `null`、加入 `contract.missing`、追加 warn 级 `contract_field_unmapped`，`status` 降为 `partial`。

## 4. 归档产物

- `manifest.json`：`{schema, case_id, as_of, template, entries[...]}`；`manifest_sha256` 为规范 JSON（键排序、紧凑分隔符）的 SHA-256。
- `checksums.sha256`：每行 `<sha256>  <archive_path>`，按 `archive_path` 排序；`checksums_sha256` 为该文件字节哈希。
- `archive.tar`：PAX 格式，成员顺序同 entries，`mtime=0`、`uid/gid=0`、`mode=0644`、`uname/gname` 为空；`tar_sha256` 为文件字节哈希。
- `organized/<archive_path>`：仅存放通过校验且非别名的文件。
- `index.json`：`{schema, doc_count, term_count, terms{term: [doc_id]}}`；terms 覆盖标题、元数据、文件名/路径与文本类文件内容（至多前 10000 字符，不含别名副本）。

## 5. verify 核对项

`schema`/`case_id`/`status` 合法；必需段落存在（异常中止时 `run` 仍写出 `status=failed` 的最小 `result.json`，含 `error` 与 `pipeline_exception` 不确定项）；`manifest.json` 存在且哈希与条目一致；`checksums.sha256` 格式与哈希一致；`organized/` 副本哈希一致；`archive.tar` 哈希与成员列表一致；`inventory` 的 `file_id` 唯一且数量等于 `summary.input_files`；`stored` 文件与 `archive.entries` 一一对应；`change_log.seq` 连续；所有契约字段存在于顶层。
