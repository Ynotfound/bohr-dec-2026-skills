# 输出契约（contract.md）

## 顶层与序列化
case_id/status/status_detail/summary/research_question/queries/sources/coverage/records/candidates/evidence/reference_graph/gaps/uncertainty/limitations/retracted_records/input_scan/method/contract_check/change_records/output_budget + output_contract 映射字段；status=completed/partial/empty/failed。result.json 为确定性紧凑 JSON：顶层键各占一行，字典列表每项一行，其余值单行。
- status_detail：`{meaning, reasons}`；reasons 摘要失败/部分来源、跳过记录、待仲裁对等。
- summary 对账：raw=parsed+skipped，parsed=merged+duplicate_records_removed，included+excluded=merged；含来源状态数、conflicts、arbitration_pairs、retracted/fuzzy/single_source、query_terms。裁剪记录时 summary 仍为全量真实值（省略项见 output_budget）。
- research_question：`{query_text, terms（≤40）, term_count, origin}`；origin 为 case_research_question/case_query_log/source_block_query 等。
- sources[]：name/status/error/raw_count/parsed_count/skipped_count/merged_contribution，以及 v1.1 追溯字段：
  - input_paths：发现该来源块的输入路径（最多 3 个，每项 ≤90 字符，如 `sources/crossref/response/message/items`）。
  - meta：`{query?, request?, reported_total?, import?}`；query ≤200 字符；request 为紧凑请求摘要（≤240 字符，含 endpoint/分页参数等）；reported_total 为响应自报总数；import 为来源块或上层/案例顶层传播的导入状态（字符串或 ≤6 键标量字典）。
  - fields_seen：该来源解析出的记录中实际出现的规范字段（16 字段全集 CF）；fields_missing_core：7 个核心字段（title/authors/year/journal/doi/abstract/type）中该来源未提供的字段。
- queries[]：origin/database/query_text/status/returned_count，及可选 filters（≤120 字符）、page/offset/cursor、iteration/round/step/iteration_index、reported_total；最多 60 条。origin 取值：case_query_log、iteration_log、query_history、search_log、workflow_log、source_block_query、derived_template_not_executed（离线模板，status=not_executed_offline）。
- coverage：total_merged、duplicate_records_removed、field_fill（每字段 `{present,missing,unknown,invalid,total}`）、systematic_missing_fields、single_source_records、single_source_merged_ids、multi_source_records、source_contributions（每来源贡献的合并记录数）、expected_databases、missing_databases、single_source_by_source、import_scope（provided_exports_only / organizer_local_incremental）；案例顶层导入状态存在时另含 global_import。
- output_budget 含 limit_bytes/truncated/steps/omitted_records/omitted_conflicts（及 omitted_record_ids）；truncated=true 时 limitations 与 uncertainty 同步说明。

## records 与视图
- 记录：merged_id（M001..）、rank（1..N）、decision（include/exclude_retracted/exclude_low_relevance）、rank_score、rank_components、flags、fields、field_states、provenance、conflicts、merge、relevance、raw_members。
- fields 限长（abstract≤600、title≤300 等）并带 ` [truncated]` / `content_truncated` 标记；field_states 仅列非 ok 字段分组（missing/unknown/invalid），未列出的字段为 ok。
- provenance 逐字段记 source/raw_id/raw_field（其余来源非空时放 also_sources；取值方法统一为 method.source_priority）；conflicts 记 field/chosen_source/values（{source,value}，值≤160 字符）/resolution；chosen 仅当与 records[].fields[field] 不同（如 retracted）时保留；merge 记 confidence（exact/high/fuzzy 等）/n_records/n_sources/sources/member_raw_ids/anomalies（mojibake_repaired、markup_stripped 等）/retraction_signal/retracted，以及 v1.1 的 `links[]`（每条 `{from,to,via,score}`，由组成合并簇的 raw_id 链接构成，锚定较早成员并优先精确链接，原因如 doi_exact/pmid_exact/pmcid_exact/arxiv_id_exact/title_fuzzy 等；单记录或无链接时不输出）；relevance 记 score/matched_terms（≤8）/matched_count/query_terms；raw_members 记 raw_id/source。
- flags 可能包含：retracted、markup_stripped、mojibake_repaired、has_conflicts、single_source、fuzzy_merge、fuzzy_merge_high、reference_graph_linked。
- candidates[] 含 merged_id/rank/decision/title/year/doi/rank_score/confidence/sources；仲裁对（arbitration_queue[]）含左右 raw_id/source/title、score、components、reasons、suggested_action（最多 24 条，总数见 arbitration_queue_total）；evidence 含 arbitration_queue、arbitration_queue_total、conflicts[]（merged_id/field/chosen_source/chosen（若保留）/n_values/resolution）、pair_scores_evaluated、dedupe_links_total（merge.links 总数）。

## reference_graph（v1.1）
detected（bool）、origin（none/explicit_graph_sections/per_record_reference_lists 等）、未检测到时含 note；检测到时含 origin_keys（≤6，命中的输入键）、edges_total、unique_endpoints、resolved_edges（两端都解析到合并记录的边数）、resolved_merged_ids（≤40，被引/引用记录合并 ID）、links（≤24；已解析 `{from,to}` 指向合并 ID，未完全解析保留 token；预算裁剪时可能置空并标 links_truncated）、unresolved_cited_samples（≤8）、note（说明边仅按输入保留，未联网核验）。被引用边涉及的 `resolved_merged_ids` 记录追加 flag `reference_graph_linked`。

## method / change_records
method 含 skill、version（1.1.0）、deterministic、offline、source_priority、identity_fields（doi/pmid/pmcid/arxiv_id）、canonical_fields（16 字段）、field_states_legend（ok/missing/unknown/invalid 语义）、dedupe_policy（exact、doi_conflict、fuzzy_formula、auto_merge=0.86、review_band=[0.62,0.86]、gates）、merge_policy、relevance_formula、ranking_formula、trace_chain（raw_members.raw_id → sources[].input_paths/raw_count → queries → provenance.raw_field → merge.links → rank_components）、docs（references/field-mapping.md、references/databases.md、references/rules.md、references/contract.md）。change_records 记录 pipeline 与 v1.1_enrichment 步骤。

## gaps 与 uncertainty（类型）
- gaps：source_failed/source_partial/source_empty/source_not_available（含 source/detail）、records_skipped（source/count/items≤5）、source_response_truncated（source/reported_total/provided/detail）、source_not_provided（source/detail：声明但无数据块的期望库）、systematic_missing_fields（fields）、low_field_coverage（field/present/total：核心字段存在但不足半数）、single_source_records（count/merged_ids）、arbitration_pending（count/pairs≤24）、query_failed（database/query_text/status）。
- uncertainty：queries_truncated（count/kept）、possible_duplicates_unmerged（count/evidence_ref）、field_conflicts_resolved_by_priority（count/evidence_ref）、fuzzy_merged_records/retracted_records/encoding_anomalies_repaired/markup_cleaned（merged_ids）、missing_metadata（merged_records_missing/total）、offline_exports_only、partial_source_coverage（sources/detail）、organizer_local_import_scope（detail）、reference_graph_retained（detail/edges）、relevance_heuristic（query_terms）、output_size_budget（裁剪时）。

## compare / verify / inspect
- compare：disclaimer（含 “not an official score”）、case_id、naive_concatenation 与 skill_pipeline 对照指标。
- verify：ok/mode（full/internal）/checks/error_count/errors（≤8 条，每条≤160 字符）/warnings/result_summary；full 重算摘要/记录/状态/契约，internal 核对账/ID/名次/成员/溯源；裁剪记录时 total_merged == len(records) + output_budget.omitted_records；失败返回 1。
- inspect：case_id/status/top_level_sections/contract_required_fields/contract_unmapped_fields/research_question/sources/attached_files/summary/gap_types/uncertainty_types/titles_preview/truncated/note（紧凑摘要，不写盘）；退出码 0 成功、2 输入不可读或异常、1 verify 失败。

## output_contract
取 required_fields/fields/required/keys；已存在入 already_present；缺失按关键词映射记 mapped_fields（contract_field/source_key），如 case/id→case_id、status→status/status_detail、progress→status_detail、uncertain/risk/limit/gap/miss/issue→gaps+uncertainty+limitations、conflict→evidence.conflicts、reference/citation/graph→reference_graph、evidence/trace/provenance/audit/track→evidence、dedup/duplicate/merge_*→summary+evidence、retract/withdraw→retracted_records、query/strategy/plan/search→research_question+queries、input/scan/attach→input_scan、coverage/source/database/db_→sources+coverage、rank/order/sort/screen/select/candidate→candidates、record/paper/work→records、method/config/setting→method、summary/stat/count/metric/overview→summary、term/keyword→research_question、note/comment/explain→status_detail；其余置 not_directly_mapped 并列入 unmapped_fields。仅 Python 3 标准库，离线、确定性，可从任意目录运行。
