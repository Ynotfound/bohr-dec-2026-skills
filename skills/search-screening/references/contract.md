# 输入契约、输出结构与复核清单

本文件给执行 Agent 在隐藏案例上使用：先读实际输入与 `task.md`，再把材料映射到脚本，最后按实际 `output_contract` 交付 `/app/output/result.json`。脚本本身不硬编码任何案例答案。

## 1. 运行时步骤

```sh
S=/skills/weekly-skill            # 普通环境指向本目录
mkdir -p /app/work /app/output
python3 -B "$S/scripts/screen.py" inspect /input/case.json
python3 -B "$S/scripts/screen.py" run /input/case.json /app/work/result.json
python3 -B "$S/scripts/screen.py" verify /input/case.json /app/work/result.json
# 任务说明不在 case.json 同目录时，inspect/run/verify 均可加 --task-md /input/task.md
```

1. 先读 `/input/task.md` 与 `/input/case.json`，不要假设题目固定字段；记录实际 `case_id`、研究问题、纳入/排除标准、时间范围、候选容器、`top_k`、`output_contract` 与任何 fixture 标注。如还有额外材料文件（标准说明、模板等），一并读取。脚本会自动读取 `case.json` 同目录的 `task.md`（或用 `--task-md` 指定），从 `Research question:` / `Include:` / `Exclude:` / `纳入:` / `排除:` 行与 “top N” 提示补充缺失字段；若解析结果与题面不符，按第 2 节做无损适配后重跑。
2. `inspect` 输出候选数、字段覆盖率、识别到的标准来源、词项组计数、时间范围、`top_k`、标注数量、契约要求字段和 warning。若 `candidate_count` 为 0 或字段覆盖率异常，先检查输入形态；必要时用 Python 读原 JSON 确认容器键，再调整输入适配（仅做无损格式转换，不改内容）。
3. `run` 生成结果；先用 `inspect`/`run` 的摘要了解状态，再把交付文件写到 `/app/output/result.json`（`run` 可直接指定该路径，或写到工作区后再复制到输出目录；不要依赖仅工作区里的中间文件）。
4. 检查 `output_contract_check.missing_from_result`。若为空，直接进入 `verify`；若存在缺失字段，按下节“契约回填”处理，回填后重新运行 `verify`。
5. 将最终交付文件保持在 `/app/output/result.json`；`verification.json`、`comparison.json` 等只是工作区审计材料，除非 `task.md` 明确要求，不需放进输出目录。

## 2. 输入形态与识别

| 信息 | 常见键（不区分大小写，含同义与中英文） | 说明 |
| --- | --- | --- |
| 案例 ID | `case_id`、`caseId`、`id`、`slug`、`name` | 原样保留；缺失时用输入文件名 |
| 研究问题 | `research_question`、`query`、`question`、`topic`、`pico`、`title`、`研究问题` | 可为字符串、列表或含 `text`/`question` 的对象 |
| 候选集 | `candidates`、`records`、`papers`、`documents`、`search_results`、`results`、`items`、`hits`、`queries[].candidates`/`results`、`候选文献` | 支持嵌套 `input`/`data`/`case` 一层；顶层数组也可 |
| 查询输入 | `queries`、`searches`、`search_queries`、`query_records`、`query_log`、`search_log`、`query_inputs`、`search_requests` | 汇总为结果顶层 `queries`；查询条目中仅含 ID 的候选引用不生成占位记录 |
| 任务说明 | `task.md`（同目录自动读取）、`--task-md <path>`、`_external_task_text`、`task_text` | 补充研究问题、标准行、时间范围与 top-N 提示 |
| 纳入标准 | `include_criteria`、`inclusion_criteria`、`criteria`、`population`、`design`、`纳入标准` | 字符串、列表或 `{population, design, ...}` 对象 |
| 排除标准 | `exclude_criteria`、`exclusion_criteria`、`排除标准` | 字符串或列表；每条独立成排除条款 |
| 时间范围 | `time_range`、`year_range`、`publication_year_range`、`year_min`/`year_max`、`时间范围` | 支持字符串、区间数组、起止对象 |
| `top_k` | `top_k`、`topk`、`k`、`top_n`、`cutoff`、`review_budget`、`budget` | 缺省 10；`--top-k` 可覆盖 |
| 标注 fixture | `screening_annotations`、`annotations`、`opinions`、`manual_labels`、内联 `annotations`/`decision`、`人工标注` | 归一为 keep/exclude/pending；冲突升级待定 |
| 输出契约 | `output_contract`、`output_schema`、`expected_output`、`required_fields`、`输出契约` | 列表、字符串或映射/嵌套 schema |

记录字段映射：`id`/`record_id`/`paperId`；`title`/`display_name`；`abstract`/`abstractText`/`abstract_inverted_index`（按位置重建文本）；`year`/`publicationYear`/`publication_year`/`date`；`venue`/`journal`/`containerTitle`/`source_title`/`primary_location.source.display_name`；`doi`（`https://doi.org/` 前缀归一）；`authors`/`authorNames`/`authorships[].author.display_name`/`raw_author_name`；`type`/`publicationType`；`keywords`/`indexTerms`/`mesh`（字符串或 `{display_name}` 对象列表）；`source`/`database`/`query`；`url`/`landing_page_url`。未识别的原始键保留在 `raw_keys`，不参与打分。

## 3. 输出结构（`schema_version = "1.0"`）

| 顶层字段 | 内容 |
| --- | --- |
| `case_id`、`research_question`、`skill`、`skill_version`、`schema_version` | 身份与版本 |
| `status`、`status_detail`、`pipeline_completed` | `empty` / `partial` / `complete` / `error` 及原因；流程是否跑完（`error` 仅由 CLI 输入错误产生，含 `error` 字段与空清单） |
| `summary` | 计数：`input_records`、`unique_records`、`merged_duplicates`、`kept`、`core`、`method`、`background`、`pending`、`excluded`、`version_groups`、`conflicts`、`missing_abstract`、`missing_year`、`preprint_records`、`linked_report_groups` |
| `top_k`、`top_k_source`、`top_k_ids`、`top_k_entries` | k 值、来源（`case` / `default` / `cli_override`）、前 k 个保留项 ID 与简要条目 |
| `ranking` | 全部保留项（`core`、`method`、`background`），每条含 `rank`、`tie_group`、`id`、`label`、`score`、`confidence`、`title/year/venue/doi/authors/type/url`、`source`、`query`、覆盖率、`matched_terms`、`reasons`、`evidence`、`flags`、`merged_record_ids`、`version_note`、`trial_ids`、`score_components` |
| `pending` | 待人工复核清单（`review_priority`、`id`、`score`、`reasons`、`flags`、`missing_fields`、`opinions`、`evidence`） |
| `excluded` | 排除清单（`id`、`score`、`reasons`、`flags`、`exclusion_hits`） |
| `merged_duplicates`、`duplicates` | 合并副本清单与分组策略（代表、成员、关系、去重键） |
| `conflicts` | 标注冲突/分歧条目及处理动作 |
| `linked_reports` | 同一注册号的不同报告关联（不合并） |
| `screened_records` | 全部输入记录逐条去向（含 `decision`、`label`、`score`、`confidence`、`reasons`、`evidence`、`flags`、`missing_fields`、`opinions`、`merged_into`、`rank`、`tie_group`、`review_priority`、`url`、`input_index`）；契约中的 `candidates` 等别名字段指向此列表 |
| `uncertainty` | `level`、`items`（逐条 `record_id`、`level`、`issue`、`detail`）、`handling` |
| `handoff` | `human_review_ids`、`review_queue`、`k`、`tie_policy` |
| `criteria_interpretation` | 研究问题来源、标准键、`criteria_missing`（P0 标记）、时间范围、三组词项计数、词项表、排除条款、标签映射 |
| `queries` | 查询输入记录：`[{query, sources, record_refs}]`（来自查询容器与记录 `query` 字段） |
| `limitations` | 非空字符串列表：离线快照、词法匹配、fixture 非金标准、无保留项、无标准（P0）、标题模式等局限说明 |
| `data_access` | `{mode: "offline_snapshot", network_used: false, credentials_required: false, note}` |
| `input` | `filename`（仅文件名，不含本地绝对路径）、`sha256`、`candidate_count`、`candidate_container`、`top_k`、`top_k_source` |
| `warnings`、`unmatched_annotations`、`violations`、`evidence_log` | 警告、未匹配标注、违规列表（脚本自身恒为空）、可审计步骤（问题、标准来源、时间范围、去重、标注、评分、交接 6 步） |
| `output_contract_check` | 契约键、发现的要求字段、别名回填记录、缺失字段、嵌套字段检查结果 |

## 4. 输出契约解析与回填

- 脚本从输入中查找契约键（`output_contract`、`output_schema`、`expected_output`、`required_output`、`result_contract`、`outputcontract`、`outputschema`、`result_schema`、`required_fields`、`required_output_fields` 等）。契约可以是：
  - 字段列表：`["case_id", "ranking", ...]`；
  - 字段→类型/说明映射：`{"case_id": "string", "ranking": {"type": "array", "fields": [...]}}`；
  - 嵌套 `fields` / `properties` / `required` 结构；
  - 分号或逗号分隔字符串。
- 自动别名：`query`/`question` → `research_question`；`candidates`/`records`/`screened`/`all_records`/`screened_candidates` → `screened_records`；`ranked`/`ranked_records`/`priority`/`ranked_papers`/`priority_list`/`ordering` → `ranking`；`evidence`/`audit` → `evidence_log`；`stats`/`counts` → `summary`；`manual_review`/`review_queue`/`needs_review`/`review_items`/`human_review` → `pending`；`rejected`/`exclusions`/`excluded_records` → `excluded`；`duplicates`/`duplicate_groups`/`duplicate_records`/`version_groups` → `duplicates`；`queries`/`query_inputs`/`search_queries`/`search_log`/`query_log` → `queries`；`limitations`/`limitation`/`omissions`/`gaps` → `limitations`；`data_access`/`permissions`/`access_notes` → `data_access` 等。嵌套字段（如 `ranking[].rank/id/score/label/reasons/evidence`）逐项检查首条记录。
- 未自动补齐的必需字段列入 `output_contract_check.missing_from_result`，脚本把 `status` 降为 `partial` 并加 warning。执行 Agent 应依据结果中已有数据补齐这些字段（例如把某个已算出的值映射到任务要求的名字，或按 `task.md` 定义计算后明确注明口径），保留全部既有字段，不得删除字段、不得编造证据或文献内容。补齐后重新运行 `verify`；若确实无法从材料得出，写入如实的缺口说明并在 `uncertainty` 中标注，而不是留空或伪造。
- 嵌套 `ranking` 条目若缺少契约要求的字段，同样在 `nested_checks` 中报告；可按任务说明在已有条目上补充字段，但不要改变原有排序与判定，除非任务材料明确要求。

## 5. `verify` 检查项（18 项）

1. `case_id` 与重算一致；
2. `coverage_all_input_records`：所有输入记录均有去向；
3. `per_record_labels_scores_reasons_match_recompute`：逐条 `decision`/`label`/`score`/`rank`/`tie_group`/`merged_into`/`confidence` 与原因规则码和独立重算一致；
4. `ranking_order_matches_recompute`；
5. `ranks_contiguous_from_1`；
6. `ranking_tier_and_score_non_increasing`；
7. `labels_and_decisions_valid` 且标签与去向映射一致；
8. `merged_records_point_to_canonical`；
9. `all_decisions_have_reasons`；
10. `handoff_matches_pending`；
11. `ranking_entries_consistent_with_screened_records`：含 `rank`/`tie_group`/`label`/`score`/`decision`/`url`；
12. `top_k_ids_match_ranking_prefix`；
13. `ranking_only_kept_unique_records`；
14. `ranking_labels_are_keep_tiers`；
15. `summary_counts_match_recompute`；
16. `evidence_quotes_exact_slices`：所有 `quote` 为原记录字段的精确切片；
17. `output_contract_fields_present`；
18. `queries_limitations_data_access_present`：`queries` 为列表且与重算一致，`limitations` 为非空字符串列表，`data_access.mode` 为非空字符串。

退出码：`0` 通过；`1` 校验失败（输出 JSON 含 `errors`）；`2` 输入或结果文件缺失、非法 UTF-8、非法 JSON、`--task-md` 文件缺失或不可读。`run` 在输入无法读取/解析时同样返回 2，但会先在 `<out>` 写出 `status="error"` 的诚实结果文件（`pipeline_completed=false`、空 `ranking`/`screened_records`、`limitations`、`data_access`、`uncertainty.level=unknown` 与错误说明），再输出 JSON 错误摘要；`inspect`/`verify` 只输出 JSON 错误。

## 6. 执行 Agent 的最终核对

- `/app/output/result.json` 存在、UTF-8、可被 `json.load` 读取；包含原 `output_contract` 全部字段和 `case_id`。
- `status`、`summary`、`uncertainty`、`evidence_log` 如实反映完成度与缺口；待定项在 `pending`/`handoff` 可见，不把待定混入 `ranking`。
- 排序仅含保留项且名次连续；`top_k_ids` 与契约的 k 一致；并列组有 `tie_group`。
- 重复导出/版本合并没有丢记录；冲突意见没有被多数裁决掩盖；缺失摘要/年份有原因与人工接手位置。
- 未运行联网检索、未虚构论文或指标、未在公开字段写入本机绝对路径或凭据。
- `queries`、`limitations`、`data_access` 已存在且通过 `verify` 第 18 项检查；若 `status=partial`，检查 `uncertainty`/`warnings` 中关于 P0、缺失字段、标题模式或无保留项的说明是否齐全。
