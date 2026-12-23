# 输出契约与字段映射

`result.json` 由零参数主命令 `python3 -B scripts/synth.py`（等价 `run /input/case.json /app/output/result.json`）或 `scripts/synth.py run <case.json> <out.json>` 生成，UTF-8 无 BOM，换行 `\n`，键顺序固定，采用确定性紧凑格式（见“输出预算与紧凑序列化”）。`schema.version = "research-synthesis/2.0"`。`scripts/synth.py ingest` 可先把目录或单文件整理为规范化 `case.json`（带 `_ingest` 元数据），`verify` 可对任意草稿或改写的 `result.json` 独立核对。

## 顶层字段

| 字段 | 含义 |
| --- | --- |
| `case_id` | 原样保留输入标识（或 `--case-id` 覆盖值）；输入无标识时为 `unknown` 并记录在 `changes` |
| `status` | `complete`（全部子问题有证据、无失败来源、无冲突且无空白）/`partial`（有结果但有冲突、空白、失败来源或缺契约字段）/`insufficient`（无任何可用证据） |
| `research_question` | 问题原文、`raw_question_present` 与抽取出的范围槽位 `slots` |
| `output_contract` | 输入 `output_contract` 的保留；其每个键值同时原样复制到顶层 |
| `schema` | 名称、版本、必需顶层字段、枚举、ID 模式、证据不变量、会计恒等式与离线声明 |
| `run_meta` | 版本、离线/确定性/仅标准库标记、`fabricated_sources=false`、记录与证据计数、时间窗、`ingest` 摘要 |
| `task_profile` | 问题语言、概念与结局指标族、任务类型、交付物（`synthesis/protocol/trend/bounded_proposal`）、候选与约束是否提供 |
| `decomposition` | `sub_questions[]`（`SQ1..`、维度、依赖、检索词、回答状态）、`slots`、`assumptions[]` |
| `search_plan` | `queries[]`、`waves[]`、`stop_conditions[]`、`budget` |
| `tool_ledger` | `steps[]`（`ST-001..`：step/tool/status/summary/counts/handling）与 `ingested_log` |
| `evidence_matrix` | `evidence[]`（`EV-001..`，逐字引文与定位）与 `excluded[]`（排除/失败/重复来源及理由） |
| `protocol` | 前瞻筛选协议：PICOT、检索策略、纳排标准、抽取表、质量评价、筛选日志、PRISMA 计数、偏差、8 个必需章节 |
| `conflicts` | 冲突组（`CF-001..`）：指标族、类型、双方证据 ID、范围因素、定量比较与固定处置 |
| `synthesis` | `claims[]`（`CL-001..`）、`summary`、`epistemic_breakdown`、状态/强度分布、`bounded_statement` |
| `review` | 结构化综述：主题、结局主题、方法对比、共识与分歧（`consensus_and_disagreement`）、研究议程、章节、叙述与边界说明 |
| `trend` | 年度序列、观察/缺失年份、指标族趋势、方向与基准；不插值 |
| `bounded_proposal` | 约束、候选、逐项检查、可行性判定、唯一推荐（若有）与有界声明 |
| `gaps` | `GAP-001..`：类型、子问题、依据、计数与相关检索式 |
| `uncertainty` | 无法确定项、局限、假设、失败来源、外部工具失败、重复记录、缺失契约字段、离线声明 |
| `verification` | 独立 `verify` 摘要：`ok`、`errors`、`error_count`、`checks`、`passed_checks`、`version` |
| `output_budget` | 输出预算记录：`limit_bytes`、`truncated`、`steps[]`（本轮生效的确定性压缩步骤与计数）、`final_bytes`（写出文件字节数）、`limit_met`（压到最简可校验形态仍超限时为 `false`，此时保留最简形态） |
| `changes` | 读取、缺省、去重、规范化、降级、覆盖等变更记录 |

## 枚举与结构约束

- `status`：`complete` / `partial` / `insufficient`。
- 证据 `direction`：`supports` / `contradicts`；证据含 `quote`、`char_start`、`char_end`、`locator`、`sub_question_ids`、`source_id`、`orig_id`、抽取出的 `metric`/`value`/`unit`/`ci_low`/`ci_high`/`sample_size`/`study_design`/`population`/`year` 等字段（抽不到为 `null`）。预算裁剪时引文可截为原文前缀并标 `quote_truncated: true`（见下节）。
- 结论 `status`：`supported` / `conflicting` / `insufficient_evidence`；`strength_grade`：`high` / `moderate` / `low` / `very_low` / `none`；`claim_type`：`material_fact` / `inference` / `insufficient`。每条结论有 `evidence_ids`、`citations[]`（含 `evidence_id`、`source_id`、`quote`、`char_start`、`char_end`、`locator`；预算裁剪后可省略 `quote`，此时继承对应证据行的引文与截断标记，仍保留 `evidence_id/source_id/char_start/char_end/locator/span_verified`）、`strength_basis`、`consistency`、`conflict_ids`、`gap_ids`。
- 冲突 `kind`：`direction`、`direction+ci_non_overlap`（同向但置信区间不相交）、`direction+different_effect_measures` 等；`handling` 固定为 `both_presented_unresolved`；记录 `supporting_evidence_ids`、`contradicting_evidence_ids`、`scope_factors`、`scope_detail` 与 `quantitative_comparison`（含 `any_ci_disjoint`）。
- 空白 `type`：`retrieval_gap` / `no_quantitative_gap` / `source_unavailable_gap` / `candidate_data_gap` / `temporal_coverage_gap`，每条有 `basis` 与 `counts`。
- 方案 `feasibility`：`within_constraints` / `violates_constraints` / `needs_verification` / `unverified_no_constraints`；`recommended_id` 只能指向 `within_constraints` 候选，否则为 `null`；无法计算的约束标 `evaluable=false` 并影响候选判定。
- 记录决策 `decision`：`included` / `excluded` / `failed` / `duplicate`；会计恒等式 `total_records == included + excluded_by_criteria + failed_sources + duplicates_removed`；PRISMA `balanced` 必须为真。
- 协议 `required_sections` 固定为：`picot_frame`、`search_strategy`、`screening_criteria`、`extraction_form`、`quality_appraisal`、`screening_log`、`prisma_counts`、`deviations`；`prospective` 必须为 `true`。
- ID 模式：`SQ\d+`、`Q\d+`、`EV-\d{3}`、`CF-\d{3}`、`CL-\d{3}`、`GAP-\d{3}`、`TH-\d{3}`、`AG-\d{3}`、`E\d+`（错误引用）。

## 原契约字段保留规则

1. 若 `output_contract` 是对象：每个键值原样复制到顶层（标量/列表/嵌套对象不改写）；原对象仍保留在 `output_contract` 中。若与保留字段同名，仍按契约值保留顶层键，原框架字段在 `changes` 说明。
2. 若对象中存在 `required` / `required_fields` / `fields` 的字符串数组，把其中尚未出现的名字补为 `null` 顶层占位，并在 `uncertainty.missing_contract_fields` 登记。
3. 若 `output_contract` 是字符串或数组，原样保存在 `output_contract`，数组中的字段名同样补 `null`。
4. 输入 `case.json` 的 `case_id`（或 `id/caseId/challenge_id`）写入顶层 `case_id`；`--case-id` 可显式覆盖并在 `changes` 记录。

## ID 与排序

- 来源 `S1..Sn`（`orig_id` 保留原 ID）；段落 `S1P2` 或原 `segment_id`，`locator` 保留 page/section/para/record。
- 子问题 `SQ1..`；检索式 `Q1..`；工具步骤 `ST-001..`；证据 `EV-001..`；冲突 `CF-001..`；结论 `CL-001..`；空白 `GAP-001..`；主题 `TH-001..`；议程 `AG-001..`。
- 排序：证据按来源顺序、段内字符偏移升序；结论按子问题编号；冲突按最小证据序号；主题按子问题顺序。

## 输出预算与紧凑序列化

- 序列化：顶层每个键一行、顶层列表每元素一行、嵌套对象逐键一行、其余用紧凑分隔符；无时间戳，同输入两次运行字节一致。
- 预算：默认 `limit_bytes=150000`（输入 `config.output_budget` 可覆盖；非法或小于 20000 时回退默认）。仅当按写出格式计超过 `limit - 800` 字节时置 `output_budget.truncated=true`，按固定顺序执行并记录 `steps`：
  1. `shorten_free_text`：截短综述叙述、结论 `statement`/`strength_basis`、空白、冲突摘要、协议与台账等自由文本（主题摘要同步按 `_shorten(statement, 260)` 重算）；
  2. `quote_limit`（依次 200/120/80/48 字符）：把证据行引文截为原文前缀加 ` [truncated]`，标 `quote_truncated: true`，并同步到 `citations`；
  3. `drop_optional_evidence_fields`：去掉机制/边界/局限等可选扩展字段；
  4. `compact_citations`：去掉引用副本中可由证据行还原的冗余键；
  5. `slim_aux_sections`、`slim_trend`、`slim_review_deep`、`slim_conflicts_deep`、`slim_evidence_core`、`slim_misc_deep`、`slim_citations_deep`：逐级精简辅助小节，趋势定量行改存证据 ID，删去可选副本字段；`slim_citations_deep` 后引用副本不再带 `quote`。
- 始终保留：`research_question` 子树、`output_contract` 原键值、`tool_ledger.ingested_log`、失败来源及 `reason`、会计/PRISMA 计数、`verification` 与全部回链及校验必需字段。四个内置样例在默认预算内，不触发任何压缩步骤。

## verify 检查项

`verify <result.json> --case <case.json>` 独立读取两份文件，重新计算并逐项核对：

1. `case_id` 与输入一致；`output_contract` 全部原键存在且值未变，缺失 `required_fields` 有 `null` 占位并登记；顶层结构与 schema 版本、枚举合法。
2. 每条证据的 `quote` 在对应段落文本 `[char_start, char_end)` 处逐字一致；若标 `quote_truncated: true` 且以 ` [truncated]` 结尾，则校验原文区间以该引文前缀开头且区间长于前缀；`citations` 省略 `quote` 时继承证据行引文并做同样校验；`locator` 与 `sub_question_ids` 有效；失败来源未被当作证据。
3. 每条结论 `evidence_ids` 非空且存在（`insufficient_evidence` 可仅含支撑性/缺失说明），`citations` 与证据 ID 一一对应且引文区间一致；`status`、`strength_grade`、`claim_type` 与证据方向/冲突/数量一致。
4. 每个冲突组至少两条证据、同时包含支持与矛盾侧、`handling` 正确、`kind` 与 `quantitative_comparison.any_ci_disjoint` 一致，冲突证据全部在矩阵中且没有被结论单边消解。
5. 会计恒等式与 PRISMA 计数平衡；筛选日志与纳入/排除/失败/重复一致；协议 `prospective=true` 且 8 个必需章节完整。
6. 每个空白有 `counts` 与 `basis`，计数与证据矩阵/候选缺失字段的实际数量一致；`temporal_coverage_gap` 与缺失年份一致。
7. `review.themes` 与对应子问题结论的 `status`、`strength_grade`、`evidence_ids`、`conflict_ids` 及摘要一致；`trend` 年度行与来源年份一致。
8. `bounded_proposal` 的约束、逐项检查、候选可行性、`recommended_id` 与摘要一致；不得推荐违规或待核实候选。
9. `status` 与规则一致；`verification.ok` 与实际错误数一致。

失败项写入 `verification.errors`，退出码 1；全部通过退出码 0。
