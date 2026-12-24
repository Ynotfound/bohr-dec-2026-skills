# 输出契约与字段映射

`result.json` 由 `scripts/synth.py run <case.json> <out.json>` 生成（省略路径时默认 `/input/case.json` → `/app/output/result.json`，环境变量 `RS_CASE` / `RS_OUT` 可覆盖），UTF-8 无 BOM，换行 `\n`，键顺序固定，缩进 2 空格的确定性 JSON。`schema.version = "research-synthesis/2.0"`。`scripts/synth.py ingest` 可先把目录或单文件整理为规范化 `case.json`（带 `_ingest` 元数据），`verify` 可对任意草稿或改写的 `result.json` 独立核对。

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
| `synthesis` | `direct_answer`（`short_answer`、`key_findings[]`、`conflict_summary[]`、`gap_summary[]`、`recommended_id`、`bounded_statement`、`usage_note`、`evidence_rows`、`sources_included`）、`claims[]`（`CL-001..`）、`summary`、`epistemic_breakdown`、状态/强度分布、`bounded_statement` |
| `review` | 结构化综述：主题、结局主题、方法对比、共识与分歧、研究议程、章节、叙述与摘要；`executive_summary` 等同 `synthesis.direct_answer.short_answer`，`narrative`/`abstract` 以其开头 |
| `trend` | 年度序列、观察/缺失年份、指标族趋势、方向与基准；不插值 |
| `bounded_proposal` | 约束、候选、逐项检查、可行性判定、唯一推荐（若有）与有界声明 |
| `gaps` | `GAP-001..`：类型、子问题、依据、计数与相关检索式 |
| `uncertainty` | 无法确定项、局限、假设、失败来源、外部工具失败、重复记录、缺失契约字段、离线声明 |
| `verification` | 独立 `verify` 摘要：`ok`、`errors`、`error_count`、`checks`、`passed_checks`、`version` |
| `output_budget` | 输出预算记录：`limit_bytes`、`truncated`、`steps[]`、`final_bytes`、`limit_met`（若输入契约恰有 `output_budget` 字段则改存 `output_guard`） |
| `changes` | 读取、缺省、去重、规范化、降级、覆盖等变更记录 |

## 枚举与结构约束

- `status`：`complete` / `partial` / `insufficient`。
- 证据 `direction`：`supports` / `contradicts`；证据含 `quote`、`char_start`、`char_end`、`locator`、`sub_question_ids`、`source_id`、`orig_id`、抽取出的 `metric`/`value`/`unit`/`ci_low`/`ci_high`/`sample_size`/`study_design`/`population`/`year` 等字段（抽不到为 `null`）。
- 结论 `status`：`supported` / `conflicting` / `insufficient_evidence`；`strength_grade`：`high` / `moderate` / `low` / `very_low` / `none`；`claim_type`：`material_fact` / `inference` / `insufficient`。每条结论有 `evidence_ids`、`citations[]`（含 `evidence_id`、`source_id`、`quote`、`char_start`、`char_end`、`locator`、`span_verified`；`quote` 必须与对应证据行逐字一致）、`strength_basis`、`consistency`、`conflict_ids`、`gap_ids`。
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

## 来源文件引用

来源对象未含内嵌文本/分段、但含相对文件引用键 `file`/`path`/`filename`/`source_file`/`local_path`/`file_path`/`text_file` 时，`run`/`verify`/`inspect` 以案例文件所在目录为基准（API 可用 `base_dir` 传入）加载：

- 支持 `.txt/.md/.markdown/.csv/.tsv/.htm/.html/.json/.jsonl`，最多读取 4,000,000 字节；HTML 去除 `script/style` 与标签并反转义实体；JSON 优先取内嵌文本/分段并补充 `title/year/doi/venue/population/design` 等缺失元数据；JSONL 每行一个文本分段。
- 成功时定位写入 `locator.file`（仅文件 basename），元数据仅记录 `_referenced_file`（basename），结果不回写完整路径。
- 失败原因：`pdf_text_not_extracted`（PDF 离线不抽取正文）、`referenced_file_not_found`、`unsupported_file_reference`（绝对路径、盘符或 `..` 越界）、`unsupported_file_extension`、`empty_referenced_file`、`referenced_file_unreadable`、`referenced_file_unresolved`（未提供案例目录）；这些来源进入 `failed`/`source_unavailable_gap`，不参与证据抽取。

## ID 与排序

- 来源 `S1..Sn`（`orig_id` 保留原 ID）；段落 `S1P2` 或原 `segment_id`，`locator` 保留 page/section/para/record。
- 子问题 `SQ1..`；检索式 `Q1..`；工具步骤 `ST-001..`；证据 `EV-001..`；冲突 `CF-001..`；结论 `CL-001..`；空白 `GAP-001..`；主题 `TH-001..`；议程 `AG-001..`。
- 排序：证据按来源顺序、段内字符偏移升序；结论按子问题编号；冲突按最小证据序号；主题按子问题顺序。
- 顶层键顺序：`case_id` 首位；`output_contract` 后紧跟契约键值；决策字段 `summary`/`synthesis`/`review`/`conflicts`/`gaps`/`bounded_proposal` 位于 `evidence_matrix`/`decomposition`/`search_plan` 之前；`verification`/`output_budget` 位于末尾。

## 输出预算与兜底

- 序列化：缩进 2 空格的确定性 JSON（UTF-8 无 BOM，LF 换行），无时间戳，同输入两次运行字节一致。
- `output_budget`：默认 `limit_bytes=700000`（按写出文本字节计；输入 `config.output_budget` 可覆盖，非法或小于 20000 回退默认），记录 `truncated`、`steps[]`、`final_bytes` 与 `limit_met`。四个内置样例与常见多来源案例不触发裁剪。
- 仅当结果超过 `limit_bytes - 800` 时按固定顺序压缩可选细节并记录 `steps`：缩短过长自由文本（综述叙述、结论/空白/冲突摘要、协议与台账摘要等，主题摘要随结论 `statement` 同步；含 `direct_answer.short_answer` 1200 字符、`key_findings[].finding` 220、`conflict_summary[].summary` 220、`gap_summary[].statement` 200 与 `suggested_next_step` 140、`review.executive_summary` 1200，字段本身始终保留）→ 精简辅助小节与可选副本字段 → 趋势定量行改存证据 ID → 去掉引用副本中可还原的冗余键 → 去掉可选证据扩展字段。**证据行与 `citations` 的完整逐字 `quote` 及 `char_start/char_end` 永不截断、永不省略**，`verify` 始终按原文逐字校验。
- 始终保留：`research_question`、`output_contract` 原键值、`tool_ledger.ingested_log`、失败来源及 `reason`、会计/PRISMA 计数与全部校验必需结构。`limit_met=false` 表示压到最简可校验形态仍超限（如实标注并保留最简形态）。
- 意外异常兜底：`run` 捕获非 `SynthError` 异常时写出 `status=insufficient`、`verification.ok=false`、`error{stage,type,message,note}` 的诚实兜底结果，顶层复制 `output_contract` 原字段，错误文本中的本机路径替换为 `<path>`，退出码 1。

## verify 检查项

`verify <result.json> --case <case.json>` 独立读取两份文件，重新计算并逐项核对：

1. `case_id` 与输入一致；`output_contract` 全部原键存在且值未变，缺失 `required_fields` 有 `null` 占位并登记；顶层结构与 schema 版本、枚举合法。
2. 每条证据的 `quote` 在对应段落文本 `[char_start, char_end)` 处逐字一致；每条结论 `citations` 必须带与证据行相同的 `quote`、`char_start`、`char_end` 与 `locator` 并再次回读原文校验（不省略、不做前缀放宽）；`locator` 与 `sub_question_ids` 有效；失败来源未被当作证据。
3. 每条结论 `evidence_ids` 非空且存在（`insufficient_evidence` 可仅含支撑性/缺失说明），`citations` 与证据 ID 一一对应且引文区间一致；`status`、`strength_grade`、`claim_type` 与证据方向/冲突/数量一致。
4. 每个冲突组至少两条证据、同时包含支持与矛盾侧、`handling` 正确、`kind` 与 `quantitative_comparison.any_ci_disjoint` 一致，冲突证据全部在矩阵中且没有被结论单边消解。
5. 会计恒等式与 PRISMA 计数平衡；筛选日志与纳入/排除/失败/重复一致；协议 `prospective=true` 且 8 个必需章节完整。
6. 每个空白有 `counts` 与 `basis`，计数与证据矩阵/候选缺失字段的实际数量一致；`temporal_coverage_gap` 与缺失年份一致。
7. `review.themes` 与对应子问题结论的 `status`、`strength_grade`、`evidence_ids`、`conflict_ids` 及摘要一致；`trend` 年度行与来源年份一致。
8. `bounded_proposal` 的约束、逐项检查、候选可行性、`recommended_id` 与摘要一致；不得推荐违规或待核实候选。
9. `status` 与规则一致；`verification.ok` 与实际错误数一致。

失败项写入 `verification.errors`，退出码 1；全部通过退出码 0。
