# 方案、研究问题与纳排标准（protocol）

本文件说明 `research-slr` 如何把综述方案编译为可执行、可复算的纳排标准。实现位于 `scripts/slr_core.py`（`build_criteria` / `evaluate_rule`）与 `scripts/slr_case.py`（`collect_scope` / `apply_protocol_overlay`）。

## 1. 研究问题（PICOC / question）

- 来源优先级：case 顶层或 scope/protocol 容器内的问题字段（`question`、`research_question`、`review_question`、`pico`/`picoc`、`研究问题`、`核心问题`、`综述问题`、`objective` 等）> `task.md` 中「研究问题 / Research question」段（支持标题行后换行正文、`Research question: ...`/`研究问题：...` 行内与多行续写；仅当 case 未提供时，`research_question.source="task_text"`，并写入一条 `question_from_task` 变更记录）> 空值（登记 `question_missing` 不确定性）。
- 输出：`research_question = {text, language, source, is_empty}`。`language` 由文本是否含中文判定（`zh` / `en`）。
- `question_breakdown`：`{question, framework, population, intervention, comparison, outcome, context, study_designs, timeframe, languages, concepts, method, decomposition_status}`。优先读取 scope/protocol 中的 PICOC 字段（`population`/`intervention`/`comparison`/`outcome`/`context` 及中英文别名，如 population/人群、intervention/干预、comparison/对照、outcome/结局、context/场景；`pico`/`picoc` 字典会被拆解进 `protocol.question.pico`），`framework="provided"`；未给出时对研究问题做启发式拆解（英文 `In P, does I (compared with C) affect O?`、`Does I affect O in P?`、`effect of I (compared with C) on O in P`；中文「在P中，I（与C相比）是否影响O？」「在P人群中，I是否影响O？」等，支持「对」「与…相比」比较组切分与「人群/患者/对象」后缀），`framework="heuristic"` 且 `method` 明确说明需人工复核；拆解状态为 `structured` / `terms_only` / `missing_question`。主题词概念 `concepts` 来自问题词与范围词，用于检索评测与空白分析。

## 2. scope 字段与别名（节选）

| 规范字段 | 常见别名（英文 / 中文） |
| --- | --- |
| `year_min` / `year_max` | `min_year`、`start_year`、`from_year` / `max_year`、`end_year`、`to_year`；`起始年份` / `截止年份` |
| `language` | `languages`、`lang`、`language_limit`；`语言` |
| `study_types` | `study_type`、`study_design`、`designs`、`publication_types`；`研究类型` |
| `fulltext_required` | `require_fulltext`、`fulltext_only`；`全文必需` |
| `inclusion_criteria` / `exclusion_criteria` | `include_criteria`、`inclusions` / `exclude_criteria`、`exclusions`；`纳入标准` / `排除标准` |
| `criteria` | `eligibility_criteria`、`eligibility`；`纳排标准` |
| `topic_terms` | `keywords`、`terms`、`search_terms`、`concepts`；`主题词` |
| `search_queries` | `queries`、`search_strings`；`检索式` |
| `databases` | `database`、`information_sources`；`数据库` |
| `protocol_text` | `protocol_description`、`screening_protocol_text`、`review_protocol_text`；`筛选流程说明`；也接受 `protocol`/`search_protocol`/`screening_protocol`/`prospective_protocol`/`methodology`/`methods`/`protocols` 容器中的长文本 |

扫描规则：在 case JSON 的 dict 容器（深度 ≤3）中收集；跳过记录字典（含 title/abstract 等记录字段的 dict）、含 `properties` 的契约/模式字典、路径中含 `output_contract` 等契约键名的分支，以及数字下标的列表元素。因此 `output_contract` 中的字段说明不会被误当作 scope。若 `protocol`/`screening_protocol`/`prospective_protocol`/`methodology`/`methods` 或 `search_strategy` 为长字符串（>160 字符且不含大写 AND/OR/NOT），按 `protocol_text` 解析：识别年份区间（`2015-2024`、`2015 to 2024`、`between 2015 and 2024`、`2015至2024`）、`English only`/`仅英文`、`Chinese only`/`仅中文`、全文必需（`full text must be available`/`全文必需` 等）以及 `RCTs only`/`仅限随机对照` 等表述，并在 `protocol.provided_protocol_text` 保留原文。

## 3. 标准编译（`build_criteria`）

### 3.1 显式条款（来自 case）

- 支持字符串条款列表、字典（如 `{"year": "2015-2024", "language": "English only", "study_type": "RCT or cohort", "fulltext": "required"}`），或带 `id`/`code`/`type`/`clause`/`text`/`statement`/`rule`/`rules`/`operator`/`priority`/`stage` 的结构化对象；`criteria` 标签支持 `include`/`inclusion`/`include_criteria`/`inclusion_criteria` 与 `exclude`/`exclusion`/`exclude_criteria`/`exclusion_criteria` 及其代码映射。
- 结构化 `rule`（单个或列表）会先做同义词规范化：字段如 `publication_year`/`pub_year`/`published_year`/`year_published`→`year`，`study_design`/`study_type`/`design`/`publication_type`/`doc_type`→`type`，`lang`/`languages`/`language_code`→`language`，`full_text`/`fulltext_available`/`has_full_text`→`has_fulltext`，`title_or_abstract`/`titleabstract`→`title_abstract`，`text`/`full_text_body`→`any_text` 等；运算符如 `>=`/`≥`/`gte`/`at_least`→`gte`，`==`/`=`/`eq`/`equals`→`eq`，`in`/`one_of`→`in`，`not in`/`not_in`→`not_in`，`contains`/`any_of`→`contains_any`，`exists`/`present`→`exists` 等。值支持 `value`/`values`/`threshold`；年份区间字符串会规范为 `[lo, hi]`，语言/类型字符串会包装为列表。
- 条款文本若可被解析为年份、语言或全文规则，则变成可机检规则；否则进入 `unchecked_clauses`（`reason="not_machine_checkable"`），保留原条款并注明需由执行者以 overrides 判定并给证据。
- `protocol.criteria_inventory` 汇总全部条款（机器可检条目含 `id/type/clause/machine_checkable/stage/source/rules`；不可机检条目含 `machine_checkable=false`、`reason`、`handling`、`stage=null`），并保留 `protocol.explicit_count` / `derived_count` / `version`。
- 显式条款的 `id`（如 demo 中的 E1/E2/E3）就是最终排除理由代码；未给 id 时自动生成 `E01` / `I01` 形式编号。

### 3.2 派生规则（来自 scope 字段）

| id | 触发字段 | 规则（规则为 True 表示触发排除） | 阶段 | 理由代码 | 优先级 |
| --- | --- | --- | --- | --- | --- |
| `D-year` | `year_min` / `year_max` | `year outside [lo, hi]` | title_abstract | E4 | 20 |
| `D-lang` | `language` | `language not_in [..]` | title_abstract | E5 | 21 |
| `D-type` | `study_types` | `type not_in [..]`（类型规范化后模糊匹配） | title_abstract | E3 | 22 |
| `D-fulltext` | `fulltext_required=true` | `has_fulltext eq false` | fulltext | E6 | 23 |
| `D-topic` | `topic_terms`（且无其他文本类规则） | `searchable not_contains_any topic_terms` | title_abstract | E1 | 90 |
| `D-question-topics` | 无 `topic_terms`、无其他文本类规则、研究问题非空且存在 `unchecked_clauses` | `searchable not_contains_any_variants`（词形变体：单复数/ing/ed） | title_abstract | E1 | 90 |

- 评估顺序：排除类条款优先，按 `(priority, id)` 升序，首个触发的排除成为记录的理由；其次是纳入类条款。
- 规则查询字段：`year`、`language`、`type`、`has_fulltext`、`searchable`（标题+摘要+关键词）、`title_abstract`、`any_text`（含全文）、`title`/`abstract`/`fulltext`/`keywords` 以及任意扩展字段（兼容上述字段同义词）。
- 运算符：`outside`、`between`、`gte`、`lte`、`gt`、`lt`、`eq`、`ne`、`in`、`not_in`、`contains_any`、`contains_all`、`not_contains_any`、`not_contains_any_variants`、`regex`、`exists`、`missing`（兼容 `>=`/`==`/`one_of` 等写法）。
- 元数据缺失：当规则依赖的字段缺失（如年份未知、语言未知、类型未知），求值返回 `None` 而非 False/True，在无其他规则决定时该记录判为 `uncertain`（理由代码 `U-metadata`），绝不静默排除。
- `unchecked_clauses` 中每条含 `id`、`type`、`clause`、`reason`、`handling`，并原样出现在结果的 `protocol.unchecked_clauses`，同时在 `uncertainty` 登记 `unchecked_criterion`。

### 3.3 版本与优先级策略

- `version` = 排序后的标准 JSON 的 SHA-256 前 16 位，任何 scope/标准变化都会改变版本。
- `priority_policy` 文本随结果输出，说明排除优先、首个触发理由与缺失元数据处理。
- `explicit_count` / `derived_count` 分别记录显式与派生标准数量。

## 4. 协议覆盖（protocol overlay）

- 来源：`--protocol FILE`、`/app/work/protocol.json`（如存在），或 overrides 中的 `protocol` 键。
- 行为：覆盖同名字段（空值忽略），随后重算派生标准与版本；每个变化字段写一条 `change_log` 记录：`{type:"protocol_overlay", field, from, to, detail}`。
- 示例：把 `year_min` 从 2015 改为 2021、`language` 从 `["en"]` 改为 `["en","zh"]`、`fulltext_required` 改为 `true`，所有记录按新标准重新筛选并可复算。

## 5. 案例给定约束与场景（constraints / scenario）

- `collect_case_constraints(raw)` 在 case 的 dict 容器（深度 ≤3，跳过输出契约分支与记录级 token 列表）中收集 `constraints` / `limits` / `limitations_of_use` / `boundaries` / `restrictions` / `requirements` / `guardrails` / `约束` / `限制条件` 等字段的字符串、列表或 `{id/code, constraint/text/description/statement/rule}` 对象，去重保序、最多 40 条。
- 这些约束原样保留到 `constraints` 的 `case_supplied` 条目（`source="case_input"`），并写入 `bounded_proposal.supplied_constraints`；存在案例约束时，`bounded_proposal.proposed_next_steps` 首步为 `constraint_respect`，明确后续步骤须在给定约束内。
- `collect_scenario(raw)` 读取顶层 `scenario` / `bounded_scenario` / `proposal_scenario` / `evaluation_scenario` / `场景` 字典，深拷贝保存到 `bounded_proposal.supplied_scenario`，并在变更日志登记 `case_constraints_registered`。
- `question_breakdown`、`materials`、案例约束与 task 契约回退都会在 `change_log` 留下对应条目（`question_from_task`、`contract_from_task_text`、`case_constraints_registered`、`material_files_discovered`、`source_material_loaded`），不静默改变结论。

## 6. 前瞻性方案流程与模板

结果中的 `protocol` 除条款清单外，还输出可供执行者按序照做的前瞻性方案段落：

| 字段 | 内容 |
| --- | --- |
| `version` / `versioning` | 方案版本号（`1.0`）与版本策略：任何 scope/条款/overlay 变化刷新 `criteria_version` 并登记 `change_log` |
| `question_breakdown` | 内嵌问题拆解快照（与顶层 `question_breakdown` 一致），保证方案自包含 |
| `search_plan` | 数据库列表、检索概念块 `concept_blocks`（含 `id`/`element`/`boolean` 与词项）、限制条件、字符串引用 `database_queries_ref="search_strategy.database_queries"`（完整逐库检索式在 `search_strategy`，避免重复占体积） |
| `screening_procedure` | 5 步流程：去重 → 题摘轮（排除/不确定/进入全文）→ 全文轮（含全文缺失处理）→ 人工复核（overrides 仅接受带证据条目）→ PRISMA 复算与报告 |
| `extraction_form` | 12 个统一提取字段模板（字段名、含义、来源优先级、缺失处理；含 `publication_type`/`funding`） |
| `appraisal_plan` | SLR-Lite 五维、0–2 分档、等级阈值与权重、暂定规则与人工复核点 |
| `synthesis_plan` | 按结局分组、方向计数、冲突规则、底线答案状态与确定性规则、空白与有界方案边界 |
| `human_review_checkpoints` | 检索前 / 筛选前 / 筛选中 / 综合前 / 交付前的检查清单 |

可直接复制改写的空白模板（概念块、逐库语法表、条款、筛选日志、提取表、评分、底线答案与空白、检查点）见 `references/templates.md`。
