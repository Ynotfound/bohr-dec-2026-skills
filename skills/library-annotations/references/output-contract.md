# 输出契约、字段结构与复核

## 1. 运行约定

- 入口：`python3 -B /skills/weekly-skill/scripts/library_annotations.py`（零参数默认读 `/input/case.json`、写 `/app/output/result.json` 与产物）；也可显式 `<command>`（`inspect/run/verify/demo/baseline`），直接传案例路径按 `run` 处理，默认输出目录 `/app/output`，中间文件放 `/app/work`，不写 Skill 安装目录。`inspect`、`run`、`verify` 支持 `--text-dir DIR`（别名 `--ocr-dir`）指定 OCR 旁车文本目录。
- 输入：`/input/case.json`、`/input/task.md` 与材料捆绑清单 `/input/environment/resources.yaml`（兼容 `case.json` 同目录 `environment/resources.yaml`/`resources.yaml`，相对该清单目录解析）；输出：`/app/output/result.json` 及同目录 `report.md`、`index.json`、`manifest.json`、`checksums.sha256`。`demo` 额外写 `demo_report.json`；`baseline` 写 `baseline_result.json`。
- 退出码：0 成功且自查通过；1 已写出结果但自查失败、管线内部异常（写 `internal_error_fallback` 回退结果）或 `verify` 失败；2 参数或输入错误（`case.json` 不可读/损坏时仍写 `case_load_error` 回退结果），stderr 给出可读诊断且不输出 traceback。任何异常都保证落盘合法 `result.json`（`self_check.fallback=true`）。
- 全部输出为 UTF-8、无 BOM、换行 `\n`、稳定排序；同一输入重复运行应逐字节一致。

## 2. 顶层结构（`schema: library-annotations/result/1`）

| 字段 | 内容 |
| --- | --- |
| `case_id` | 原案例标识；缺失时为 `unknown-case` |
| `schema` / `extractor` / `text_encoding` | 结果模式、抽取器版本（`library-annotations/1.0.0`）、编码 |
| `status` | `complete`（无不确定性、无冲突且有文档）、`partial`（有不确定性或冲突）、`failed`（无可读文档） |
| `summary` | 计数与状态汇总，必须与明细一致；含 `input_file_count`、`unlisted_input_file_count`、`hash_mismatch_count`、`unreadable_document_count`、`unanchored_annotation_count`、`ocr_corrected_count` 等 |
| `documents`（别名 `inventory`） | 文档清单与元数据 |
| `directory_tree` | 由文档路径生成的目录树（目录在前、文件在后，按名排序） |
| `metadata_catalog` | 元数据行清单：`fields`、`row_count`、`rows`、`by_document` |
| `versions` / `duplicates` | 版本组、副本与独立文档 |
| `annotations` | 公开批注及锚点 |
| `notes` | 全部笔记（批注生成、预置笔记合并后的逻辑信息） |
| `merged_annotations` / `version_specific` | 跨版本合并的逻辑组、仅存在于旧版本的批注 |
| `links` / `link_summary` | 关联明细与统计（含抑制原因） |
| `colors` / `types` | 调色板与未知颜色、类型分类与未知原始类型 |
| `index`（别名 `search_index`） | 索引摘要（方法、字段权重、词表与计数、`postings_sha256`） |
| `query_results`（别名 `queries`） | 每个问题的回答、命中或条目、依据与建议 |
| `operations` | 操作执行记录；被跳过的破坏性操作另见 `skipped` |
| `recovery` | `prior_state` 续跑核对结果 |
| `change_log` | 10 步变更摘要（抽取、版本、锚点、笔记、关联、查询、操作、恢复、产物、自查） |
| `skipped` | 未处理项及原因（缺内容、受限、破坏性操作等） |
| `conflicts` | 冲突记录 |
| `permissions` | 受限与可查询文档清单及策略 |
| `artifacts`（别名 `archive`） | 产物清单、文件字节数与哈希、清单与校验文件哈希 |
| `uncertainty` | 不确定性条目（`code`、`severity` 及上下文字段） |
| `sources` | 文档来源与哈希、抽取器与版本、输入声明（`inputs`，含 `text_dir_declared` 与 `resources`：`path`、`declared`、`file_count`）与输入文件清点（`input_files[]`：`path`、`bytes`、`sha256`、`role`（`case_file`/`task_brief`/`resource_manifest`/`document`/`other`/`unreadable`）、`referenced`） |
| `warnings` | 抽取与版本解析警告 |
| `contract` | 声明的契约字段、映射表与未映射字段 |
| `self_check` | 自查结果：`ok`、`passed`、`failed`、`failed_checks`、`artifact_files`；回退结果另含 `fallback: true` |

`index.json`、`report.md`、`manifest.json`、`checksums.sha256` 为独立产物；`report.md` 为人读摘要（状态、摘要计数、文档表、批注表、笔记表、关联、问答、操作、恢复、冲突、不确定项、跳过项与产物哈希），`artifacts.report_file` 为 `report.md`；`checksums.sha256` 以 `sha256  path` 两空格格式列出 `index.json`、`manifest.json` 与 `report.md`，`manifest.json` 列出 `index.json` 与 `report.md` 的字节数与哈希，`summary.artifact_count` 与 `self_check.artifact_files` 与清单文件数一致；`result.json` 在自查后写出，不列入自身清单。

## 3. 主要子结构

**文档 `documents[]`**：`id`、`path`、`name`、`title`、`doc_type`、`content_origin`（`inline_pages`/`inline_content`/`disk`/`disk_docx`/`disk_xlsx`/`disk_pptx`/`disk_pdf_best_effort`/`inline_ocr`/`ocr_sidecar`/`disk_binary`/`unreadable`/`missing` 等）、`content_available`、`page_count`、`sha256`、`declared_sha256`、`hash_status`（仅 `match`/`mismatch`/`not_declared`/`unverifiable`）、`version`、`version_label`、`doc_group`、`access`、`restricted`、`alias_of`、`metadata`、`metadata_sources`、`flags`（如 `docx_text_extracted`、`xlsx_text_extracted`、`pptx_text_extracted`、`from_resources_yaml`、`pdf_best_effort_text`、`pdf_backend_*`（如 `pdf_backend_pypdf`/`pdf_backend_fitz`/`pdf_backend_stdlib_streams`）、`pdf_native_annotations_extracted`、`utf16_decoded`、`inline_ocr_text`、`ocr_sidecar_text`、`missing_file`、`hash_mismatch`、`path_resolved_by_basename`）。

**批注 `annotations[]`**：

- 身份与分类：`id`、`doc_id`、`doc_ref`、`doc_status`、`type_raw`、`annotation_type`、`type_status`（`mapped`/`inferred`/`unknown`/`missing`）、`color_raw`、`color_name`、`color_hex`、`color_known`、`color_meaning`、`meaning_source`、`tags`、`entities`、`declared_entities`、`declared_category`、`author`、`date`、`ocr_confidence`、`version_label`、`source_url`、`origin`、`index`、`flags`（如 `generated_annotation_id`、`duplicate_doc_annotation`、`only_in_version`、`unknown_color`、`type_inferred`）。PDF 原生批注缺少 ID 时自动编号并标 `generated_annotation_id`。
- 引文与定位：`quote_raw`、`comment`、`resolved_quote`、`page`、`page_claim`、`page_basis`、`page_corrected`、`match_mode`、`confidence`、`verified`、`char_start`、`char_end`、`line`、`column`、`block`、`block_column`、`offset_claim`、`bbox`、`anchor_sha256`。
- `anchor` 子对象：`page`、`page_claimed`、`page_basis`、`page_corrected`、`block`、`block_id`、`block_column`、`char_start`、`char_end`、`line`、`column`、`resolved_quote`、`match_mode`、`confidence`、`verified`、`anchor_reason`、`selection`、`occurrences`、`similarity`、`anchor_sha256`。

**笔记 `notes[]`**：`id`、`annotation_id`、`annotation_ids`、`logical_id`、`logical_members`、`doc_id`、`doc_group`、`category`、`claim`、`comment`、`claim_source`、`evidence_quote`、`evidence_status`（`verified`/`page_level`/`uncertain`/`not_found`）、`evidence_anchor`（`page`、`char_start`、`char_end`、`anchor_sha256`、`match_mode`）、`page`、`tags`、`entities`、`annotation_type`、`color_name`、`color_meaning`、`author`、`date`、`doc_year`、`doc_authors`、`doc_title`、`source_url`、`confidence`、`flags`（预置笔记含 `provided_note`，推断文档时含 `doc_inferred`，证据不成立时含 `evidence_unverified`）。

**合并 `merged_annotations[]`**：`logical_id`、`group_id`、`quote_key`、`canonical_annotation`、`canonical_note`、`annotation_ids`、`note_ids`、`members`（批注、文档、版本、页、匹配方式、与规范项相似度）、`conflict`。

**关联 `links[]`**：`id`、`source`、`target`（笔记 ID）、`source_annotation`、`target_annotation`、`type`、`status`（`accepted`/`suppressed`）、`weight`、`reason`、`basis`（共享实体、标签、词项与总数、Jaccard、显式引用）。`link_summary` 含 `total`、`accepted`、`suppressed`、`accepted_by_type`。

**版本 `versions`**：`policy`、`groups[]`（`group_id`、`canonical_doc`、`canonical_path`、`versions[]`：`doc_id/path/name/version_label/position/role/sha256/page_count/annotation_ids`、`duplicates[]`：`doc_id/path/duplicate_of/reason/sha256/identical_content/role/annotation_ids`、`evidence`、`order_basis`）、`standalone_documents`、`group_count`、`multi_version_group_count`、`duplicate_count`、`warnings`。

**颜色与类型**：`colors` 含 `legend_from_case`、`palette[]`（颜色、十六进制、含义、来源、计数与批注 ID）、`unknown_colors[]`、`unknown_color_count`、`defined_color_count`；`types` 含 `taxonomy[]`（类型、计数、批注 ID、图例含义、状态分布）、`unknown_type_raw`、`legend_types`、`mapped_count`、`unknown_count`、`missing_count`。

**查询 `query_results[]`**：公共字段 `query_id`、`query`、`intent`、`intent_source`（`explicit`/`explicit_default`/`filters`/`text_cues`/`search_marker`/`default`/`fallback_search`）、`alternate_intents`、`limit`、`filters`（含实际生效的 `authors`、`years`、`dates`、`date_from`、`date_to`、`page_from`、`page_to` 与 `sort`/`order`）、`status`、`answer`、`hits`、`suggestions`、`recall_notes`。`suggestions` 含 `did_you_mean`、`too_strict_filters`、`relaxed_match_count`、`relaxed_top`，检索意图被覆盖且无结果时另含 `intent_alternatives`。关键词检索另含 `terms`、`matched_entities`、`inferred_categories`、`sort`（`by`、`order`），命中项含 `note_id`、`annotation_id`、`annotation_ids`、`note_ids`、`logical_id`、`doc_id`、`doc_group`、`category`、`score`、`matched_terms`、`claim`、`evidence_quote`、`evidence_status`、`page`、`author`、`date`、`doc_year`、`doc_authors`、`tags`、`entities`、`annotation_type`、`color_name`；结构化意图含 `items` 与 `explanation`。

**操作 `operations[]`**：`index`、`op`、`status`（`completed`/`unsupported`/`skipped`）、`detail`、`result`。

**恢复 `recovery`**：`policy`、`entries[]`、`resumed[]`、`already_complete[]`、`pending_unresolved[]`、`resumed_count`、`pending_count`、`completed_count`；续跑条目含 `kind`（`document`/`annotation`/`note`/`item`）、`ref`、`resolved_id`、`prior_status`、`action`（`resumed`/`already_complete`/`pending_unresolved`）、`detail`，文档项带 `annotation_ids`/`note_ids`，批注项带 `anchor_mode`，笔记项带 `note_ids`。

**不确定性 `uncertainty[]` 常见码**：`anchor_no_source_text`、`anchor_not_found`、`page_level_anchor`、`fuzzy_anchor`、`low_confidence_anchor`、`ambiguous_anchor`、`page_corrected`、`ocr_normalized_match`、`bbox_mismatch`、`offset_claim_mismatch`、`unverified_notes_present`、`unmapped_contract_field`、`unsupported_operation`、`operation_search_not_found`、`prior_state_unresolved`、`no_documents_loaded`、`no_annotations_found`、`pdf_text_unavailable`、`docx_text_unavailable`、`xlsx_text_unavailable`、`pptx_text_unavailable`、`case_load_error`、`internal_error_fallback`、`section_failed`。**冲突 `conflicts[]` 常见码**：`value_changed_across_versions`、`note_evidence_not_found`、`note_without_evidence`。**跳过 `skipped[]` 常见码**：`document_content_unavailable`、`restricted_document_metadata_only`、`restricted_annotation_not_exposed`、`restricted_provided_note_not_exposed`、`destructive_operation_skipped`。

## 4. 契约字段映射

- 结果始终包含全部规范字段（上表）。对 `output_contract.fields` 中的每个声明字段：若已在规范键中直接保留；否则按归一化名称、同义词表（如 `inventory`→`documents`、`file_list`→`documents`、`directory`→`directory_tree`、`metadata_table`→`metadata_catalog`、`version_chains`→`versions`、`duplicate_files`→`duplicates`、`highlights`→`annotations`、`structured_notes`→`notes`、`answers`→`query_results`、`search_index`→`index`、`ops`→`operations`、`resume_state`→`recovery`、`changelog`→`change_log`、`inconsistencies`→`conflicts`、`access_control`→`permissions`、`outputs`→`artifacts`、`uncertainties`→`uncertainty`、`provenance`→`sources`、`stats`→`summary` 等）映射，或按分词单命中回退。支持中文字段名（如 `文档清单→documents`、`版本关系→versions`、`批注列表→annotations`、`检索结果→query_results`、`检索索引→index`、`颜色图例→colors`、`不确定性→uncertainty`）；`output_contract` 可为对象（`fields/required_fields/required/keys/sections/required_sections/must_include/must_have/include_fields/output_fields/expected_fields/top_level_keys/components`）、字段名列表或单个字符串。
- 无法映射的声明字段也写入结果且值为 `null`，同时在 `contract.unmapped` 列出并追加 `unmapped_contract_field` 不确定性（`severity=warning`），保证字段齐全且不伪造内容。
- `contract` 记录 `fields`、`declared`、`mapping`、`unmapped`；输入未声明契约时仍保留全部规范键。

## 5. 自查与复核

`run` 写盘前运行结构自查与产物自查，结果进入 `self_check`（正常案例 31 项通过，`verify` 与 `run` 一致同为 31 项）：

- 结构与契约：`case_id_present`、`case_id_matches_case`、`contract_fields_present`、`null_contract_fields_flagged`、`numbers_finite`。
- 身份与外键：`document_ids_unique`、`hash_statuses_valid`、`annotation_ids_unique`、`annotation_docs_resolve`、`annotation_fields_present`、`note_ids_unique`、`note_annotations_resolve`、`note_evidence_status_valid`、`verified_notes_have_anchor_proof`。
- 语义一致性：`anchors_consistent`、`link_ids_unique`、`link_endpoints_resolve`、`link_rules_consistent`、`version_groups_consistent`、`duplicate_documents_consistent`、`merged_annotations_consistent`、`query_ids_unique`、`queries_consistent`（`sort=score` 且 `order!=asc` 时检查得分非增）、`summary_counts_consistent`、`restricted_documents_not_exposed`、`artifact_manifest_valid`、`index_checksum_matches`。
- 产物：`manifest_readable`、`checksums_readable`、`checksum_files_match`、`manifest_matches_files`。
- `verify --rerun` 额外运行 `rerun_deterministic`，要求重跑结果与磁盘 `result.json` 字节完全一致（共 32 项）。

`verify` 命令输出每项 `[PASS]` 或 `[FAIL]` 及详情；不带 `--case` 时只做结果内部一致性检查（存在 `--rerun` 且省略 `--case` 时，默认案例存在则使用 `/input/case.json`）。若结果被手工改动、删除或篡改产物、改动索引校验和，对应检查会失败并返回退出码 1。回退结果同样经过结构自查，字段与规范键齐全但 `status=failed`，并通过 `case_load_error`/`internal_error_fallback` 明确标识失败原因。
