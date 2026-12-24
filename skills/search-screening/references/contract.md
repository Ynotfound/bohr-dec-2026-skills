# 输入契约、输出结构与复核清单

本文件给执行 Agent 在隐藏案例上使用：先读实际输入与 `task.md`，再把材料映射到脚本，最后按实际 `output_contract` 交付 `/app/output/result.json`。脚本本身不硬编码任何案例答案。

## 1. 运行时步骤

```sh
S=/skills/weekly-skill            # 普通环境指向本目录
mkdir -p /app/work /app/output
python3 -B "$S/scripts/screen.py" inspect /input/case.json
python3 -B "$S/scripts/screen.py" run /input/case.json /app/output/result.json
python3 -B "$S/scripts/screen.py" verify /input/case.json /app/output/result.json
# 路径均可省略：inspect/run/verify 默认 /input/case.json 与 /app/output/result.json；demo 默认 /app/work/ss-demo
python3 -B "$S/scripts/screen.py" run
# 任务说明不在 case.json 同目录时，inspect/run/verify 均可加 --task-md /input/task.md
# 导出人工复核工作表（21 列 CSV，只读结果文件）：
python3 -B "$S/scripts/screen.py" worksheet /app/output/result.json /app/work/review_worksheet.csv
```

1. 先读 `/input/task.md` 与 `/input/case.json`，不要假设题目固定字段；记录实际 `case_id`、研究问题、纳入/排除标准、时间范围、候选容器、`top_k`、`output_contract` 与任何 fixture 标注。如还有额外材料文件（标准说明、模板等），一并读取。脚本会自动读取 `case.json` 同目录的 `task.md`（或用 `--task-md` 指定），从 `Research question:` / `Include:` / `Exclude:` / `纳入:` / `排除:` 行、`Inclusion criteria:` / `Exclusion criteria:`（`纳入标准` / `排除标准`）标题下的项目符号/编号列表、`eligible if ...` / `excluded if ...` 散文句与 “top N” 提示补充缺失字段（显式字段优先，对应字段不缺失时不追加或覆盖；题面年份区间只在含时间/出版语义的行上解析，支持 `between X and Y` 与 `2020年`）；若解析结果与题面不符，按第 2 节做无损适配后重跑。
2. `inspect` 输出候选数、字段覆盖率、识别到的标准来源、词项组计数、时间范围、`top_k`、标注数量、契约要求字段和 warning。若 `candidate_count` 为 0 或字段覆盖率异常，先检查输入形态；必要时用 Python 读原 JSON 确认容器键，再调整输入适配（仅做无损格式转换，不改内容）。
3. `run` 生成结果；先用 `inspect`/`run` 的摘要了解状态，再把交付文件写到 `/app/output/result.json`（`run` 可直接指定该路径，或写到工作区后再复制到输出目录；不要依赖仅工作区里的中间文件）。
4. 检查 `output_contract_check.missing_from_result`。若为空，直接进入 `verify`；若存在缺失字段，按下节“契约回填”处理，回填后重新运行 `verify`。
5. 将最终交付文件保持在 `/app/output/result.json`；`verification.json`、`comparison.json` 等只是工作区审计材料，除非 `task.md` 明确要求，不需放进输出目录。

## 2. 输入形态与识别

| 信息 | 常见键（不区分大小写，含同义与中英文） | 说明 |
| --- | --- | --- |
| 案例 ID | `case_id`、`caseId`、`id`、`slug`、`name` | 原样保留；缺失时用输入文件名 |
| 研究问题 | `research_question`、`query`、`question`、`topic`、`pico`、`title`、`研究问题` | 可为字符串、列表或含 `text`/`question` 的对象；显式提问键（含嵌套容器）优先于泛用 `title` 与题面文本 |
| 候选集 | `candidates`、`records`、`papers`、`documents`、`search_results`、`results`、`items`、`hits`、`queries[].candidates`/`results`、`候选文献` | 支持嵌套 `input`/`data`/`case` 一层；顶层数组也可 |
| 查询输入 | `queries`、`searches`、`search_queries`、`query_records`、`query_log`、`search_log`、`query_inputs`、`search_requests` | 汇总为结果顶层 `queries`；查询条目中仅含 ID 的候选引用不生成占位记录，能对应完整记录则作为其 `query` 线索，否则忽略并写 warning；无显式研究问题但提供查询文本时以查询文本作为问题来源 |
| 任务说明 | `task.md`（同目录自动读取）、`--task-md <path>`、`_external_task_text`、`task_text` | 仅在对应字段缺失时补充研究问题、标准行、标题下的项目符号/编号列表、`eligible if`/`excluded if` 散文句、时间范围与 top-N 提示；题面年份需所在行含时间/出版提示语（如 publish/year/time/period/range/between/发表/年份等） |
| 纳入标准 | `include_criteria`、`inclusion_criteria`、`criteria`、`population`、`design`、`纳入标准` | 字符串、列表、`{population, design, ...}` 对象、嵌套 `criteria` 对象或字符串；标准对象中未归入 `population`/`design` 的键值作为独立包含条目；输入已有显式标准时不再追加；仅当缺少显式标准时，`task.md` 的 `纳入:` 行、`Inclusion criteria:`/`纳入标准` 标题下的列表项与 `eligible if` 散文句补充多条标准 |
| 排除标准 | `exclude_criteria`、`exclusion_criteria`、`排除标准` | 字符串或列表；每条独立成排除条款 |
| 时间范围 | `time_range`、`year_range`、`publication_year_range`、`year_min`/`year_max`、`时间范围` | 支持字符串、区间数组、起止对象及 `between X and Y`、`2020年` 等写法；显式时间范围优先，题面仅取带时间提示的行 |
| `top_k` | `top_k`、`topk`、`k`、`top_n`、`cutoff`、`review_budget`、`budget` | 缺省 10；`--top-k` 可覆盖 |
| 标注 fixture | `screening_annotations`、`annotations`、`opinions`、`manual_labels`、内联 `annotations`/`decision`/`reviewer`/`reviewer_N`/`annotator`/`rater`/`opinion[_…]`、`人工标注` | 归一为 keep/exclude/pending；冲突升级待定；`screening_status` 等元数据键不当作标注 |
| 输出契约 | `output_contract`、`output_schema`、`expected_output`、`required_fields`、`输出契约` | 列表、字符串或映射/嵌套 schema |

记录字段映射：`id`/`record_id`/`paperId`；`title`/`display_name`；`abstract`/`abstractText`/`abstract_inverted_index`（按位置重建文本）；`year`/`publicationYear`/`publication_year`/`date`；`venue`/`journal`/`containerTitle`/`source_title`/`primary_location.source.display_name`；`doi`（`https://doi.org/` 前缀归一）；`authors`/`authorNames`/`authorships[].author.display_name`/`raw_author_name`；`type`/`publicationType`；`keywords`/`indexTerms`/`mesh`（字符串或 `{display_name}` 对象列表）；`source`/`database`/`query`；`url`/`landing_page_url`。未识别的原始键保留在 `raw_keys`，不参与打分。

## 3. 输出结构（`schema_version = "1.0"`）

| 顶层字段 | 内容 |
| --- | --- |
| `case_id`、`research_question`、`time_range`、`human_review_ids`、`skill`、`skill_version`、`schema_version` | 身份与版本；`time_range` 为 `{start, end, sources}`（未识别时为 null），`human_review_ids` 为待人工复核记录 ID 列表（与 `pending` 顺序及 `handoff.human_review_ids` 一致） |
| `status`、`status_detail`、`pipeline_completed` | `empty` / `partial` / `complete` / `error` 及原因；流程是否跑完（`error` 仅由 CLI 输入错误产生，含 `error`、`status_detail`、空清单、`sources=[]` 与 `change_records` 的 `input_error` 条目） |
| `summary` | 计数：`input_records`、`unique_records`、`merged_duplicates`、`kept`、`core`、`method`、`background`、`pending`、`excluded`、`version_groups`、`conflicts`、`missing_abstract`、`missing_year`、`preprint_records`、`linked_report_groups` |
| `top_k`、`top_k_source`、`top_k_ids`、`top_k_entries` | k 值、来源（`case` / `default` / `cli_override`）、前 k 个保留项 ID 与简要条目 |
| `ranking` | 全部保留项（`core`、`method`、`background`），每条含 `rank`、`tie_group`、`id`、`record_id`、`rationale`、`label`、`score`、`confidence`、`title/year/venue/doi/authors/type/url`、`source`、`query`、覆盖率、`matched_terms`（前 8 条预览：`term`/`group`/`field`/`weight`/`factor`/`start`/`end`/`quote`）、`reasons`、`evidence`、`flags`、`merged_record_ids`、`version_note`、`trial_ids`、`score_components`；`record_id` 与 `id` 相同，`rationale` 为带规则码的理由摘要（如 `[R1] 主题覆盖度 0.91 …；[P6] …`） |
| `pending` | 待人工复核清单（`review_priority`、`id`、`record_id`、`rationale`、`score`、`reasons`、`flags`、`missing_fields`、`opinions`、`evidence`） |
| `excluded` | 排除清单（`id`、`record_id`、`rationale`、`score`、`reasons`、`flags`、`exclusion_hits`） |
| `merged_duplicates`、`duplicates` | 合并副本清单与分组策略（代表、成员、关系、去重键） |
| `conflicts` | 标注冲突/分歧条目及处理动作 |
| `linked_reports` | 同一注册号的不同报告关联（不合并） |
| `screened_records` | 全部输入记录逐条去向（含 `record_id`、`rationale`、`decision`、`label`、`score`、`confidence`、`reasons`、`evidence`、`flags`、`missing_fields`、`opinions`、`merged_into`、`rank`、`tie_group`、`review_priority`、`url`、`input_index`）；契约中的 `candidates` 等别名字段指向此列表 |
| `uncertainty` | `level`、`items`（逐条 `record_id`、`level`、`issue`、`detail`）、`handling` |
| `handoff` | `human_review_ids`、`review_queue`、`k`、`tie_policy` |
| `criteria_interpretation` | 研究问题来源、标准键、`criteria_missing`（P0 标记）、`criteria_conflicts`（纳入条款词项与排除条款共享词项列表：`term`/`stems`/`clause`/`note`；研究问题中的词不触发）、时间范围、三组词项计数、词项表、排除条款、标签映射 |
| `queries` | 查询输入记录：`[{query, sources, record_refs}]`（来自查询容器与记录 `query` 字段） |
| `limitations` | 非空字符串列表：离线快照、词法匹配、fixture 非金标准、无保留项、无标准（P0）、标题模式等局限说明 |
| `data_access` | `{mode: "offline_snapshot", network_used: false, credentials_required: false, note}` |
| `input` | `filename`（仅文件名，不含本地绝对路径）、`sha256`、`candidate_count`、`candidate_container`、`top_k`、`top_k_source` |
| `sources` | 输入来源清单（按 `input_index`、`id` 排序）：`record_id`、`input_id`、`input_index`、`input_file`、`locator`（如 `candidates[<i>]#<id>`）、`source`、`query`、`title`、`year`、`doi`、`url` |
| `change_records` | 处理变更记录：`{seq, type, target, detail}`；类型含 `input_read`、`criteria_interpretation`、`merge_duplicate`、`metadata_enrichment`、`pending_review`、`screen_and_rank`、`editorial_note`、`contract_alias`，错误输入为 `input_error` |
| `warnings`、`unmatched_annotations`、`violations`、`evidence_log` | 警告、未匹配标注、违规列表（脚本自身恒为空）、可审计步骤（问题、标准来源、时间范围、去重、标注、评分、交接 6 步） |
| `output_contract_check` | 契约键、发现的要求字段、别名回填记录、缺失字段、嵌套字段检查结果 |

## 4. 输出契约解析与回填

- 脚本从输入中查找契约键（`output_contract`、`output_schema`、`expected_output`、`required_output`、`result_contract`、`outputcontract`、`outputschema`、`result_schema`、`required_fields`、`required_output_fields` 等）。契约可以是：
  - 字段列表：`["case_id", "ranking", ...]`；
  - 字段→类型/说明映射：`{"case_id": "string", "ranking": {"type": "array", "fields": [...]}}`；
  - 嵌套 `fields` / `properties` / `required` 结构；
  - 分号或逗号分隔字符串。
- 自动别名（键名匹配不区分大小写）：`query`/`question` → `research_question`；`candidates`/`records`/`screened`/`all_records`/`all_candidates`/`candidate_results`/`screened_candidates`/`screening_results`/`screening_result`/`main_results`/`decisions`/`screening_decisions` → `screened_records`；`criteria`/`criteria_used`/`screening_criteria`/`eligibility_criteria` → `criteria_interpretation`；`time_range`/`time_filter` → `time_range`；`status_detail`/`status_notes` → `status_detail`；`next_steps` → `handoff`；`top_k_entries`、`top_k_source`、`linked_reports`、`merged_duplicates`、`skill`、`skill_version`、`pipeline_completed` 直接按同名结果字段提供；`ranked`/`ranked_records`/`priority`/`ranked_papers`/`priority_list`/`ordering` → `ranking`；`evidence`/`audit`/`evidence_records`/`source_evidence` → `evidence_log`；`stats`/`counts` → `summary`；`manual_review`/`review_queue`/`needs_review`/`review_items`/`human_review` → `pending`；`rejected`/`exclusions`/`excluded_records` → `excluded`；`duplicates`/`duplicate_groups`/`duplicate_records`/`version_groups` → `duplicates`；`queries`/`query_inputs`/`search_queries`/`search_log`/`query_log` → `queries`；`sources`/`source_records`/`source_index`/`provenance`/`source_locations` → `sources`；`change_records`/`changes`/`change_log`/`changelog`/`revision_log`/`audit_trail` → `change_records`；`limitations`/`limitation`/`omissions`/`gaps` → `limitations`；`data_access`/`permissions`/`access_notes` → `data_access` 等。每次别名回填会追加一条 `contract_alias` 变更记录。嵌套字段（如 `ranking[].rank/id/score/label/reasons/evidence`）逐项检查首条记录，缺失时按嵌套别名自动回填（`NESTED_FIELD_ALIASES`，键名不区分大小写）：
  - 直接别名：`record_id`/`paper_id`/`candidate_id`/`document_id` → `id`；`total_score`/`relevance_score`/`final_score` → `score`；`position`/`priority_rank` → `rank`；`tier`/`category`/`screening_label` → `label`；`status`/`final_decision` → `decision`；`link`/`source_url`/`landing_page_url` → `url`；`duplicate_of`/`merged_to` → `merged_into`；`missing`/`missing_metadata` → `missing_fields`；`quotes`/`supporting_evidence`/`evidence_items` → `evidence`。
  - 派生别名：`rationale`/`reason`/`why`/`explanation`/`justification`/`reasoning` 由 `reasons` 拼接为 `[规则码] 说明；…`；`reason_codes` 由 `reasons` 提取规则码列表。
  - 某字段若能在该区段全部条目上补齐，则写入条目并追加 `aliased_fields` 记录 `{field: "<区段>[].<字段>", source: "<区段>[].<来源>"}`；任一条目无法补齐则该字段留在 `nested_checks[<区段>].missing` 并列入 `missing_from_result`（形如 `ranking[].<字段>`），`status` 降为 `partial`，`verify` 第 17 项也会失败，直到执行 Agent 补齐。
- 未自动补齐的必需字段列入 `output_contract_check.missing_from_result`，脚本把 `status` 降为 `partial` 并加 warning。执行 Agent 应依据结果中已有数据补齐这些字段（例如把某个已算出的值映射到任务要求的名字，或按 `task.md` 定义计算后明确注明口径），保留全部既有字段，不得删除字段、不得编造证据或文献内容。补齐后重新运行 `verify`；若确实无法从材料得出，写入如实的缺口说明并在 `uncertainty` 中标注，而不是留空或伪造。
- 嵌套 `ranking` 条目若缺少契约要求的字段，同样在 `nested_checks` 中报告；可按任务说明在已有条目上补充字段，但不要改变原有排序与判定，除非任务材料明确要求。

## 5. `verify` 检查项（19 项）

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
17. `output_contract_fields_present`：顶层必需字段与契约要求的嵌套条目字段（`ranking[]`、`screened_records[]` 等，字段名可用别名）均存在；
18. `queries_limitations_data_access_present`：`queries` 为列表且与重算一致，`limitations` 为非空字符串列表，`data_access.mode` 为非空字符串；
19. `sources_and_change_records_present`：`sources` 逐条 `record_id`/`input_id`/`locator` 与重算一致，`change_records` 的 `seq`/`type`/`target` 与重算一致（`detail` 中的文件名与哈希随输入路径不同，不参与比对）。

退出码：`0` 通过；`1` 校验失败（输出 JSON 含 `errors`）；`2` 输入或结果文件缺失、非法 UTF-8、非法 JSON、`--task-md` 文件缺失或不可读。`run` 在输入无法读取/解析时同样返回 2，但会先在 `<out>` 写出 `status="error"` 的诚实结果文件：保留契约形态（`schema_version`、`skill`、`case_id`、`research_question`、`summary`、`ranking`/`screened_records`/`pending`/`excluded` 等空清单、`sources=[]`、`change_records` 含 `input_error`、`limitations`、`data_access`、`uncertainty.level=unknown`、`output_contract_check`、`pipeline_completed=false` 与错误说明），再输出 JSON 错误摘要；`inspect`/`verify` 只输出 JSON 错误。

## 6. 执行 Agent 的最终核对

- `/app/output/result.json` 存在、UTF-8、可被 `json.load` 读取；包含原 `output_contract` 全部字段和 `case_id`。
- `status`、`summary`、`uncertainty`、`evidence_log` 如实反映完成度与缺口；待定项在 `pending`/`handoff` 可见，不把待定混入 `ranking`。
- 排序仅含保留项且名次连续；`top_k_ids` 与契约的 k 一致；并列组有 `tie_group`。
- 重复导出/版本合并没有丢记录；冲突意见没有被多数裁决掩盖；缺失摘要/年份有原因与人工接手位置。
- 未运行联网检索、未虚构论文或指标、未在公开字段写入本机绝对路径或凭据。
- `queries`、`limitations`、`data_access`、`sources`、`change_records` 已存在且通过 `verify` 第 18、19 项检查；若 `status=partial`，检查 `uncertainty`/`warnings` 中关于 P0、缺失字段、标题模式或无保留项的说明是否齐全。
- 存在 `criteria_conflicts` 时，确认已把标准矛盾写入 `uncertainty`/`limitations` 并保持诚实的 `status=partial`，必要时向人工复核交接。
- 错误输入时结果仍保持契约形态并含 `change_records` 的 `input_error`；不要用正常流程字段冒充已完成的筛选。

## 7. 复核工作表（`worksheet`）

- 命令：`python3 -B "$S/scripts/screen.py" worksheet [result.json] [out.csv]`（默认 `/app/output/result.json` 与 `/app/work/review_worksheet.csv`；输出路径为目录时写 `review_worksheet.csv`）。
- 行为：只读结果 JSON，按 `ranking` → `pending` → `excluded` 顺序写 21 列 UTF-8 CSV；标准输出打印 JSON 摘要 `{ok, rows, columns, queues}`，`queues` 统计 `suggested_keep`/`human_review`/`suggested_exclude` 行数。结果缺失、非法 JSON 或非对象时返回退出码 2 与 `{ok: false, error}`。
- 列：`queue`、`priority`、`record_id`、`label`、`decision`、`score`、`confidence`、`rank`、`tie_group`、`review_priority`、`title`、`year`、`venue`、`doi`、`reason_codes`、`rationale`、`missing_fields`、`flags`、`evidence_locators`、`human_decision`、`human_notes`；模板 `assets/review_template.csv` 表头与 `WORKSHEET_COLUMNS` 一致。`priority` 在 `suggested_keep` 取 `rank`、在 `human_review` 取 `review_priority`、`suggested_exclude` 留空；`human_decision` 建议填 `keep`/`exclude`/`pending`/`duplicate`，`human_notes` 写依据。工作表不回写结果文件，裁决流程见 [annotation_guide.md](annotation_guide.md)。

## 8. 最小示例

- 输入：`assets/minimal_case.json`（自造合成小样例：3 条候选，含 1 条同 DOI 重复导出与 1 条动物研究排除，`top_k=2`）。
- 调用：`python3 -B "$S/scripts/screen.py" run assets/minimal_case.json /tmp/ss-min.json`，随后 `python3 -B "$S/scripts/screen.py" verify assets/minimal_case.json /tmp/ss-min.json`。
- 示例输出：`assets/minimal_result_example.json`（顶层 `example_only=true` 与 `example_notice`）：由脚本离线确定性生成，仅演示输入、调用与输出格式；数据为自造合成样例，不代表真实文献或官方评分。
