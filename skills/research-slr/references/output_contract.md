# 输出契约、自检与运行行为

实现位于 `scripts/slr_case.py`（`build_result`）、`scripts/slr_contract.py`（`parse_contract`、`resolve_contract`）、`scripts/slr_report.py`（`verify_result`、`build_report`）、`scripts/slr_util.py`（`slim_result`、`enforce_result_budget`）、`scripts/slr.py`（CLI）。

## 1. 结果文件顶层字段（默认全部输出）

| 字段 | 说明 |
| --- | --- |
| `case_id` | 来自案例 `case_id`/`id`，缺省用文件名（去扩展名） |
| `skill` / `skill_version` | `research-slr` 与版本号 |
| `status` / `status_detail` | `ok` / `partial` / `failed` 与原因 |
| `language` | 案例语言（zh/en） |
| `research_question` | `{text, language, source, is_empty}`；来源 case / task_text / missing |
| `question_breakdown` | PICO/PICOC 拆解 `{question, framework, population, intervention, comparison, outcome, context, study_designs, timeframe, languages, concepts, method, decomposition_status}`；优先取 scope/protocol 的 PICOC 字段，否则启发式拆解问题文本 |
| `executive_summary` | 中英双语确定性执行摘要（计数、纳入、冲突、空白、底线答案与语料边界） |
| `protocol` | 研究问题分解、纳入排除标准（含版本哈希、派生规则、标准清单 `criteria_inventory`、未机器判定条款 `unchecked_clauses`），以及前瞻性方案段落：`version`/`versioning`、`question_breakdown`、`search_plan`、`screening_procedure`、`extraction_form`、`appraisal_plan`、`synthesis_plan`、`human_review_checkpoints` |
| `search_strategy` | 检索式解析结果、命中/未命中、检索覆盖与缺口；含 `concepts`（概念块：`id`/`element`/`boolean`/`synonyms`/`controlled_terms`（`status=proposed_not_verified`）/`intent`）、`database_queries`（PubMed/WoS/Scopus/Embase/CNKI/Google Scholar/generic 完整可粘贴检索式）、`limits`、`validation`（`scope=supplied_corpus_only`、`combined_boolean`、`hits_included`、`misses_included`、`included_recall`、`relaxed`）、`search_date`（离线 `not_executed_offline`, `value=null`） |
| `deduplication` | 去重记录、合并明细、疑似重复 |
| `screening` | 两轮筛选决定、override 与分歧记录、排除原因统计 |
| `prisma` | PRISMA 计数、恒等式与 `included_ids` / `uncertain_ids` |
| `quality_appraisal` | 每条研究的 SLR-Lite 五维评分、等级、权重、依据、暂定标记与 `grade_rationale`；`summary.how_grades_affect_conclusions` 说明权重与置信度规则 |
| `evidence_matrix` | 每条纳入研究的提取字段、缺失字段与证据定位器 |
| `synthesis` | 主张列表（事实/推断/不确定）、摘要（含 `answer_status`/`certainty`）、范围说明与 `answer` 底线答案（`status`/`certainty`/`statement`/`dominant_direction`/`direction_counts`/`supporting_record_ids`/`caveats`/`what_cannot_be_concluded` 等） |
| `confidence` | 证据置信度概览（总体、分布、推断与不确定主张） |
| `conflicts` | 方向性冲突与混合/无效并存冲突 |
| `research_gaps` | 空白清单（仅限所给语料） |
| `constraints` | 约束登记 `[{id, type, constraint, source, effect}]`（案例给定约束 `case_supplied`/`case_input`，以及年份/语言/全文/离线检索/来源不可用/冲突等） |
| `bounded_proposal` | 仅基于所给语料的下一步方案 `{proposal_type, basis, question, evidence_status, proposed_next_steps, not_claimed, approval_gates, supplied_constraints, supplied_scenario}`；存在案例约束时首步为 `constraint_respect` |
| `uncertainty` | 不确定性登记列表与类型统计 |
| `sources` | 输入与产物来源清单 |
| `records` | 规范化后的记录摘要（含筛选结果、合并关系、定位器计数） |
| `materials` | 本地材料摘要 `{files_discovered, discovered_count, fulltext_loaded_ids, extraction_methods, unreadable_fulltext_ids, note}`：发现的 PDF/TXT/HTML/JSON/CSV 文件、成功载入全文的记录、抽取方式（pdftotext/pypdf/fitz/pdfminer/stdlib_zlib/text）与不可读文件记录 |
| `report` | Markdown 综述报告（中文或英文，随案例语言） |
| `verification` | 自检结果 `{ok, checks_total, checks_passed, failed, skipped, checks, method}` |
| `contract` | 契约解析 `{declared, source_path, fields, unresolved_fields, provided_by_override}` |
| `change_log` | 协议叠加、筛选手工覆盖、问题来源、契约补全、预算裁剪等变更记录 |
| `output_budget` | 体积预算诊断 `{budget_bytes, initial_bytes, compact_bytes, trimmed, stages_applied}`；结果超出 200KB 确定性预算时记录生效的裁剪阶段，并在 `change_log` 追加 `output_budget_trimmed` |

## 2. 输出契约解析（`parse_contract` / `resolve_contract`）

- 契约来源：案例中的 `output_contract` / `required_fields` / `required_sections`（字段列表，元素可为字符串或 `{name, required}`）；`overrides.contract_fields` 可补充。字典形式支持 `properties`+`required`、列表键（`required_sections`/`sections`/`fields`/`keys`/`outputs`/`items`/`required_fields`/`mandatory_sections`/`output_sections`/`required_outputs`）与同级字段简写；布尔 `required` 等元数据不会被误当作字段。
- task 文本回退：当 case 未声明契约或声明不完整时，从 task.md 中 `output_contract: {...}` JSON 块（或 `output_contract = {...}`）解析字段，或从标题含 `Output contract` / `输出契约` / `输出字段` / `required output` 的章节解析表格、`- name: desc` 列表、反引号字段行；结果写入 `contract.source`（`case` / `task` / `case+task`）、`contract.source_path` 与 `contract.fields`，并在 `change_log` 记录 `contract_from_task_text`。未解析字段仍按同一规则置 `null`/`partial`。
- 对每个声明字段按如下顺序解析并写入 `contract.fields[]`（`name/required/present/mapped_to/origin`）：
  1. `overrides.contract_fields` 直接提供 → `origin="overrides.contract_fields"`；
  2. 顶层同名键 → `direct`；
  3. 键名规范化（小写、去空格/下划线/连字符）后匹配 → `direct_normalized`；
  4. `CONTRACT_MAP` 同义词表（中英文，如 纳入研究→`evidence_matrix`、未解问题→`research_gaps`、筛选标准→`protocol`、参考文献→`sources`、证据等级→`confidence`、关键发现→`synthesis`、不确定性登记→`uncertainty`、质量评价表→`quality_appraisal` 等）→ `synonym`，并把目标值复制到 `result[name]`；
  5. 点号路径（如 `prisma.included`）→ `dotted_path`；
  6. 关键词模糊别名规则（如 `summary`→`executive_summary`、`research_proposal_draft`→`bounded_proposal`，仅当目标区块已存在）→ `fuzzy_alias`；
  7. 输入案例顶层或 `input/case/task/scenario/proposal/scope/meta` 容器内同名字段（排除规格说明文本）→ `input_case_field`；
  8. 仍未解析 → 顶层写入 `null`，记录 `origin="unresolved_null"` 并列入 `contract.unresolved_fields`。
- 未解析的必需字段会让自检 `contract_fields_present` 失败，最终 `status="partial"`。

## 3. 自检（`verify_result`，15 项）

| id | 检查内容 |
| --- | --- |
| `required_sections_present` | 所有默认顶层区块存在 |
| `case_id_present` | `case_id` 非空 |
| `prisma_identities` | 三条 PRISMA 恒等式成立且 `consistent=true` |
| `prisma_counts_match_rounds` | PRISMA 各计数与实际筛选/去重明细一致 |
| `prisma_flow_consistent` | `prisma.flow` 10 个框的 `n` 与计数一致，框内 `ids`/`by_reason` 与去重、两轮筛选明细及 `excluded_ids` 一致 |
| `included_consistency` | `included_ids` 与纳入记录、证据矩阵、质量评价一致 |
| `decisions_have_reasons` | 每条排除/不确定决定有 `reason_code` 与说明 |
| `dedupe_accounting` | 去重计数与保留/合并明细一致 |
| `screening_round_coverage` | 进入筛选的记录均有对应轮次决定（题目摘要轮 + 全文轮） |
| `quality_totals_and_grades` | 每条评价总分 = 各维度分之和，等级与总分区间一致 |
| `evidence_grounding` | 所有 `quote` 能在所给记录文本对应字段/偏移处逐字匹配 |
| `evidence_unverifiable_declared` | 无法核验的来源已声明并登记不确定性，不静默通过 |
| `include_decisions_bound` | 每条规则引擎 `include` 决定都带非空 `matched_criteria` 与至少一条 `evidence`（证据含可核验引用/定位器），缺失即失败 |
| `contract_fields_present` | 声明契约字段均已解析（`unresolved_fields` 为空） |
| `status_declared` | `status` ∈ `{ok, partial, failed}` |

- `verification.ok = checks_passed == checks_total`；任一失败 → `status="partial"`、`status_detail` 列出失败项。
- `verify` 子命令退出码：0 通过 / 1 自检失败 / 2 文件不可读或结构缺失。

## 4. CLI 行为与退出码

- `slr.py run [<case> [<result.json>]]` 或 `slr.py run --case <case.json> --output <result.json>`（`-o/--output/--out/--input` 均可）`[--work <dir>] [--overrides <json>] [--protocol <json>] [--task <file|text>] [--task-text <text|file>] [--fulltext-dir <dir> ...]`：省略位置参数时默认 `/input/case.json` → `/app/output/result.json`（无 `/app/output` 时为当前目录 `result.json`）；自动读取 `/app/work/overrides.json`、`/app/work/protocol.json`、`/input/task.md`（若存在）；`--fulltext-dir` 可重复，追加材料文件搜索目录；`--task-text` 可传含「研究问题」的文本或路径（文件读取失败且长度>60 或含换行时按内联文本处理）；`--work` 同时写出 10 个工作文件（`protocol.json`、`search.json`、`deduplication.json`、`screening.json`、`prisma.json`、`quality_appraisal.json`、`evidence_matrix.json`、`synthesis.json`、`gaps_uncertainty.json`、`verification.json`）。退出码 0（ok/partial）/ 2（failed）。CLI 在 Windows/重定向管道下也强制 UTF-8 输出。
- 失败结果（`failed_result`）：保持同一套顶层字段（含空的 PRISMA/flow 框、`executive_summary` 字符串、`question_breakdown` 与 `materials` 骨架、`constraints=[]` 与 `bounded_proposal` 骨架），`status="failed"`、`status_detail` 写明异常、`uncertainty` 含 `pipeline_failed`、`verification.checks` 仅含失败的 `case_parsed`，便于上层稳定读取。
- `slr.py verify [<result.json> [<case.json>]]` 校验已有结果（默认 `/app/output/result.json` 与 `/input/case.json`，`--fulltext-dir` 同步材料搜索目录）；`inspect [<case>] [--task FILE] [--fulltext-dir DIR]` 摘要打印（含 `contract_source`、`material_files`、`question_breakdown`）；`demo <dir>` 运行内置合成样例并与 `assets/demo_expected.json` 对比，全部一致输出 PASS 并退出 0。
- 全流程纯标准库、离线、确定性：同一输入与 overrides 产生相同结果（除 `sources` 中路径与生成时间类字段外，所有计数、ID、哈希稳定）。
- 伴随产物：`run` 在 `result.json` 同目录尽力写出 `report.md`、`protocol.md`、`search_strategy.md`、`screening_log.csv`、`evidence_matrix.csv`、`quality_appraisal.csv` 六个独立文件；stdout 摘要的 `artifacts` 列出实际写出的文件名，`demo` 的摘要把文件列表放在 `artifacts.reports`；这些文件名已列入材料发现的 `SKIP_NAMES`，重跑时不会被误当作全文材料。
- 紧凑输出：`result.json` 以单行紧凑 JSON（`separators=(',',':')` 加行尾换行）写出；`inspect`/`run`/`verify` 的 stdout 仅打印 ≤2KB 的紧凑 JSON 摘要（`verify` 含 `ok/checks_passed/checks_total/failed/skipped/checks/output/case`，超长时自动收缩并保留 `case_id`）；异常只输出截短到 ≤240 字符的 `{"ok":false,"error":"..."}`。不要整份打印大输入或 `result.json`，用命令摘要或只读所需顶层键；相同输入的输出逐字节一致，复核用 `verify` 而不必重跑。
- 无损去重（`slim_result`，每次 `build_result` 均执行）：`sources[].locators` 仅删除完全重复的 `(locator, quote, field, stage, purpose)` 条目，保留全部定位器与引文；演示样例 81 个定位器（59 条带引文、20 个 `:provided` 字段定位器）、`sources` 25,320 B、`verified_quotes` 36，紧凑结果 141,580 B（`trimmed=false`）。
- 确定性体积预算（`enforce_result_budget`，`RESULT_BUDGET_BYTES = 200 * 1024`）：以紧凑 JSON 字节数计量；仅当超出预算时按固定 41 阶段顺序裁剪并记录到 `output_budget.stages_applied`。**次要文本/辅助信息优先组（25 阶段）**：`empty_meta_fields_dropped` → `records_slimmed` → `report_capped_12000` → `protocol_plan_slimmed` → `extraction_aux_dropped` → `text_fields_capped_600` → `appraisal_labels_dropped` → `matrix_quality_slimmed` → `values_capped_400` → `report_capped_8000` → `screening_aux_dropped` → `text_fields_capped_400` → `values_capped_240` → `report_capped_5000` → `matrix_locators_dropped` → `extraction_field_dropped` → `text_fields_capped_240` → `values_capped_160` → `appraisal_rationale_dropped` → `synthesis_aux_dropped` → `screening_deep_slimmed` → `sources_meta_slimmed` → `report_capped_3000` → `text_fields_capped_160` → `values_capped_100`。该组只压缩空字段、冗余记录字段、报告 Markdown、方案中重复的逐库检索式与概念块细节、提取辅助键（`matched_terms`/重复 `field` 键）、长文本/数值字段、评价标签、矩阵摘要与重复定位器（`evidence_locators`）、评级理由与来源 meta 等；不缩短引文、不减少来源定位器数量。**证据兜底组（16 阶段，仅在第一组用尽仍超限时执行）**：`quotes_capped_480` → `quotes_capped_320` → `quotes_capped_240` → `sources_locators_capped_24` → `quotes_capped_160` → `quotes_capped_120` → `sources_locators_capped_12` → `locator_aux_dropped` → `quotes_capped_80` → `quotes_capped_60` → `sources_locators_capped_6` → `quotes_capped_30` → `sources_locators_capped_3` → `appraisal_evidence_dropped`（移除各维度证据引用单元，评分/判定/等级仍保留）→ `evidence_matrix_quotes_dropped` → `report_capped_2500`。引文截短时同步改写定位器 `[start:end]`（`start` 不变，`end = start + 新长度`），保持 `verify` 的 `evidence_grounding` 逐字通过；被裁剪时 `change_log` 追加 `output_budget_trimmed`，`stages_applied` 如实列出实际阶段。实测（自造样例，不代表官方评分）：演示样例紧凑结果 141,580 B（`trimmed=false`）；把演示结果预算强制设为 `initial_bytes - 8000` 时仅触发次要文本阶段，81 个定位器与 59 条引文全部保留且 15/15 通过；长文本压力案例（每条含 8 段全文与长摘要）32 条 368,453 → 190,967 B（25 阶段）、40 条 449,122 → 202,453 B（28 阶段，≤200KB）、48 条 529,721 → 215,880 B（30 阶段）与 56 条 610,241 → 244,880 B（30 阶段）在所有阶段用尽后仍如实记录超出预算的 `compact_bytes`；以上案例 `verify` 均 15/15 通过且重复运行逐字节一致。

## 5. 报告与来源

- `report` 为 Markdown：`## 0. Executive summary`（含底线答案）、研究问题、方法（协议版本/流程与检查点、概念块、逐库检索式、语料验证、检索日期诚实标注）、PRISMA 数字与 flow 框、纳入研究表、质量评价（含等级理由与权重对结论的影响）、证据矩阵摘要、综合与置信度、冲突、空白、不确定性、`## 7. Bounded proposal and constraints`、`## 8. Self-verification`、限制声明。独立文件 `report.md`、`protocol.md`（含流程/方案与检索概念）、`search_strategy.md`（概念块与逐库检索式）、`screening_log.csv`、`evidence_matrix.csv`、`quality_appraisal.csv` 与上述内容一致，可单独交付或核对；空白模板见 `references/templates.md`。
- `sources` 列明输入案例、overrides/protocol 文件、发现的本地材料文件、内置 rubric 及派生产物，并含每条记录的 `retrieval_status`/`retrieval_error`；不访问网络、不引用外部数据库。
