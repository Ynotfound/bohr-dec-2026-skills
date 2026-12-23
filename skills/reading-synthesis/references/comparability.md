# 可比性判定、冲突归因与输出契约

本文件描述 `scripts/rs_synth.py` 与 `scripts/rs_verify.py` 的判定规则，以及 `result.json` 的字段含义。字段抽取与单位归一见 `fields.md`。

## 1. 可比性维度

| 维度 | 类型 | 比较对象 | 判定 |
| --- | --- | --- | --- |
| `task` | 硬阻断 | 归一后的任务动作族（degradation/adsorption/…） | 不同即 `noncomparable` |
| `target` | 硬阻断 | 归一后的目标物（mb/mo/rhb/cr6/…） | 不同即 `noncomparable`（不同染料/污染物不合并） |
| `metric_family` | 硬阻断 | 指标族（removal_efficiency / rate_constant / adsorption_capacity / …） | 不同即 `noncomparable` |
| `unit` | 硬阻断 | 主指标归一后的单位（percent / min^-1 / mg/g / mg/L） | 不同即 `noncomparable`（不跨量纲比较） |
| `dataset` | 硬阻断 | 数据/介质族与版本（di_water / municipal_wastewater / batch …） | 一方已报告且不同（含版本不同）即 `noncomparable`；一方缺失记为条件性差异 |
| `metric_term` | 软维度 | 指标术语（degradation / removal / decolorization …） | 同族不同术语：记录差异，阻断直接合并 |
| `material` | 软维度 | 归一后的材料/对象（zno / tio2 / g-c3n4 …） | 不同或一方缺失 → 条件性可比 |
| `conditions` | 软维度 | pH、温度、浓度、投加量、时间（五个数值子维度）与光源/能量（`energy`，比较 lamp/power_w/cutoff_nm） | 任一子维度超出容差 `divergent`；温度缺失记为条件性差异；光源一方缺失记为 `unreported`/条件性差异 |
| `method` | 软维度 | 归一后的方法/路线关键词 | 不同 → 条件性可比 |
| `baseline` | 软维度 | 归一后的对照（tio2_p25 / zno / none …） | 不同 → 条件性可比 |
| `budget` | 软维度 | 币种与数值 | 不同或未报告 → 仅记录，不参与池化决策 |

容差（可由 workorder 的 `tolerances` 覆盖）：相对容差 `relative = 0.10`（条件数值与预算），`ph = 0.3` 绝对容差，`temperature = 2.0 °C` 绝对容差。预注册的容差随结果写入 `comparability.tolerances` 与 `comparability.dimension_rules`。

未报告（unreported）从不插值：
- 双方都未报告 → 维度记为 `aligned`（both null）。
- 仅一方未报告 → 硬维度记为 `core_unreported` 并降级为 `insufficient_data`（若因此无法判可比）；软维度记为条件性差异 `unreported`，写入对应分组 `caveats`。
- 仅 `dataset` 双方都未报告时按“未报告”处理并记 caveat；一方已报告、一方缺失则视作条件性差异。

## 2. 文档对状态（`comparability.pairs[]`）

每个无序文档对输出 `{pair: "A|B", docs: [A, B], status, blocking, soft_divergent, core_unreported, unreported, dims: {task, material, target, metric_family, metric_term, unit, dataset, conditions, method, baseline, budget}}`。

| 状态 | 含义 | 是否进入定量池化 |
| --- | --- | --- |
| `poolable` | 全部硬维度与软维度对齐（或软维度未报告但已记 caveat） | 是（仅同一可池化团内） |
| `comparable_with_conditions` | 硬维度对齐，但至少一个软维度差异/条件性差异 | 否；保留在矩阵、结论对齐与冲突归因中 |
| `noncomparable` | 至少一个硬维度差异（task/target/metric_family/unit/dataset） | 否 |
| `duplicate` | 同一 `study_key` 的版本或副本 | 否；规范版本参与综合，副本保留在矩阵 |
| `insufficient_data` | 核心字段缺失导致无法判断可比性 | 否 |

`dims.conditions.details` 对 ph、temperature、concentration、dosage、time 分别给出 `{status, a, b, note}`，其中 `a`/`b` 为 `{value, unit, raw, raw_unit, para, ev}`，可据 `ev` 回到原文。`comparability.summary` 统计各状态数量、`n_documents`、`n_usable`、`n_active`、`n_poolable_groups`、`n_pooled_metrics`、`n_noncomparable_pairs`、`n_duplicate_docs`、`documents_without_core_fields`（无核心字段的文档 ID 列表）；`comparability.comparable_clusters` 按 `{task, target, metric_family}` 聚合可比子集与差异维度，供“只在可比子集内比较”的叙述使用。

## 3. 重复与版本（`comparability.excluded[]`）

- `study_key` 取文档的 `study_id`；缺省时取归一化标题（去标点、小写）。共享 `study_key` 的文档只让规范版本进入综合与结论对齐。
- 规范版本：版本号更高者（`v2 > v1 > 无版本`）；同版本取先加载者。另一份记为 `duplicate`，`relation` 为 `older_version`、`newer_version` 或 `same_version_copy`。
- `value_check` 比较两版的主指标与方向：`{canonical_value, duplicate_value, canonical_unit, duplicate_unit, polarity, value_differs, direction_differs}`；任一不同则 `discrepancy: true`，生成高优先级人工复核条目（`HR01` 等）与 `version_conflict` 冲突记录（如 `C02`），并提示先核对版本再引用数值。
- 两个版本都完整保留在 `comparison_matrix` 中（`role` 标注 canonical/version_duplicate），便于逐格对照。

## 4. 可池化组与定量综合（`comparability.groups[]`、`synthesis.quantitative_synthesis`）

- 组（`G1`…）是 `poolable` 文档对的极大团：组内每一对都必须为 `poolable`，且成员必须是规范版本（非 duplicate）。每个组记录 `members`、`shared`（task、material、target、metric、unit、dataset）、`caveats` 与 `pooled`。
- 每个 `(metric_family, unit)` 生成一条池化统计 `P1`…：`n`、`mean`、`min`、`max`、`members`（含 `source_document_id`、原始值、归一值、`evidence_id`、`paragraph_id`）、`formula`、`caveats`、`is_inference: true`。均值用 Decimal 算术，`verify` 会按成员逐项重算。
- 规则：`poolable` 之外的状态一律不池化；不同数据集、不同染料、不同指标族或不同单位永不合并。没有任何可池化组时，`quantitative_synthesis.performed` 为 `false`，单篇数值只作为原文主张报告。
- 未进入任何组的文档列入 `comparability.not_pooled[]`：`{source_document_id, reasons: [{with, status, blocking, soft_divergent, core_unreported}], evidence_refs, note, is_retained_in_matrix: true}`。
- `caveats` 记录组内软维度缺口或差异，例如 `budget unreported for: ...`、`temperature unreported for: ...`、`baseline differs: ...`、`dataset unreported for: ...`、`conditions differ: ...`。
## 5. 结论一致性与冲突归因（`conclusion_alignment`、`conflicts`）

- 主题按目标物（`mb`、`mo` 等）分组；只对规范版本（active）计算。每篇的立场取自 `direction` 单元格 `{polarity, strength}`。
- 主题关系 `relation`：
  - `single_study`：只有一个独立研究，不给出一致/冲突判断。
  - `conflict`：同主题内同时存在 positive 与 negative 强/中极性。
  - `consistent`：所有成员极性相同（或 neutral 一致）。
  - `partial`：极性不完全一致但不构成正负对立（如含 mixed/neutral/unstated）。
  - `partial_same_direction_context_differs`：方向相同，但硬度量或条件存在差异（如材料/条件不同），给出一致但带上下文限定的判断。
- 冲突记录（`C01`…，类型 `conclusion_conflict`）：`topic`、`docs`、`positive`、`negative`、`pairs[]`（每对给出双方 polarity/strength/evidence 与 `attributions[]`，维度含 `material`、`conditions`（子维度 ph/temperature/concentration/dosage/time）、`baseline`、`dataset`、`method`、`budget`、`metric_term`）、以及跨对聚合的 `attributions[]`（`label`、`status` divergent/aligned/unreported、`values` 对齐各文档、`subdimensions`、`detail`、`evidence_refs`）。
- 每条冲突还带：
  - `juxtaposed_evidence[]`：把对立或冲突各方的逐字证据并排放在同一数组，便于直接对照；每项 `{source_document_id, paragraph_id, quote, evidence_id}`，有页码时带 `page`，结论冲突时另带 `polarity`、`strength`（`evidence_refs` 仍保留完整引用列表）。
  - `attribution_dimensions`：已识别差异来源的排序维度名列表（与 `attributions[].dimension` 一致），用于快速判断“冲突是否可解释”。
- `version_conflict`（如 `C02`）：同一研究不同版本的数值或方向不一致，`topic: document_version`，`attributed: true`（归因到版本差异），`attribution_dimensions: ["document_version"]`。
- 每条冲突都带 `attributed`（是否已定位差异来源），并生成“核对冲突归因”的人工复核条目（`HR02` 等）：未归因的结论冲突为 high，已归因的为 medium。

## 6. 原文主张 vs 综合推断

- `synthesis.claims_from_papers[]`：只转述原文，`is_inference: false`。`kind` 为 `primary_value`（主指标数值）、`conclusion`（结论句）、`limitation`（局限句）；带 `source_document_id`、`paragraph_id`、`quote`、`evidence_id`、`source_role`（active/canonical/version_duplicate）。
- `synthesis.cross_document_inferences[]`：`is_inference: true`，每条带 `kind` 与 `based_on`（证据 ID 列表）。`kind` 包括 `pooled_statistic`（组内池化统计，引用 `pooled_id`/`group_id`）、`conclusion_relation_cross_check`、`conflict_attribution`、`context_separation`（不可比项被排除的理由）、`topic_separation`（不同主题不合并为总排名）。
- `synthesis.not_supported[]` 明确列出被拒绝的推断：跨不同染料/数据集/材料/指标池化、把版本副本当作独立重复、无可池化组时报告池化均值、把不同目标物合成一个总排名。
- `synthesis.inference_vs_claim_rule` 与 `field_definitions` 一起写入结果，说明两种标记的边界。

## 7. 输出契约适配（`contract_mapping`、`contract_gaps`）

- 工具始终写出全套规范字段：`case_id`、`status`、`status_reason`、`task_summary`、`inputs`、`field_definitions`、`comparison_matrix`、`comparability`、`conclusion_alignment`、`conflicts`、`synthesis`、`evidence`、`unreported`、`uncertainty`、`human_review`、`change_records`、`annotations_rejected`、`update_lineage`（普通 `run`/`auto` 为 `null`，`update` 子命令写入血缘对象）、`multi_document_comparison`、`verification`、`divergences`、`coverage`、`cross_document_summary`、`contract_mapping`、`contract_gaps`。
- `output_contract` 解析（`rs_io.parse_contract_field_names`）：支持对象键列表、字段名列表、`[{"name"|"field"|"key"|"id": ...}]` 对象列表、嵌套 `{"output_contract": {...}}`（其余键均为元信息时解包）、只含 `required`/`fields`/`required_fields`/`sections`/`keys`/`outputs`/`items`/`columns`/`required_keys`/`must_include` 等清单键的对象，以及字符串中内嵌的 JSON 片段；`format`、`description`、`schema_version` 等元键不算字段。
- `task.md` 契约自动提取（`rs_io.extract_task_md_contract` / `apply_task_md`）：`load_all` 自动读取 workorder 同目录的 `task.md`/`TASK.md`（`auto` 读输入目录），也支持 `--task-md` 指定。提取 `output_contract`：内联 JSON、```` ```json ```` 代码块、以及“输出契约/输出要求/输出字段/output contract/deliverable/交付格式/返回 JSON”标题下的字段项目符号或 JSON；找到的字段并入 `wo.output_contract`（不覆盖已有键）。`case_id` 从 `case_id: ...` 或 `案例编号：...` 提取，仅在工作单没有显式 `case_id` 时采用（`case_id_source: task_md`），显式工作单值优先。结果写入 `inputs.task_md = {file, excerpt, contract_fields_found}`。
- 逐字段映射：同名或规范化同名（`match: exact`）直接对应；别名表（`match: alias`）如 `comparison_table`/`matrix` → `comparison_matrix`、`method_matrix` → `comparability`、`conflicts`/`conflict_analysis` → `conflicts`、`sources`/`evidence_locations`/`evidence_cards` → `evidence`、`five_section_report`/`report_md`/`summary_of_findings`/`integrated_summary` → `cross_document_summary`、`limitations`/`uncertainty_notes`/`caveats` → `uncertainty`、`review_checklist` → `human_review`、`run_log`/`change_log` → `change_records`、`status_notes` → `status_reason`、`missing_items`/`missing_fields` → `unreported`、`coverage_summary`/`completeness`/`field_coverage` → `coverage`、`divergence_report` → `divergences`、`lineage` → `update_lineage`、`caseid` → `case_id`；关键词归类（`match: fuzzy`，如 `comparability_assessment` → `comparability`、`evidence_trace` → `evidence`、`update_from_...` → `update_lineage`、`five_section_*` → `cross_document_summary`）复制同一对象。
- 同步顺序：`cross_document_summary` 在契约适配前先构建一次，状态重定（契约缺口/被拒标注/无核心字段文档触发降级）后再重建；`change_records` 生成后，所有映射到别名/模糊字段的值再按最终结果刷新一次（包括 `cross_document_summary` 映射字段、`run_log`、`status_notes` 等）；`update` 运行时会先写回 `update_lineage` 再同步到映射的契约字段。
- 无法归类的字段写成 `null` 并登记到 `contract_gaps` 与 `contract_mapping.gaps`、中优先级人工复核清单，`status` 降为 `partial`，绝不编造内容。
- `result.json` 的机器契约：UTF-8、`\n` 换行、`json.dumps(..., ensure_ascii=False, indent=2)`，键序固定；同一输入重复运行逐字节一致。
## 8. 状态语义（`status` / `status_reason`）

| status | 触发条件 |
| --- | --- |
| `success` | 至少 2 篇可用文档、至少 2 个独立研究，且无被拒标注、无契约缺口、无 needs_text/空段落/乱码文档，且不存在无核心字段文档（`documents_without_core_fields` 为空） |
| `partial` | 已产出完整结构但存在下列任一问题：被拒标注、契约缺口、PDF 待提取或空文档、某文档无段落、检测到乱码/替换字符、存在无核心字段文档（`possibly_off_topic`，可能离题或格式不支持）、未抽到任何数值（仅定性） |
| `insufficient_corpus` | 可用文档不足 2 篇，或全部文档同属一个研究/版本 |
| `failed` | 没有加载到任何文档，或所有文档都没有可读取的段落 |

“无核心字段文档”指有段落且属于 active 规范版本，但 `task`/`material`/`target`/`value`/`direction` 五项均未抽到的文档；它同时进入 `uncertainty`（`kind: possibly_off_topic`）、中优先级 `human_review` 与 `cross_document_summary.gaps`，并使状态降为 `partial`。

诚实状态约束（由 `verify` 的 `honest_status_consistent` 检查）：`success` 不得与 needs_text/空段落/乱码文档、契约缺口、被拒标注或少于 2 篇文档并存；`failed` 不得在已有文档加载出段落时出现；`status_reason` 必须非空；`multi_document_comparison.performed=true` 时状态不能是 `failed` 或 `insufficient_corpus`。

`auto` 子命令遇到缺失/坏 JSON 工作单、空输入目录、仅 `task.md` 等任何输入错误时，都会写出结构完整、状态为 `failed` 且 `status_reason` 说明原因的 `result.json`（含 `contract_gaps`、`uncertainty[].kind=pipeline_error`、高优先级人工复核与 `cross_document_summary` 的 `pipeline_error` 缺口）、`verification.json`（`ok: false`）并以退出码 0 结束，保证平台总能取回结果；`run` 在未给 workorder 时走同一路径，显式 workorder 运行异常也会降级为 `failed` 结果并退出 0。`verify`/`spotcheck` 通过退出码 0、失败退出码 1；`update` 无法读取上一次结果时退出码 1；其余未捕获错误退出码 2。

## 9. 可核验性（`verify` 的 23 项检查；带 `--annotations` 时 24 项）

`scripts/synth.py verify <workorder> <result.json> [--corpus] [--annotations] [--out]` 独立重算并输出 `verification.json`，检查顺序为：

1. `case_id_matches_workorder`、`status_valid`、`output_contract_fields_present`（含 workorder 与自动合并的 `task.md` 契约字段）、`canonical_sections_present`、`contract_gaps_are_null`；
2. `evidence_ids_unique`、`evidence_quotes_verbatim`（逐条核对 `evidence[].page` 与语料段落 `page` 一致）、`annotations_match_corpus`；
3. `matrix_cells_valid`（含单元格 `page` 与证据 `page` 一致）、`matrix_counts_consistent`、`unreported_list_matches`、`matrix_covers_all_documents`、`normalization_recomputes`；
4. `pairs_complete`、`pair_statuses_consistent`、`pooling_invariants`；
5. `synthesis_flags_and_refs`（逐条核对 claim 的 quote/文档/段落/页码及 inference 的 `based_on`）、`conclusion_alignment_consistent`；
6. `coverage_matches_result`（按结果重算 `coverage` 并逐字段相等）、`divergences_consistent`（按 pairs 的 divergent/conditional 维度重算 `divergences` 集合、严重度、证据引用与汇总计数）；
7. `update_lineage_consistent`（血缘的 added/removed/changed/unchanged 划分与新旧文档集合、计数一致；无血缘时为 `no update lineage section` 并通过）；
8. `cross_document_summary_consistent`：`cross_document_summary` 必须包含 `consensus`/`disagreements`/`gaps`/`open_questions`/`confidence`；共识条目的 `relation` 与 `documents` 必须与 `conclusion_alignment.topics` 对应主题一致且带逐字证据；分歧条目的 `conflict_id` 必须在 `conflicts` 中且 `juxtaposed_evidence` 引文与证据记录逐字一致；开放问题必须 `is_uncertain: true` 且 `status: insufficient_evidence`；所有 `evidence_refs` 指向存在的证据；缺口必须有 `kind` 与 `detail`；最后用 `build_cross_document_summary(result)` 重算并与结果逐字段严格相等；
9. `honest_status_consistent`：按文档可用性（needs_text/空段落/乱码）、契约缺口、被拒标注、文档数、`multi_document_comparison.performed` 与 `status_reason` 检查状态是否诚实（规则见 §8）。

带 `--annotations` 时追加 `annotations_count_matches`（通过标注数 + 被拒数 = 输入标注总数）。

可被抓住的典型篡改：改动引文、改动证据或单元格页码、改动归一值、改动池化均值、把不可比文档塞进池化组、删掉契约字段、把 unreported 格写成数值、把推断标成 `is_inference: false`、标注与原文不符、改动 `coverage` 统计、删除或改动 `divergences` 条目/汇总、伪造 `update_lineage` 文档划分、改动或伪造 `cross_document_summary`（删证据、改关系、去掉 `is_uncertain`、与重算不一致）、在有缺口/坏文档/不足两篇时谎报 `success`；这些都会使对应检查失败并以退出码 1 结束。

## 10. 不确定性与人工复核

- `uncertainty[]`：未报告字段（`unreported_fields`，按文档）、空文档（`empty_document`）、PDF 无法提取文本（`pdf_not_extracted`）、乱码文本（`garbled_text`）、无结论方向（`no_conclusion_direction`）、单主题单研究（`single_study_topic`）、无核心字段/可能离题文档（`possibly_off_topic`）、版本差异（`duplicate_document`）、未归因冲突（`unattributed_conflict`）、单位/币种说明（`unit_note`）、规则抽取覆盖范围（`rule_based_extraction`、`scope_limit`）以及整条流水线失败（`pipeline_error`，仅失败结果）等，均带 `kind`、`source_document_id`/`topic`、`detail`；`garbled_text`、`pdf_not_extracted` 另带 `suggested_action`。
- `human_review[]`：`{id: HR01, priority: high|medium|low, item, reason, where, suggested_action}`，覆盖版本差异、冲突归因复核、各文档未报告字段、需人工确认口径的单位/币种、低置信规则抽取抽检、空文档/PDF 无文本/乱码文档（high）、无核心字段文档（medium，确认是否离题或需要更好的文本/标注）、契约缺口（medium）以及被拒标注（high）。优先级 high 给版本/数值冲突、乱码与无文本文档、未归因冲突，medium 给归因复核、无核心字段与契约缺口及一般未报告，low 给口径与抽检。
- `change_records[]`：按步骤记录 `load_corpus`、`extract_cells`、`apply_annotations`、`normalize`、`assign_evidence`、`compare`、`synthesize`（含共识/分歧/开放问题计数）、`contract`、`verify`，便于复跑与审计；`update` 运行会在最前面追加 `update_from_previous` 记录血缘摘要。
## 11. 覆盖度统计与分歧清单（`coverage`、`divergences`）

- `coverage` 由结果确定性地重算，不依赖外部信息：
  - `overall`：`n_documents`、`n_columns`、`n_cells`、`n_reported_cells`、`n_unreported_cells`、`reported_cell_ratio`（4 位小数）、`n_topics`、`n_multi_study_topics`、`n_single_study_topics`、`n_groups_covered`、`n_groups_total`、`groups_without_any_report`。
  - `field_groups`：按 7 个字段组（object、data、method、condition、metric、conclusion、limitation）统计文档报告数、已报告格数、未报告格数与缺失文档。
  - `documents`：`total`、`usable`、`active`、`duplicate_versions`、`with_page_locators`、`documents_with_conclusion_direction`、`documents_without_conclusion_direction`、`documents_with_target`、`documents_without_target`。
  - `per_document`：每篇文档的 `fields_reported`、`fields_unreported`、`n_columns_reported`、`coverage_ratio`、`missing_groups`、`role`。
  - `topics` 与 `missing`：主题关系计数、已覆盖目标物、缺失项列表（与 `result.unreported` 对应）。
  - `comparison_matrix.md` 中输出 `## Coverage` 摘要块。
- `divergences` 把每一对文档在软/硬维度上的 `divergent`/`conditional` 差异整理为维度级清单（`D01`…）：
  - 每条：`divergence_id`、`pair`、`docs`、`pair_status`、`dimension`、`label`、`severity`（硬阻断维度为 `hard_blocking`，其余为 `contextual`）、`status`、`note`、`a_value`、`b_value`、`detail`、`evidence_refs`；`conditions` 维度另带 `subdimensions`（ph/temperature/concentration/dosage/time/energy，逐项给出双方值与证据）。
  - `summary`：`n_items`、`n_pairs_with_divergence`、`n_hard_blocking`、`n_contextual`、`by_dimension`；`comparison_matrix.md` 中输出 `## Divergences (dimension-level)`。

## 12. 增量更新与抽检（`update`、`spotcheck`）

- `scripts/synth.py update <previous_result.json> <new_workorder> <outdir>`：按新工作单/语料重新跑完整流水线，并与上一次 `result.json` 比较，写入 `result.update_lineage`：
  - `previous_case_id`/`new_case_id`、`previous_status`/`new_status`、`previous_document_count`/`new_document_count`；
  - `added_documents`、`removed_documents`、`changed_documents`（`{source_document_id, previous_sha1, new_sha1}`）、`unchanged_documents`（按 `source_document_id` 与 `content_sha1` 划分）；
  - `evidence_ids_reused_for_unchanged_documents` 与 `evidence_ids_reassigned_for_unchanged_documents`（证据 ID 按新语料确定性重排，未变文档在排序未受前置文档影响时复用原 ID）；
  - `previous_coverage_overall`/`new_coverage_overall` 的 `n_documents`、`n_reported_cells`、`n_unreported_cells`、`n_topics` 与文字 `summary`；
  - 写出 `result.json`、`comparison_matrix.md`、`evidence_cards.md`、`report.md`；`change_records` 首条为 `update_from_previous`；若 `previous_result.json` 无法读取则输出 `status: failed`、退出码 1。
- `scripts/synth.py spotcheck <workorder> <result.json> [-n N] [--seed S] [--out FILE]`：两个位置参数可省略（workorder 默认从 `/input` 自动发现，result 默认 `/app/output/result.json`）。从所有已报告且带 `evidence_id` 的矩阵格中按 `sha256("seed|document_id\\0column")` 排序取前 N 个（默认 5、seed 0），生成 `spotcheck.json`：
  - 顶层：`note`、`seed`、`requested_n`、`n_candidates`、`n_sampled`、`ok`、`sampling_rule`、`items`；
  - 每条：`check_id`（`SC01`…）、`source_document_id`、`column`、`canonical_field`、`value`、`unit`、`normalized_value`、`normalized_unit`、`paragraph_id`、`char_start`、`char_end`、`quote`、`page`、`evidence_id`、`extraction_method`、`expected_quote_matches_paragraph`、`evidence_record_consistent`、`paragraph_text`、`manual_check`；
  - 对每条样本现场核对 `paragraph_text[char_start:char_end] == quote` 且证据记录的文档/段落/引文一致；全部通过退出码 0，否则 1。相同 seed/n/结果产生逐字节相同的报告。

## 13. 交叉文档综合视图（`cross_document_summary`）

`cross_document_summary` 是在矩阵、可比性、结论对齐、冲突、未报告、覆盖度与不确定性之上确定性派生的综合层，每条综合判断都是 `is_inference: true` 并回指逐字证据；同一结果重复计算逐字段相同，`verify` 会严格重算比对。

- `note`：说明派生来源与“共识/分歧引用逐字证据、缺口是语料限制、开放问题显式不确定”。
- `consensus[]`：仅收录 `relation` 为 `consistent` 或 `partial_same_direction_context_differs` 的主题，字段为 `topic`、`relation`、`documents`、`qualifier`（一致或“同向但上下文不同、不池化”的限定语）、`statement`（来自主题 `explanation`）、`evidence[]`（每项 `{source_document_id, paragraph_id, quote, evidence_id, page?, polarity?, strength?}`）、`evidence_refs`、`attributions[]`（`{dimension, detail}`）、`is_inference: true`。
- `disagreements[]`：每个冲突一条，字段为 `conflict_id`、`type`、`topic`、`documents`、`attributed`、`attribution_dimensions`、`juxtaposed_evidence[]`（结构同冲突记录，按方并排逐字引文；缺失时从 `evidence_refs` 回填）、`attributions[]`（`{dimension, detail, evidence_refs}`）、`statement`、`evidence_refs`、`is_inference: true`；`conclusion_conflict` 另带 `positive` 与 `negative` 文档列表。
- `gaps[]`：语料与比较缺口的统一清单，`kind` 包括：`single_study_topic`（主题只有一篇独立研究）、`unclear_conclusion_direction`（中性/混合/未表态导致无法判定一致）、`unreported_field`（按字段聚合未报告文档）、`noncomparable_pair`（含 `blocking_dimensions`）、`duplicate_study_version`、`pooling_caveat`（来自池化组 caveats）、`possibly_off_topic`、`pdf_not_extracted`、`empty_document`、`pipeline_error`（仅失败结果）。每条带 `kind`、`detail`、相关 `documents`、可用时的主题/字段/分组标识与 `evidence_refs`。
- `open_questions[]`：每条都显式 `is_uncertain: true`、`status: insufficient_evidence`，字段为 `question`、`why_open`、`documents`、`status`、`is_uncertain`、`evidence_refs`。来源：单研究主题（是否可被独立研究复现）、结论方向不清的主题（澄清后是否一致）、未归因结论冲突（哪项方法/报告差异解释冲突）、不可比文档对（换成共同 target/metric/dataset 后是否一致）、PDF 未提取或空文档（能否提供可抽取文本）。
- `confidence`：规则启发式（不是统计置信度），`level` 与 `basis`：
  - `moderate_to_high`：`status=success`、至少 2 个多研究主题、`reported_cell_ratio ≥ 0.7` 且无契约缺口；
  - `moderate`：`status=success` 且至少 1 个多研究主题、`reported_cell_ratio ≥ 0.5`；或 `status=partial` 且至少 1 个多研究主题、`reported_cell_ratio ≥ 0.5`；
  - `low_to_moderate`：`status=partial` 且至少 1 个多研究主题、`reported_cell_ratio < 0.5`；
  - 其余（含 `failed`/`insufficient_corpus`/无多研究主题/契约缺口导致的不满足）为 `low`。
  - `basis` 记录 `status`、`n_documents`、`n_active_documents`、`reported_cell_ratio`、`n_multi_study_topics`、`n_conflicts`、`n_attributed_conflicts`、`n_contract_gaps`。
- `report.md` 把该视图渲染为五节：1 范围与任务；2 文档清单；3 跨文档共识；4 分歧与冲突归因（并排引文 + 归因）；5 缺口、不确定性与人工复核（含开放问题、启发式置信度、人工复核清单与内嵌自检摘要）。契约别名映射到 `cross_document_summary` 时（如 `five_section_report`、`report_md`）复制同一对象。

## 14. 自动流程与输入发现（`auto`、默认路径、PDF 与语料扫描）

- `scripts/synth.py` 不带参数等价于 `auto`：默认读 `/input`、写 `/app/output`。显式参数：`auto [--input DIR] [--output DIR] [--workorder FILE] [--corpus DIR] [--annotations FILE] [--extra-dir DIR] [--spot-n N] [--seed S]`。
- 工作单发现顺序：`comparison-workorder.json` → `comparison_workorder.json` → `case.json` → `workorder.json` → `input.json` → `task.json`，再尝试 `*workorder*.json`、`*case*.json`；都没有时用 `task.md`（或 `task.txt`）+ 输入目录里的语料自动派生工作单并写到 `<output>/workorder.derived.json`（`case_id` 取 `task.md` 中的值，否则 `derived-<目录名>` 或 `derived-case`；`corpus_dir` 为输入目录绝对路径；`output_contract` 取 `task.md` 契约字段）。既无 `task.md` 又无语料时输出结构化 `failed` 结果并退出 0。
- 标注自动发现：未显式给 `--annotations` 时依次检查 `/app/work/annotations.json`、`<input>/annotations.json`、`<output>/annotations.json`。
- 同目录 `task.md` 由 `load_all` 自动应用（见 §7）；显式 `--workorder` 时不再自动派生，缺失则失败降级。
- `auto` 写出：`result.json`、`comparison_matrix.md`、`evidence_cards.md`、`report.md`、`verification.json`、`spotcheck.json`，并把独立复核摘要写入 `result.json.verification`；标准输出为摘要 JSON（含 `case_id`、`status`、`documents`、`consensus_topics`、`disagreement_ids`、`gaps_count`、`open_questions`、`confidence`、`files`、`workorder_used`、`verification_ok` 等）。`run` 省略 workorder 时委托 `auto`（`outdir` 作为输出目录）；显式 `run <workorder> <outdir>` 写四个文件（`result.json`、`comparison_matrix.md`、`evidence_cards.md`、`report.md`）。
- `inspect [workorder] [--input DIR]`：位置参数可省略；给 `--input` 时自动发现或临时派生（写入系统临时目录，不污染输入与输出）。`verify [workorder] [result.json]` 与 `spotcheck` 的两个位置参数可省略：workorder 默认在 `/input` 发现，result 默认 `/app/output/result.json`。
- 递归语料扫描（`rs_io.scan_dir`）：按相对路径小写排序；跳过 `out`/`output`/`work`/`tmp`/`node_modules`/`__pycache__`/`ver`、形如 `out-1`/`output_2`/`run1`/`ver-2`/`verify_3` 的目录、以 `out-`/`output-`/`out_`/`output_` 开头的目录，以及任何包含 `result.json` 或 `verification.json` 的子目录；跳过 `result.json`/`verification.json`/`spotcheck.json`、workorder 自身、`gold`/`answer`/`expected`/`solution`/`rubric`/`hidden` 目录和 `gold`/`annotation`/`workorder`/`readme`/`task`/`case`/`manifest` 等非语料文件名。因此对同一目录重复运行不会把上次输出当成新文档。
- PDF 尽力提取（`rs_io._pdf_text`）：按顺序尝试环境变量 `RS_PDFTOTEXT` 或 PATH 中的 `pdftotext -layout`、Python 包 `pypdf`、`PyPDF2`、`pdfminer`；提取到至少 40 个非空白字符视为成功，按 `\f` 分页生成段落并记 `notes: [{code: pdf_text_extracted, message: ...}]` 与 `extraction_tool`（页码定位同 TXT 换页规则）。全部失败则生成 `needs_text: true` 占位文档与 `notes: [{code: pdf_not_extracted, ...}]`，写入 `uncertainty`（`kind: pdf_not_extracted`）、高优先级人工复核与 `cross_document_summary.gaps`，状态降为 `partial`，并提示把文本提取为 UTF-8 `.txt`/`.json` 后用 `--extra-dir` 或放进语料目录重跑。仅标准库环境不保证有 PDF 工具；本 Skill 自身不依赖第三方库，只用标准库实现上述探测与降级。
- `--extra-dir DIR`：额外加载该目录下 UTF-8 `.json`/`.jsonl`/`.txt`/`.md`/`.markdown`/`.tex` 文件（`source_document_id` 强制取文件名主干），用于补充人工提取的 PDF 文本或标注后的文本，不递归扫描 PDF。
