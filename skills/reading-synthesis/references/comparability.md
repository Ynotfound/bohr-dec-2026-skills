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

`dims.conditions.details` 对 ph、temperature、concentration、dosage、time 分别给出 `{status, a, b, note}`，其中 `a`/`b` 为 `{value, unit, raw, raw_unit, para, ev}`，可据 `ev` 回到原文。`comparability.summary` 统计各状态数量，`comparability.comparable_clusters` 按 `{task, target, metric_family}` 聚合可比子集与差异维度，供“只在可比子集内比较”的叙述使用。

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
- `version_conflict`（如 `C02`）：同一研究不同版本的数值或方向不一致，`topic: document_version`，`attributed: true`（归因到版本差异）。
- 每条冲突都带 `attributed`（是否已定位差异来源）与 `attribution_dimensions`，并生成“核对冲突归因”的人工复核条目（`HR02` 等）。

## 6. 原文主张 vs 综合推断

- `synthesis.claims_from_papers[]`：只转述原文，`is_inference: false`。`kind` 为 `primary_value`（主指标数值）、`conclusion`（结论句）、`limitation`（局限句）；带 `source_document_id`、`paragraph_id`、`quote`、`evidence_id`、`source_role`（active/canonical/version_duplicate）。
- `synthesis.cross_document_inferences[]`：`is_inference: true`，每条带 `kind` 与 `based_on`（证据 ID 列表）。`kind` 包括 `pooled_statistic`（组内池化统计，引用 `pooled_id`/`group_id`）、`conclusion_relation_cross_check`、`conflict_attribution`、`context_separation`（不可比项被排除的理由）、`topic_separation`（不同主题不合并为总排名）。
- `synthesis.not_supported[]` 明确列出被拒绝的推断：跨不同染料/数据集/材料/指标池化、把版本副本当作独立重复、无可池化组时报告池化均值、把不同目标物合成一个总排名。
- `synthesis.inference_vs_claim_rule` 与 `field_definitions` 一起写入结果，说明两种标记的边界。

## 7. 输出契约适配（`contract_mapping`、`contract_gaps`）

- 工具始终写出全套规范字段：`case_id`、`status`、`status_reason`、`task_summary`、`inputs`、`field_definitions`、`comparison_matrix`、`comparability`、`conclusion_alignment`、`conflicts`、`synthesis`、`evidence`、`unreported`、`uncertainty`、`human_review`、`change_records`、`annotations_rejected`、`update_lineage`（普通 `run` 为 `null`，`update` 子命令写入血缘对象）、`multi_document_comparison`、`verification`、`divergences`、`coverage`。
- workorder 的 `output_contract`（对象键列表或字段名列表）中每个字段都会出现在 `result.json` 顶层：同名或规范化同名（`match: exact`）直接对应；别名表（`match: alias`，如 `comparison_table` → `comparison_matrix`、`conflicts`/`conflict_analysis` → `conflicts`、`sources`/`evidence_locations` → `evidence`、`review_checklist` → `human_review`、`coverage_summary`/`completeness`/`field_coverage` → `coverage`、`divergence_report` → `divergences`、`lineage` → `update_lineage`）与关键词归类（`match: fuzzy`，如 `comparability_assessment` → `comparability`、`evidence_trace` → `evidence`、`uncertainty_notes` → `uncertainty`、`update_from_...` → `update_lineage`）复制同一对象；`update` 运行时会先写回血缘再同步到映射的契约字段；无法归类的字段写成 `null` 并登记到 `contract_gaps` 与人工复核清单，`status` 降为 `partial`，绝不编造内容。
- `result.json` 的机器契约：UTF-8、`\n` 换行、`json.dumps(..., ensure_ascii=False, indent=2)`，键序固定；同一输入重复运行逐字节一致。

## 8. 状态语义（`status` / `status_reason`）

| status | 触发条件 |
| --- | --- |
| `success` | 至少 2 篇可用文档、至少 2 个独立研究，且无被拒标注、无契约缺口、无 needs_text/空段落文档、无乱码文档 |
| `partial` | 已产出完整结构但存在下列任一问题：被拒标注、契约缺口、PDF 待提取、某文档无段落、检测到乱码/替换字符、未抽到任何数值（仅定性） |
| `insufficient_corpus` | 可用文档不足 2 篇，或全部文档同属一个研究/版本 |
| `failed` | 没有加载到任何文档，或所有文档都没有可读取的段落 |

`run` 子命令即使遇到坏 JSON workorder 也会写出结构完整的 `failed` 结果并以退出码 0 结束（便于平台读取 `result.json`）；`verify` 通过退出码 0、失败退出码 1；其他未捕获错误退出码 2。

## 9. 可核验性（`verify` 的 21 项检查；带 `--annotations` 时 22 项）

`scripts/synth.py verify <workorder> <result.json> [--corpus] [--annotations] [--out]` 独立重算并输出 `verification.json`：`case_id_matches_workorder`、`status_valid`、`output_contract_fields_present`、`canonical_sections_present`、`contract_gaps_are_null`、`evidence_ids_unique`、`evidence_quotes_verbatim`（同时逐条核对 `evidence[].page` 与语料段落 `page` 一致）、`annotations_match_corpus`、`matrix_cells_valid`（含单元格 `page` 与证据 `page` 一致）、`matrix_counts_consistent`、`unreported_list_matches`、`matrix_covers_all_documents`、`normalization_recomputes`、`pairs_complete`、`pair_statuses_consistent`、`pooling_invariants`、`synthesis_flags_and_refs`（逐条核对 claim 的 quote/文档/段落/页码及 inference 的 `based_on`）、`conclusion_alignment_consistent`、`coverage_matches_result`（按结果重算 `coverage` 并逐字段相等）、`divergences_consistent`（按 pairs 的 divergent/conditional 维度重算 `divergences` 集合、严重度、证据引用与汇总计数）、`update_lineage_consistent`（血缘的 added/removed/changed/unchanged 划分与新旧文档集合、计数一致；无血缘时为 `no update lineage section` 并通过）。提供 `--annotations` 时追加 `annotations_count_matches`。

可被抓住的典型篡改：改动引文、改动证据或单元格页码、改动归一值、改动池化均值、把不可比文档塞进池化组、删掉契约字段、把 unreported 格写成数值、把推断标成 `is_inference: false`、标注与原文不符、改动 `coverage` 统计、删除或改动 `divergences` 条目/汇总、伪造 `update_lineage` 文档划分；这些都会使对应检查失败并以退出码 1 结束。

## 10. 不确定性与人工复核

- `uncertainty[]`：未报告字段（按文档）、空文档（`empty_document`）、乱码文本（`garbled_text`）、无结论方向（`no_conclusion_direction`）、单主题单研究（`single_study_topic`）、条件性可比组、版本差异（`duplicate_document`）、未归因冲突（`unattributed_conflict`）、单位/币种说明（`unit_note`）、规则抽取覆盖范围（`rule_based_extraction`、`scope_limit`）等，均带 `kind`、`source_document_id`/`topic`、`detail`；`garbled_text` 另带 `suggested_action`。
- `human_review[]`：`{id: HR01, priority: high|medium|low, item, reason, where}`，覆盖版本差异、冲突归因复核、各文档未报告字段、需人工确认口径的单位/币种、低置信规则抽取抽检、空文档/乱码文档（high）以及契约缺口。优先级 high 给版本/数值冲突、乱码与空文档，medium 给归因与未报告，low 给口径与抽检。
- `change_records[]`：按步骤记录加载、抽取、标注应用、归一、证据分配、两两比较、综合、契约适配与自检计数，便于复跑与审计；`update` 运行会在最前面追加 `update_from_previous` 记录血缘摘要。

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
  - `change_records` 首条为 `update_from_previous`；若 `previous_result.json` 无法读取则输出 `status: failed`、退出码 1。
- `scripts/synth.py spotcheck <workorder> <result.json> [-n N] [--seed S] [--out FILE]`：从所有已报告且带 `evidence_id` 的矩阵格中按 `sha256("seed|document_id\\0column")` 排序取前 N 个（默认 5、seed 0），生成 `spotcheck.json`：
  - 顶层：`note`、`seed`、`requested_n`、`n_candidates`、`n_sampled`、`ok`、`sampling_rule`、`items`；
  - 每条：`check_id`（`SC01`…）、`source_document_id`、`column`、`canonical_field`、`value`、`unit`、`normalized_value`、`normalized_unit`、`paragraph_id`、`char_start`、`char_end`、`quote`、`page`、`evidence_id`、`extraction_method`、`expected_quote_matches_paragraph`、`evidence_record_consistent`、`paragraph_text`、`manual_check`；
  - 对每条样本现场核对 `paragraph_text[char_start:char_end] == quote` 且证据记录的文档/段落/引文一致；全部通过退出码 0，否则 1。相同 seed/n/结果产生逐字节相同的报告。
