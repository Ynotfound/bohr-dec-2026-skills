# 输出契约与复核（search-federated）

## 1. 运行环境与入口

- Skill 安装在 `/skills/weekly-skill`；输入 `/input/case.json` 与 `task.md`；工作目录 `/app/work`。
- 最终结果写到 `/app/output/result.json`（UTF-8、无 BOM、`\n` 换行、合法 JSON 对象）。
- `run` 先写完整结果；如任务另有补充要求，可在不破坏核心段落的前提下增加字段或补充文字，然后用 `verify --skip-recompute` 复核。
- 只使用 Python 3.10+ 标准库；不联网、不安装依赖；脚本在任意 cwd 下可用（路径相对脚本自身解析）。

## 2. result.json 顶层字段

| 字段 | 类型 | 含义 |
|-|-|-|
| case_id | string | 来自输入 case（`case_id/caseId/id/case.case_id/meta.case_id`，否则 case 文件名） |
| status | string | `completed` / `partial` / `empty` / `failed` |
| status_detail | object | `meaning`、`reasons`、`completed_parts`、`incomplete_parts` |
| summary | object | 统计与对账：`total_raw_records = total_parsed + total_skipped`；`total_parsed = total_merged + duplicate_records_removed`；sources_*、conflicts、arbitration_pairs、retracted_records、single_source_records、included/excluded |
| research_question | object | `query_text`、`terms`、`term_count`、`origin`（case_research_question / case_query_log / source_block_query / none） |
| queries | array | 每个来源的查询：`origin`（case_query_log / source_block / derived_template_not_executed）、`database`、`query_text`、`status`、`returned_count`、`executed_by_skill=false` |
| sources | array | 每来源：`name`、`status`（ok/partial/empty/failed/not_available）、`status_reported`、`error`、`raw_count`、`parsed_count`、`skipped_count`、`skipped`、`merged_contribution`、`field_presence`、`fields_never_present`、`queries_in_block`、`reported_total`、`paths` |
| coverage | object | `per_source` 摘要 + `global`：`field_fill`、`systematic_missing_fields`、`single_source_records`、`single_source_merged_ids`、`multi_source_records`、`source_contributions`、`duplicate_records_removed` |
| records | array | 合并记录（详见下节），按 `rank` 顺序 |
| candidates | array | 排序/筛选视图：`merged_id`、`rank`、标题/年份/DOI/期刊、`decision`、`decision_reasons`、`rank_score`、`rank_components`、`flags`、`sources`、`confidence`、`relevance` |
| evidence | object | `pipeline`、`merge_groups`、`arbitration_queue`、`conflicts`、`provenance_policy`、`pair_scoring` |
| gaps | array | 每个缺口对象带 `type` 与说明（见 rules.md 第 6 节） |
| uncertainty | array | 待仲裁对、冲突、模糊合并、撤回、编码修复、缺失元数据、离线限制、相关性启发式说明 |
| limitations | array | 本方法的固定限制声明 |
| retracted_records | array | 被标记撤回的 `merged_id` |
| input_scan | object | `case_sections`（顶层键类型与大小）、`attached_files`（附件解析结果） |
| method | object | 版本、配置快照、公式说明、确定性声明 |
| contract_check | object | `required_fields`、`already_present`、`mapped_fields`、`unmapped_fields` |
| change_records | array | 管线各步骤状态记录 |

### 合并记录（records[i]）

- `merged_id`（`M001..`）、`rank`、`decision`、`decision_reasons`、`rank_score`、`rank_components`、`flags`；
- `fields`：`title, authors, year, journal, doi, pmid, pmcid, arxiv_id, abstract, type, volume, issue, pages, language, url, keywords`；缺失为 `null`；
- `field_states`：每个字段 `ok / missing / unknown / invalid`；
- `provenance`：`{field: {source, raw_id, raw_field, method, also_sources}}`，覆盖每个非空字段；
- `conflicts`：`[{field, chosen, chosen_source, chosen_raw_id, values:[{source, raw_id, value}], resolution, priority_rank}]`；
- `merge`：`confidence`（single/exact/high/fuzzy）、`n_records`、`n_sources`、`sources`、`member_raw_ids`、`anomalies`、`retraction_signal`、`retracted`；
- `relevance`：`score`、`matched_terms`、`query_terms`、`matched_count`（无查询词为 null）；
- `raw_members`：`[{raw_id, source, raw_field_map, raw_snapshot}]`，用于沿“库—原始记录—映射—去重—合并”回溯。

## 3. output_contract 适配

extract 规则（`fs_core.extract_contract_fields`）：
- `output_contract` 为字符串列表或 `[{name/field/key}]` → 这些名字；
- 为 dict 时取 `required_fields / fields / required / keys / top_level_fields / output_fields`（列表或 dict 键）或 JSON-Schema `properties` 的键；都没有时，若键是 snake_case 且值为 str/list/dict，则把这些键当作契约字段。

适配规则（`fs_core.apply_contract`）：核心字段已存在则原样保留；缺失时按名称片段映射到最近的核心段落：

| 名称包含 | 映射到 |
|-|-|
| case | `case_id` |
| status / state / progress | `status` 或 `status_detail` |
| uncertain / risk / limit / gap / miss / issue | `{gaps, uncertainty, limitations}` |
| conflict | `evidence.conflicts` |
| evid / trace / provenance / audit / track | `evidence` |
| quer / strategy / plan / search | `{research_question, queries}` |
| coverage / source / database / db_ | `{sources, coverage}` |
| rank / order / sort / screen / select / candidate | `candidates` |
| record / paper / literature / result / item / document / doc / merged / corpus / article / work | `records` |
| method / config / setting | `method` |
| summary / stat / count / metric / overview | `summary` |
| term / keyword | `research_question` |
| note / comment / explain | `status_detail` |
| 其他未知名称 | `{status: not_directly_mapped, note, related_sections}` 并记入 `unmapped_fields`，不编造内容 |

映射结果写入 `contract_check`；`run` 打印的摘要含 `contract_missing`（未映射的字段名）。

## 4. verify 自检

```sh
python3 -B scripts/fedsearch.py verify case.json out/result.json [--skip-recompute] [--config cfg.json]
```

完整模式（默认）检查：
1. 结果可解析为 JSON 对象，`case_id` 与 case 解析值一致；
2. `status` 属于允许集合；
3. `output_contract` 要求的字段全部位于顶层；
4. 重新运行确定性管线，比对 `summary` 关键计数与 `records` 指纹（`merged_id, rank, decision, title, doi, year, member_raw_ids`）；
5. 内部对账：`total_raw = parsed + skipped`、`parsed = merged + duplicate_removed`、`len(records) == len(candidates) == total_merged`、名次 1..N、id 唯一、candidates 与 records 一致。

内部一致性模式（`--skip-recompute`，用于人工增补字段后）：仍执行 1、2、3、5，并检查每条记录的成员非空、每个非空核心字段有 provenance、provenance 的 `raw_id` 属于该记录成员、各记录成员 `raw_id` 不重复（每条原始记录只归并一次）。

输出 `{ok, mode, checks, errors, warnings, result_summary}`；`ok=false` 时退出码 1。

## 5. 最小结果骨架（仅示意结构，不是正式案例结果）

```json
{
  "case_id": "synthetic-demo-001",
  "status": "partial",
  "status_detail": {"reasons": ["1 source(s) failed", "1 duplicate pair(s) awaiting human arbitration"]},
  "summary": {"total_raw_records": 17, "total_parsed": 16, "total_skipped": 1, "total_merged": 10, "duplicate_records_removed": 6},
  "records": [{"merged_id": "M001", "rank": 1, "decision": "include", "fields": {"title": "...", "doi": "..."}, "provenance": {"title": {"source": "crossref", "raw_id": "S01-R001"}}, "merge": {"confidence": "exact", "member_raw_ids": ["S01-R001", "S02-R001"]}}],
  "candidates": [{"merged_id": "M001", "rank": 1, "decision": "include"}],
  "evidence": {"merge_groups": [], "arbitration_queue": [], "conflicts": []},
  "sources": [],
  "coverage": {"per_source": {}, "global": {}},
  "gaps": [],
  "uncertainty": []
}
```

实际运行会输出完整字段；上述数字来自随附虚构 demo，会随输入变化，仅用于说明结构。
