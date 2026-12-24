# 输出契约与交付映射（search-coverage）

运行环境：skill 安装在 `/skills/weekly-skill`，输入 `/input/case.json` 与 `task.md`，在 `/app/work` 工作，最终结果写入 `/app/output/result.json`。`result.json` 必须保留本次输入 `output_contract` 要求的全部字段并带上原始 `case_id`。`scripts/coverage.py` 生成的 `report.json` 与 `summary.md` 是可复核的中间产物，不自动等于 `result.json`，需要按下表映射后再落盘。

## 1. 固定流程

1. 先读 `/input/case.json` 和 `task.md`，找到 `output_contract`、字段清单、案例编号与材料路径；不要假设键名，先运行 `inspect` 看实际结构（脚本默认扫描同目录/子目录附带材料，`--no-scan` 关闭）：
   ```sh
   S=/skills/weekly-skill
   python3 -B "$S/scripts/coverage.py" inspect /input/case.json
   ```
2. 若 `inspect` 报告的 `ready_to_run` 为 `false`，按 `problems` 给出的候选键名把材料整理成规范结构（参考集列表、查询/补检列表、可选概念词表），写到 `/app/work/normalized_case.json`，再运行：
   ```sh
   python3 -B "$S/scripts/coverage.py" run /app/work/normalized_case.json /app/work/out
   python3 -B "$S/scripts/coverage.py" result /app/work/normalized_case.json /app/work/out /app/output/result.json
   python3 -B "$S/scripts/coverage.py" verify /app/work/normalized_case.json /app/work/out
   ```
   不带参数时：`inspect`/`baseline` 默认读 `/input/case.json`，`run`/`result`/`verify` 默认输入 `/input/case.json`、输出目录 `/app/output`；所有子命令接受 `--no-scan`。
3. `result` 子命令把 `report.json` 映射为契约化 `result.json`（含 `case_id`、`status`/`status_reasons`、`coverage`、`references`、`hits`、`misses`、`queries`、`iterations`、`supplement`、`baseline`、`evidence`、`sources`、`uncertainties`、`diagnostics`、`change_log`，以及 `quality_review`、`workflows`、`import_state`、`reference_graph`、`input_sections`、`input_scan`、`limitations`、`preserved_input_sections`、`preserved_stubbed_sections`、`output_budget`）。
   - **契约字段识别**：输入含 `output_contract` 时原样保留（同时识别顶层或 `meta`/`metadata`/`case_meta`/`task` 下的 `result_contract`/`output_spec`/`output_schema`），并支持三种写法：字符串列表（`["coverage", ...]`）、字典按字段名列出（`{"coverage": "number 0..1", ...}`，`version`/`schema`/`description`/`notes`/`rubric`/`type` 等元信息键不算必填字段）、以及含 `required_fields`/`output_fields`/`fields`/`required`/`must_include`/`properties` 等包装键的对象（支持 JSON Schema `{"properties": {...}}`）。`contract_fields_status` 给出 required/present/missing/mapped；常用别名字段（如 `change_records`→`change_log`、`quality_checks`→`quality_review`、`workflow`/`workflow_echo`→`workflows`、`import_states`→`import_state`、`reference_network`→`reference_graph`、`queries_executed`/`query_records`→`queries` 等约 60 组）自动对上，缺失字段如实列在 `missing` 不编造；预算裁剪来源字段时会同步更新映射字段。
   - **未消费输入段与预算**：未识别输入段进入 `preserved_input_sections`（默认原样复制）。为防结果膨胀：单段序列化 >6000 字符、超出 12 段或合计超出 24000 字符时，超出者替换为 `{"omitted": true, "reason": ..., "serialized_chars": n, "keys"/"length": ...}` 占位说明（原因 `section_too_large_for_result_budget` 或 `preserved_section_budget_exhausted`），占位键名列在 `preserved_stubbed_sections`。
   - **结果大小预算**：`apply_output_budget` 将 `result.json` 限制在 120000 字符内；超出时依次裁剪 `extra_candidates`（截到 40）、诊断列表（截到 60）、大于 1500 字符的保留段落（占位）、`evidence.query_records`（占位）、遗漏证据（精简为 `note`）、`matched_by`（保留前 3），并继续按需精简 `evidence.miss_evidence`、参考行、命中、来源/诊断列表、其余保留段、输入段、不确定性、查询、补检摘要、遗漏行与其余超大段；结果写入 `output_budget`：`limit_chars`（120000）、`trims[]`（`section`、`action`、`before`、`after`）、`final_chars`（与实际序列化长度一致）、`within_budget`。首次可先写诚实的部分结果，再用完整计算更新。不要把 `report.json` 原样当成最终结果，除非任务明确允许。

## 2. 字段映射建议

| 任务/契约常见内容 | 来源（`report.json` 路径） |
| --- | --- |
| 输入标识 `case_id` | 输入原值；与 `report.case_id` 核对一致 |
| 参考集与冻结版本 | `reference_summary`（`total`、`eligible`、`excluded` 及原因与 `derived_from_flag`、`duplicate_of`） |
| 命中判定规则 | `rules`、`coverage`（分子分母、标识/近似/待复核构成） |
| 覆盖率与遗漏率 | `coverage.coverage`、`coverage.coverage_upper_with_review`、`coverage.miss_rate` |
| 逐条命中状态 | `references[]`（`ref_id`、`hit_status`、`first_match`、`matched_by`、`needs_review_candidate`、`identifier_conflicts`） |
| 逐条遗漏与归因证据 | `misses[]`（`ref_id`、`status`、`category`、`category_label`、`evidence`）与 `miss_category_counts` |
| 补检记录与边际收益 | `iterations[]`、`supplement.rounds`、`supplement.effective_queries`、`supplement.idle_queries`、`supplement.duplicate_signatures` |
| 停止补检依据 | `supplement.recommended_stop`（`decision`、`iteration_id`、`reason`、`residual_misses`） |
| 排序/筛选依据 | `query_stats[]`（查询式、字段、时间窗、来源、命中数、新解决条目） |
| 候选文献与来源定位 | `diagnostics.extra_candidates`、各 `mapped_refs`、`excluded_record_hits` |
| 查询来源报错与超时 | `diagnostics.errors[]`（`type=source_error`、`query_id`、`iteration_id`、`source`、`error`）、`query_stats[].status`（`source_error`）与 `source_error`、`queries[].status` |
| 置信度/不确定性 | `coverage.needs_review`、`needs_review_candidate`、`compound_or_unclear` 证据、`diagnostics.warnings/errors`、`quality_review` 不一致与 `unmatched_ids` |
| 对照基线 | `baseline.naive_result_defined` 与 `baseline.verified_reference_denominator` |
| 人工复核对照 | `quality_review`（`agreement_rate`、`agreed`/`disagreed`/`pending_resolved`、`disagreements`、`unmatched_ids`、`coverage_adjudicated`、`coverage_adjudicated_delta`） |
| 工作流回显 | `workflows`（`found`、`executed=false`、`sections[]`） |
| 导入范围 | `import_state`（`present`、`scope`、`sections`、`states[]`） |
| 参考关系图 | `reference_graph`（`nodes`、`edges`、`node_sample`、`edge_sample`、`used_as_reference_list`、`applied=false`） |
| 输入清点与扫描 | `input_sections`、`input_scan`（`scanned[]`、`skipped[]`、`note`；原位解析的显式指针含 `in_place=true`，跳过的指针含 `pointer`） |

若契约要求额外字段（如 `candidates`、`queries`、`uncertainties`、`status`、`change_log`），在 `result.json` 中按原字段名补齐，值从上述路径摘取；不要删除或重命名契约原有键。使用 `result` 子命令时，上表内容已自动落入 `result.json` 对应字段；`contract_fields_status.missing` 列出未覆盖的契约字段名。

## 3. 状态、不确定性与变更记录

- `status` 建议取值：`completed`（全部参考条目已判定且无诊断错误）、`partial`（存在 `needs_review`、`compound_or_unclear`、非法查询、来源报错、缺失字段、复核不一致或使用组织方本地增量导入状态）、`failed`（输入无法解析，写出可读错误说明）。`result` 子命令在存在导入状态或来源报错/非法查询等 `partial` 情形时会自动把 `completed` 降为 `partial` 并写入 `status_reasons`。
- 不确定性至少列出：`needs_review` 条目及候选相似度、`compound_or_unclear` 条目、因材料缺失（无 `indexed_in`/年份/标题）而无法细分的归因、非法查询与告警；来源报错与告警（报错查询以 `{"type": "source_error", "query_id": ..., "source": ..., "error": ..., "note": "来源返回报错/超时，未按正常检索计入空转与停止判断"}` 形式列出）；新增类型：`organizer_local_import_scope`（结论仅限组织方本地增量状态）、`quality_review_disagreement`（人工与自动判定不一致）、`review_band_adjudicated`（待复核被人工裁决）、`quality_review_unmatched_ids`（复核 id 在参考集中不存在）。
- `limitations` 列出本工具边界（不做在线覆盖、全局新颖性、最新发表、全文可得性或撤稿实时状态声明；导入状态仅本地增量范围等）。
- 来源定位保留原始查询编号、来源库、字段范围、时间窗与命中标识符；不要补造未在输入中出现的记录。
- 变更记录只在真实发生修订时追加（时间可用输入材料中的版本号/轮次标识，不编造系统时间）。

## 4. 最小示例（示例，非正式结果）

输入 `normalized_case.json` 含 2 条合格参考、1 条初始查询命中 1 条；运行后 `summary.md` 应显示 `命中 1 / 合格 2，覆盖率 50.00%`，`misses` 含 1 条带 `category` 与 `evidence` 的遗漏。映射到 `result.json` 的骨架（字段名以实际 `output_contract` 为准）：

```json
{
  "case_id": "EXAMPLE-001",
  "status": "partial",
  "coverage": {"eligible": 2, "matched": 1, "coverage": 0.5, "missed": 1},
  "hits": [{"ref_id": "R01", "hit_status": "matched_identifier", "query_id": "Q1"}],
  "misses": [{"ref_id": "R02", "category": "synonym_gap", "evidence": {"pairs": ["..."]}}],
  "supplement": {"recommended_stop": {"decision": "no_supplement_rounds"}},
  "uncertainties": ["R02 归因依赖输入概念词表"],
  "baseline": {"naive_coverage": 1.0, "verified_coverage": 0.5}
}
```

以上骨架数字为虚构示例，必须用实际材料重算。

## 5. 异常处置对照

| 情形 | 工具行为 | 交付时怎么写 |
| --- | --- | --- |
| 缺参考集列表 | `run`/`inspect` 退出码 2，stderr 列出候选键名 | 不写 0% 覆盖率；在 `result.json` 说明缺少参考集、列出已读到的键 |
| 查询式非法 | 记入 `diagnostics.errors` 并跳过该查询，退出码 0 | 状态标 `partial`，说明被跳过的查询与原因 |
| 查询来源超时/限流/无权限（输入显式标注报错） | 记入 `diagnostics.errors`（`type=source_error`），查询状态 `source_error`，不产生“无命中列表”告警，不计入成功查询与空转判定；已返回记录照常匹配 | 状态标 `partial`，在 `uncertainties` 列出报错查询与原因；无返回记录时不当作数据库零命中，不归因为同义词或字段问题 |
| 参考条目缺标题/年份/DOI 非法 | 告警；缺年份/非法 DOI 在归因中记 `identifier_anomaly` | 在不确定性中列出该条目 |
| 待复核条目 | 不计入分子，单列 `needs_review` 与候选证据 | 报告时同时给 `coverage` 与 `coverage_upper_with_review` |
| 无法归类 | `compound_or_unclear` 并给最接近查询 | 如实列为需人工复核，不要硬套原因 |
| 参考集含撤稿/无全文/重复（含标记字段推导） | 排除出分母并单列原因、`derived_from_flag` 与 `duplicate_of` | 分母只写合格条目数，并附排除清单 |
| 补检空转 | `idle` 标记、`idle_queries`、`recommended_stop=stop` | 明确写“补检未新增参考命中，残余遗漏 n 条” |
| 输入不是 UTF-8 或以 BOM 开头 | BOM 可读；非 UTF-8 报可读错误 | 状态标 `failed` 并说明编码问题 |
| 输入 `hits` 是原始 Crossref/EuropePMC 响应或分批导入对象 | 递归收集全部记录并展平（带子容器键的对象须含强标识才按记录收取），修正 `titles` 列表/`authorString`/`issued` | 在 `evidence.query_records` 保留查询式、来源、字段与返回数 |
| `iterations` 仅含轮次汇总，或查询/记录包在 `metadata`/`record`/`request` 包装对象中 | 查询列表按条目得分择优选 `queries`，汇总摘要不遮蔽真实查询；读取字段穿透包装对象并兼容 `article-title`/`dc:title`/`prism:doi`/`pubdate`/`uid`/`authorList` 等别名 | 在 `evidence.query_records` 保留实际查询式、来源、字段与返回数 |
| 同目录/子目录有附带材料 | 默认扫描并合并（角色分类、结构键与命中字段的显式路径指针原位解析并记 `in_place=true`，含 `response_file`/`hits_file`/`result_file`/`results_file`/`records_file` 等；其余按角色挂载、去重），`input_scan` 记录已读/跳过（指针失败带原因与 `pointer`） | 在结果 `input_scan` 说明用了哪些材料；不想扫描时用 `--no-scan` |
| 含质量复核/人工裁决 | 仅将含 `quality`/`review`/`adjudicat`/`audit`/`rubric`/`protocol` 等关键词的段落或工作流同名子段作为人工裁决，生成 `quality_review` 对照（一致率、裁决口径覆盖率与差值），不改自动判定 | 在 uncertainties 中列出不一致与无法对应的 id，不静默改写 |
| 含工作流说明或参考关系图 | 只回显 `workflows`（`executed=false`）与 `reference_graph` 统计（`applied=false`） | 明确写未执行工作流、关系图不参与覆盖率 |
| 含组织方本地增量导入状态 | 无显式查询时作为迭代重放其查询；与显式查询并存时仅按 `query_id` 补全缺少 `hits` 的查询（含 `queries` 状态对象或 `query_id`+`records` 扁平条目，不改写显式命中，补全数见 `inspect.state_hits_merged`）；`import_state.scope=organizer_local_incremental`，结果状态至少为 `partial` | 注明结论仅限组织方本地增量范围，不代表远程实时状态 |
| `output_contract` 是字典或包装对象 | 抽取字段名作为必填字段，跳过元信息键 | 按 `contract_fields_status.missing` 补齐或如实说明缺口 |
| 输入段或结果过大 | 大段以占位说明替代；结果超 120000 字符时按序多级裁剪，记录写入 `output_budget`；顶层未预期异常退出码 2 并写出 `status=failed` 的诚实 `result.json` | 在交付说明中写明被占位/裁剪的段名与原因 |

## 6. 复核

`verify` 会从输入重算整份报告并逐项断言（共 18 项）：与落盘 `report.json` 完全一致、覆盖率算术、参考行与分母一致、参考 id 唯一、遗漏集合等于未命中集合、分类在税表内、证据非空、迭代累计与最终命中一致、分类计数可对账、`quality_review` 对账（计数非负、`agreed + disagreed + pending_resolved == adjudication_count`、`agreement_rate` 与 `coverage_adjudicated` 复算一致）。

若输出目录存在 `result.json`，再追加 10 项结果检查：`result_schema`、`case_id`、覆盖率与遗漏清单同 `report.json` 一致、`status` 合法、`uncertainties` 为列表、`quality_review` 与重算一致、`workflows.executed` 为 false、`import_state` 范围回显一致、`output_budget` 在限额内；输入含 `output_contract` 时再加 1 项 `result_contract_status_recorded`（present + missing 等于必填字段集合），共 11 项。随附虚构示例 `demo` 无 `output_contract`，实跑 `verify` 28 项全部通过（18 + 10）。任何一项失败时退出码为 1，并列出失败项名称；修改输入或重新运行后再复核，不要手改报告数字。
