# 输出契约（contract.md）

## 顶层与序列化
case_id/status/status_detail/summary/research_question/queries/sources/coverage/records/candidates/evidence/gaps/uncertainty/limitations/retracted_records/input_scan/method/contract_check/change_records/output_budget + output_contract 映射字段；status=completed/partial/empty/failed。result.json 为确定性紧凑 JSON：顶层键各占一行，字典列表每项一行，其余值单行。
- summary 对账：raw=parsed+skipped，parsed=merged+duplicate_records_removed，included+excluded=merged；含来源状态数、conflicts、arbitration_pairs、retracted/fuzzy/single_source、query_terms。裁剪记录时 summary 仍为全量真实值（省略项见 output_budget）。
- sources[] 含 name/status/error/raw_count/parsed_count/skipped_count/merged_contribution；queries[] 含 origin/database/query_text/status/returned_count（最多 60 条）；coverage 含 field_fill（每字段 present/missing/total）、systematic_missing_fields、single_source_records/ids、multi_source_records、source_contributions。
- output_budget 含 limit_bytes/truncated/steps/omitted_records/omitted_conflicts（及 omitted_record_ids）；truncated=true 时 limitations 与 uncertainty 同步说明。

## records 与视图
- 记录：merged_id（M001..）、rank（1..N）、decision（include/exclude_retracted/exclude_low_relevance）、rank_score、rank_components、flags、fields、field_states、provenance、conflicts、merge、relevance、raw_members。
- fields 限长（abstract≤600、title≤300 等）并带 ` [truncated]` / `content_truncated` 标记；field_states 仅列非 ok 字段分组（missing/unknown/invalid），未列出的字段为 ok。
- provenance 逐字段记 source/raw_id/raw_field（其余来源非空时放 also_sources；取值方法统一为 method.source_priority）；conflicts 记 field/chosen_source/values（{source,value}，值≤160 字符）/resolution；chosen 仅当与 records[].fields[field] 不同（如 retracted）时保留；merge 记 confidence/n_records/n_sources/sources/member_raw_ids/anomalies/retraction_signal/retracted；relevance 记 score/matched_terms（≤8）/matched_count/query_terms；raw_members 记 raw_id/source。
- candidates[] 含 merged_id/rank/decision/title/year/doi/rank_score/confidence/sources；仲裁对（arbitration_queue[]）含左右 raw_id/source/title、score、components、reasons、suggested_action（最多 24 条，总数见 arbitration_queue_total）；evidence.conflicts[] 为 records[].conflicts 的紧凑索引，含 merged_id/field/chosen_source/chosen（若保留）/n_values/resolution。

## compare / verify / inspect
- compare：disclaimer（含 “not an official score”）、case_id、naive_concatenation 与 skill_pipeline 对照指标。
- verify：ok/mode（full/internal）/checks/error_count/errors（≤8 条，每条≤160 字符）/warnings/result_summary；full 重算摘要/记录/状态/契约，internal 核对账/ID/名次/成员/溯源；裁剪记录时 total_merged == len(records) + output_budget.omitted_records；失败返回 1。
- inspect：case_id/status/top_level_sections/contract_required_fields/contract_unmapped_fields/research_question/sources/attached_files/summary/gap_types/uncertainty_types/titles_preview/truncated/note（紧凑摘要，不写盘）；退出码 0 成功、2 输入不可读或异常、1 verify 失败。

## output_contract
取 required_fields/fields/required/keys；已存在入 already_present；缺失按关键词映射记 mapped_fields（contract_field/source_key），如 status→status/status_detail、query/plan→research_question+queries、record/paper/result→records、rank/candidate→candidates、coverage/source→sources+coverage、conflict→evidence.conflicts、evidence/provenance→evidence、gap/limit→gaps+uncertainty+limitations、method→method、summary/count→summary；其余置 not_directly_mapped 并列入 unmapped_fields。仅 Python 3 标准库，离线、确定性，可从任意目录运行。
