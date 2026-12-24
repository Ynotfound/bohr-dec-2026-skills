# 运行契约与输出说明（research-novelty 1.1）

## 运行环境契约

- 技能安装位置：`/skills/weekly-skill`（技能根目录含 `SKILL.md`、`scripts/`、`references/`、`assets/`）；脚本按自身路径定位 `assets/`，可从任意 cwd 调用。
- 输入：`/input/case.json` 与 `/input/task.md`；实际输入文件与题面是事实依据。若题面给出其他文件名或输出契约，以题面为准，并用 `inspect` 核对字段映射。
- 工作目录：`/app/work`；最终交付：`/app/output/result.json`（目录不存在时先创建）。
- 预算（题面给定）：64 次请求 / 900 秒 / 16384 tokens。本技能脚本离线、确定性、仅 Python 3.8+ 标准库，单次 `run` 即可完成，不需要外部检索、网络请求或环境变量。
- 事实边界：不依据错误的领域标签补造数据、文献、引文或结论；输入中缺失的信息保持缺失并记入 `uncertainties` / `issues`。`case_id` 必须原样保留在结果顶层。所有结论仅限输入给出的证据范围。

## 推荐执行流程

```bash
python -B scripts/novelty.py inspect /input/case.json
python -B scripts/novelty.py auto /input /app/output
python -B scripts/novelty.py run /input/case.json /app/work/out
python -B scripts/novelty.py run --input /input /app/work/out
python -B scripts/novelty.py verify /input/case.json /app/work/out
mkdir -p /app/output && cp /app/work/out/result.json /app/output/result.json
python -B scripts/novelty.py validate-result /app/output/result.json /input/case.json
```

退出码：`0` 成功或验证通过；`2` 输入/文件错误（stderr 为 `INPUT ERROR:` 或 `FILE ERROR:` 可读诊断）；`3` `verify` 或 `validate-result` 未通过。`run` 写出 `analysis.json`、`result.json`、`verification.json`、`report.md`；若标注文件可用，可追加 `--labels /app/work/labels.json` 生成 `comparison.json`（仅自测对照）。`demo <outdir>` 用虚构样例 SYN-NOVELTY-001 写出上述文件与 `comparison.json`；`run assets/case_demo_alt.json <outdir>` 运行虚构样例 SYN-NOVELTY-002。

`auto [input_dir] [outdir] [--work-dir DIR] [--case FILE]` 零参数默认读取 `/input` 并写出 `/app/output`（给出 `--work-dir` 时同时写出 `<work_dir>/out`）：递归发现 case JSON（支持 `{case: ...}` 包装与根为列表的文件并记 `CASE_ROOT_LIST`；缺失与不可解析分别记 `CASE_JSON_MISSING` / `CASE_JSON_INVALID`）、task 题面（提取 `output_contract` 记 `CONTRACT_FROM_TASK`）与附加材料（`.md` / `.txt` / `.csv` / `.json` / `.html` 及标准库 PDF 文本提取（FlateDecode / ASCII85Decode / ASCIIHexDecode / RunLengthDecode 过滤链与 ToUnicode CMap；加密、图像与不支持的编码诚实返回空并标 unreadable）；内容重复、二进制、不可读分别记 `skipped_duplicate` / `skipped_binary` / `unreadable`），合并为 effective case 后运行同一 9 步管线，额外写出 `effective_case.json` 并在结果顶层附加 `input_discovery` 与 `material_scan`。分析异常时写出保留完整 schema 的诚实骨架（`fallback={used,reason,note}`、`status=insufficient_evidence`、`decision.recommendation=insufficient_evidence`、`verification.ok=false` 且 `failed=["analysis_not_completed"]`、`contract_check` 按契约必填字段列出 `present` / `aliases` / `missing`，可映射别名字段照常填充并保留 `case_id` 与原始契约），仍以退出码 0 落盘。`run --input <dir> <outdir>` 与之等价。

## 输入字段（容错规范化）

| 概念 | 常见别名（节选） | 说明 |
| --- | --- | --- |
| case_id | `case_id`, `caseId`, `id`, `slug`, `task_id` | 缺失时结果留空并列入不确定性 |
| proposal | `proposal`, `research_proposal`, `idea`, `topic`, `study` | 可为对象或字符串；问题字段 `question` / `research_question`；可带 `boundaries` / `boundary` / `scope_boundary` / `not_claiming` / `non_claims` / `caveats` / `boundary_conditions` 等边界声明（字符串、列表或对象） |
| 问题要素 | `object`, `variables`/`outcome_variables`, `baseline`/`control_group`, `expected`/`research_hypothesis`, `falsification`/`falsification_criterion` 及中英文同义键 | 可放在 `proposal.components` 或平级；识别为 explicit / cue / missing |
| claims | `claims`, `claim_list`, `novelty_claims`, `innovations`, `contributions` | 每项含 `id`、`text`（兼容 `claim_text` / `innovation` / `contribution`）、可选 `type`、`evidence` / `refs` / `backlinks` / `evidence_ids` / `prior_evidence` |
| premises | `premises`, `feasibility_constraints`, `feasibility_premises`, `requirements`, `constraints`, `assumptions` | 可位于 `proposal`、`feasibility` 或顶层；支持列表，也支持类别键对象 `{"data": {...}, "compute": "..."}`（字符串项自动归入该类别）；前提文本兼容 `premise_text` / `requirement` / `assumption`；前提证据引用仅认列表/对象或短 id 形式的 `basis` / `grounds` / `justification` / `evidence_ids`；`proposal` 内的 `constraints` 也按前提读取，不作边界声明 |
| sources | `sources`, `papers`, `literature`, `documents`, `references` | 列表或对象映射；正文兼容 `fulltext` / `fullText` / `body_text` / `bodyText` / `paper_text` / `extracted_text` / `abstract_text` / `full_content`；字段兼容 `fields` 对象或 `[{field/name/dimension/aspect, value/text/content/description}]`；内嵌段落兼容 `passages` / `evidence` / `findings` / `evidence_quotes` / `supporting_quotes` / `evidence_records`；显式 `excluded: true` 或 `disposition_decision` 等可指定处置 |
| records | `records`, `evidence_records`, `evidence` | 顶层证据记录，列表或对象映射（对象键转为记录 id）；每条兼容 `exact_quote` / `verbatim_quote` / `quote_text` / `evidence_quote`、`doc_id` / `paper_id`、`locus`、`rationale` / `justification` 等别名；显式 `verbatim: false` 表示转述引文 |
| scope | `scope`, `retrieval`, `search_scope`, `protocol`, `review_scope`, `search_protocol`, `screening_protocol`, `retrieval_protocol`, `search_strategy`, `search` | 可为字符串、列表或对象；支持嵌套 `screening` / `criteria` / `eligibility` / `rules` / `protocol_detail`（对象或条目列表 `{type: include/exclude, criterion}` 或带“纳入：/排除：/include:/exclude:”前缀的字符串）；提取 `include_keywords`、`exclude_keywords`、`date_range`、`queries`、`databases`、`language`、`protocol_status`（及 `status` / `review_status` / `registration` / `prisma` / `协议状态`）；`inclusion_criteria` 等字段可为 `{"include": [...], "exclude": [...]}` 字典，分别归入纳入/排除词 |
| output_contract | `output_contract`, `outputContract`, `contract` | 可为对象、列表或字符串，也支持 json-schema 风格 `properties` / `required`、字段条目 `{name/field/key/id/section}`、字段名到说明的映射字典、反引号字符串（任意字段名）或纯散文（仅保留内置顶层键与 ≤6 字已知中文别名，未知词不加入）；题面散文仅在 `output_contract` / `required fields` / `输出字段` / `必须包含` 等标记附近提取 schema 已知字段名（含中文别名），未知词不猜；`claims` / `premises` / `boundaries` / `records` / `核心贡献` 等子字段别名映射到对应章节的子载荷 |
| labels（自测） | `claims`, `premises`, `conflicts`, `quote_issues`, `screening`, `testable`, `missing_components` | 仅用于 `--labels` 对照 |

字段被别名或对象形式读取时，`input_summary.mapping` 记录来源键名，`issues` 与 `change_log` 记录转换与输入问题。协议字符串若带“纳入：/排除：/include:/exclude:”前缀会自动剥离前缀并分别归入纳入/排除条件；多行或分号分隔的条目会拆分。

## result.json 字段

| 字段 | 类型 | 内容 |
| --- | --- | --- |
| `case_id` | string | 原样保留输入 `case_id`（缺失为空字符串并在摘要/不确定性说明） |
| `schema_version` / `skill` | string / object | `research-novelty/1.1` 与名称、版本 `1.1.0`、确定性标记 |
| `status` | string | `complete` / `partial` / `insufficient_evidence` |
| `input_summary` | object | 输入规模、映射、`contract_present`、`contract_missing_fields`、`contract_aliases` 等 |
| `research_question` | object | 原始问题、五要素拆解（`status`/`text`）、`missing`/`weak`、`testable`、`score`、`rewrite`、`boundaries`（输入的边界声明列表）、`boundary_note`、`notes` |
| `screening` | object | 纳排条件（含 `queries` / `databases` / `language` / `protocol_status`）、逐来源 `disposition` / `reason` / `matched_terms` / `year` / `date_in_range`、计数与候选池大小 |
| `search_coverage` | object | `queries`、`databases`、`language`、`protocol_status`、`criteria`（include/exclude 每项 `term` / `kind` / `matched_sources` 及原始纳排文本）、`date_coverage`（`target` / `min_source_year` / `max_source_year` / `outside_target` / `unknown_year` / `source_years`）、`field_coverage`（五维 `present` / `total` / `missing_sources`）、`pool_composition`（筛选计数 + `pool_size`）、`coverage_note`、`reproduce_steps` |
| `comparison_matrix` | array | 每来源的任务/方法/数据/评价/结论字段与空字段记录、可比性说明 |
| `evidence_matrix` | array | 每条证据的编号、来源、定位、引文、`field`、极性、链接对象、`quote_status`、`quote_match`、`grounded`、`verbatim`、`matched_field` 等 |
| `novelty_assessment` | object | 每条创新陈述的类型、结论、`novelty_class` / `novelty_class_zh`、相似度、`nearest_sources`、`overlap`（最近来源/重合/差异/未知维度/证据）、`difference_statement`、`confidence`（`score` / `level` / `basis`）、`followup_search`（`keywords` / `queries` / `note`）、边界说明、`contested`、`ref_issues`；`summary` 四项覆盖计数、`novelty_classes` 五类计数、阈值与范围限定语 |
| `research_gaps` | array | 仅 `not_found_in_scope` 的候选空白，附范围限定说明 |
| `conflicts` | array | 方向相反或显式矛盾的证据组，`positions` 保留双方，`resolution=retained_both_no_average` |
| `feasibility` | object | 可行性结论、逐条前提状态/依据/降级/`next_step`、条件、阻碍前提、失败风险、`resource_requirements`（按类别 `count` / `status_counts` / `worst_status` / `premise_ids` / `blocking_premise_ids` / `next_step`）与 `next_steps`（未达 supported_by_material 的前提动作） |
| `uncertainties` | array | 代码化不确定性（范围受限、争议、引文问题、缺失要素、待定来源、前提风险、契约缺失等） |
| `issues` | array | 输入规范化与证据问题码、说明、关联 id |
| `summary` | string | 中文摘要（含范围受限、方法限制与立项建议句） |
| `sources` | array | 规范化来源清单（含筛后状态与字段） |
| `method_meta` | object | 方法版本 `1.1.0`、确定性、相似度公式、阈值、分词说明 |
| `change_log` | array | 9 步流水线的规范化/补齐/降级等变更记录 |
| `limitations` | array | 方法与范围限制 |
| `output_contract` | object/null | 输入契约原样（未提供时为 `null`） |
| `contract_check` | object | `required` / `present` / `aliases` / `missing` |
| `verification` | object | `verify` 结果：`ok`、`failed`、`checks`（`run` / `demo` 生成时附带；共 21 项） |
| `decision` | object | 立项决策：`recommendation` / `recommendation_zh`、五项 `gate_checks`、`rationale`、`conditions`、`required_actions`、`scope_limit_note` |
| `deliverable_check` | object | 四交付 `deliverables`、六内容 `content_coverage`、`all_four_deliverables_present`、`all_six_content_items_present`、`contract_missing` |

顶层键共 26 个；`verification` 在 `result.json` 写出前由 `run`/`demo` 附加，`verify` 会用重算结果覆盖 `verification.json`。`auto` / `run --input` 另在顶层附加 `input_discovery`（`case_path` / `task_path`）与 `material_scan`（逐文件 `file` / `status` / `note`）；分析异常降级时还包含 `fallback`（`used` / `reason` / `note`）。`validate-result` 检查顶层类型、`case_id` 与契约字段覆盖：缺失契约字段时 `ok=false` 且 `errors` 含 `contract field missing: <name>`，退出码 3。

## 契约字段别名补齐

若输入 `output_contract` 要求的字段名不是内置顶层键，`nv_policy.alias_canonical` 按关键词规则将其映射到内置章节（例如 `检索覆盖` / `retrieval_coverage` → `search_coverage`，`交付自查` / `deliverable_check` → `deliverable_check`，`立项建议` / `decision` → `decision`，`novelty_audit` → `novelty_assessment`，`comparison_table` → `comparison_matrix`，`question` → `research_question`，`risks_or_uncertainties` → `uncertainties`；别名按规则顺序匹配，含 `evidence` / `source` / `quote` / `grounding` / `records` 的字段名优先归 `evidence_matrix`（如 `claim_evidence`、`claim_grounding`），仅纯陈述/贡献类名称（`claim` / `claims` / `contribution` / `核心贡献`）归 `novelty_assessment`），并在结果顶层以原字段名写入同一内容、在 `contract_check.aliases` 记录映射；子字段别名（如 `claims` / `核心贡献` → `novelty_assessment.claims`，`premises` → `feasibility.premises`，`boundaries` / `研究边界` → `research_question.boundaries`，`records` → `evidence_matrix`，`search_protocol` / `检索协议` → `search_coverage`，`prior_work` → `comparison_matrix`，`risks_and_mitigations` / `risk_register` → `uncertainties`，`检索关键词` / `queries` → `search_coverage.queries`，`screening_protocol` / `筛选方案` → `screening`）按目标子载荷写入，而不是整段章节或猜测内容；分析失败时的 fallback 骨架同样解析别名并保留 `case_id` 与契约字段。无法映射的字段进入 `contract_check.missing`，记 `CONTRACT_FIELD_UNMAPPED` 问题与不确定性，触发 `status=partial`、`status_flags.contract_missing=true`、`decision.recommendation=fix_contract` 与 `validate-result` / `verify` 失败；此时应回到输入核对契约，而不是编造字段内容。

## 常用枚举

- 覆盖结论 `verdict`：`covered`、`partially_covered`、`not_found_in_scope`、`cannot_determine`。
- 新颖性类别 `novelty_class`：`new_in_scope`（全新，仅限给定证据范围）、`incremental`（增量）、`duplicate`（重复）、`cross_domain_transfer`（跨领域迁移）、`undetermined`（无法确定）。
- 创新类型 `type`：`method`、`data`、`scenario_transfer`、`conclusion_revision`、`unspecified`。
- 置信度等级 `confidence.level`：`high`（score ≥ 0.75）、`medium`（0.45 ≤ score < 0.75）、`low`（score < 0.45）；`score` 范围 0.05–0.95，为确定性规则分数。
- 引文状态 `quote_status`：`verified`、`mismatch`、`locator_only`、`not_verbatim`、`no_source_text`、`no_quote`、`unknown_source`。\n- 引文匹配方式 `quote_match`：`exact`（归一化后连续子串）、`ellipsis_fragments`（省略号分片按序命中）、`empty`、`none`。
- 前提状态 `status`：`supported_by_material`、`assumption`、`unsupported`、`unverified`。
- 前提类别 `category`：`data`、`compute`、`experimental`、`time`、`personnel`、`other`；资源最差状态 `worst_status`：`supported`、`conditional`、`blocked`。
- 筛选处置 `disposition`：`included`、`excluded`、`unclear`、`unclassified`。
- 可行性结论：`feasible_evidence_backed`、`feasible_conditional`、`blocked_on_unverified_or_unsupported_premises`、`cannot_determine`。
- 状态 `status`：`complete`、`partial`、`insufficient_evidence`。
- 立项建议 `decision.recommendation`：`insufficient_evidence`、`revise_question`、`fix_contract`、`revise_claims`、`resolve_premises`、`proceed_conditional`、`proceed`。
- 决策门槛 `gate_checks[].gate`：`evidence_base`、`testable_question`、`novelty_boundary`、`feasibility_premises`、`output_contract`。
- 四交付 `deliverable_check.deliverables`：`problem_definition`、`prior_work_comparison`、`innovation_identification`、`feasibility_judgment`；六内容 `content_coverage`：`question_decomposition`、`search_coverage`、`evidence_backlinks`、`conflicting_evidence`、`synthesis`、`research_gaps`。

## verify 的 21 项检查

`case_id_matches_input`、`screening_counts_reconcile`、`claim_verdict_partition`、`claim_verdicts_grounded_and_bounded`、`novelty_classes_consistent`、`absence_claims_registered_as_uncertainty`、`conflicts_have_opposing_positions`、`premise_status_grounded`、`quote_verification_recomputed`、`contract_fields_present`、`required_sections_present`、`status_matches_recomputation`、`conflicts_match_recomputation`、`novelty_matches_recomputation`、`feasibility_matches_recomputation`、`search_coverage_matches_recomputation`、`decision_matches_recomputation`、`deliverable_check_matches_recomputation`、`question_matches_recomputation`、`evidence_matches_recomputation`、`summary_matches_recomputation`。任一失败退出码 3；`verify` 同时重写 `<outdir>/verification.json`。
