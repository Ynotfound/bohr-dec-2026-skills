# 输出契约（contract.md）

## 顶层与摘要
case_id/status/status_detail/summary/research_question/queries/sources/coverage/records/candidates/evidence/gaps/uncertainty/limitations/retracted_records/input_scan/method/contract_check/change_records + output_contract 映射字段；status=completed/partial/empty/failed。
- summary 对账：raw=parsed+skipped，parsed=merged+duplicate_records_removed，included+excluded=merged；含来源状态数、conflicts、arbitration_pairs、retracted/fuzzy/single_source、query_terms。
- sources[] 含 name/status/error/raw_count/parsed_count/skipped_count；queries[] 含 origin/database/query_text/status/returned_count；coverage 含 field_fill、systematic_missing_fields、single_source_records/ids、multi_source_records。

## records 与视图
- 记录：merged_id（M001..）、rank（1..N）、decision（include/exclude_retracted/exclude_low_relevance）、rank_score、rank_components、flags、fields、field_states、provenance、conflicts、merge、relevance、raw_members。
- provenance 记 source/raw_id/raw_field/method/also_sources；conflicts 记 field/chosen/chosen_source/values/resolution；merge 记 confidence/n_records/n_sources/sources/member_raw_ids/anomalies/retraction_signal/retracted；relevance 记 score/matched_terms/matched_count/query_terms；raw_members 记 raw_id/source。
- candidates[] 含 merged_id/rank/decision/title/year/doi/rank_score/confidence/sources；arbitration_queue[] 含左右 raw_id/source/title、score、components、reasons、suggested_action；evidence.conflicts[] 附 merged_id。

## compare / verify / inspect
- compare：disclaimer（含 “not an official score”）、case_id、naive_concatenation 与 skill_pipeline 对照指标。
- verify：ok/mode（full/internal）/checks/errors/warnings/result_summary；full 重算摘要/指纹/状态/契约，internal 核对账/ID/名次/成员/溯源；失败返回 1。
- inspect：case_id/title/research_question/summary/sources/top_level_sections；退出码 0 成功、2 输入不可读或异常、1 verify 失败。

## output_contract
取 required_fields/fields/required/keys；已存在入 already_present；缺失按关键词映射记 mapped_fields（contract_field/source_key），如 status→status/status_detail、query/plan→research_question+queries、record/paper/result→records、rank/candidate→candidates、coverage/source→sources+coverage、conflict→evidence.conflicts、evidence/provenance→evidence、gap/limit→gaps+uncertainty+limitations、method→method、summary/count→summary；其余置 not_directly_mapped 并列入 unmapped_fields。仅 Python 3 标准库，离线、确定性，可从任意目录运行。
