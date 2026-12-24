# 可复用模板（检索、筛选、提取、评价、综合）

本文件提供可直接复制改写的空白模板与检查表。模板只规定结构与记录方式，不预设任何具体领域结论；所有判断必须来自案例提供的语料与人工给出的证据。占位符写成 `<...>`。示例均为虚构占位，不是正式结果。

## 0. 使用方式

1. 把模板中的 JSON 块复制到 `/app/work/protocol.json`（或案例的 `protocol` 字段）后再运行 `slr.py run`；每次修改会记入 `change_log` 并刷新标准版本号。
2. 需要人工判断的条目写入 `/app/work/overrides.json` 的 `screening` / `quality`，必须附原文引文与定位器 `<field>#sN[start:end]`，脚本会逐字核验。
3. 模板字段只使用结果契约已有的顶层与子键；不要新增未声明字段来绕过自检。
4. 所有"下一步""建议"只能基于所给语料，必须写明对应约束编号（`K01`...）与未主张项。

## 1. 检索方案模板

### 1.1 概念块（concept block）

```json
{"id": "C1", "element": "population", "boolean": "OR",
 "synonyms": ["<同义词1>", "<英文变体>", "<缩写>"],
 "controlled_terms": [{"term": "<受控词>", "vocabulary": "MeSH", "status": "proposed_not_verified"}],
 "intent": "<该概念在问题中的角色>"}
```

- `element` 取 `population` / `intervention` / `comparison` / `outcome` / `topic` / `context`（与 `question_breakdown` 一致）。
- `controlled_terms` 只登记"拟使用/建议核对"的受控词并标明 `status`，离线环境不声称已验证词表版本；未确认时保持 `proposed_not_verified`。
- 同义词按语言与拼写变体展开（连字符/空格、单复数、中英文别名）；不要塞入会引入无关文献的宽泛词。

### 1.2 逐库检索式速查

| 数据库 | 字段语法 | 布尔与截词 | 默认限制 |
| --- | --- | --- | --- |
| PubMed | `[Title/Abstract]`、`[MeSH Terms]` | `AND`/`OR`/`NOT`，引号短语，`*` | 语言、年份、物种 |
| Web of Science | `TS=(...)`、`TI=`、`AB=` | `AND`/`OR`/`NOT`，引号，`*` | 年份区间、文献类型、语言 |
| Scopus | `TITLE-ABS-KEY(...)` | `AND`/`OR`/`NOT`，引号，`*` | `PUBYEAR >`、`DOCTYPE`、`LANGUAGE` |
| Embase | `:ti,ab,kw`、`/exp` | `AND`/`OR`/`NOT`，`*`，`NEAR/n` | 年份、语言、研究类型 |
| CNKI | `SU=('...')`、`TI=`、`AB=` | `AND`/`OR`/`NOT`，中文引号 | 年份、来源类别 |
| Google Scholar | 无字段控制，仅短语与 `-排除` | 不支持嵌套布尔 | 仅作补充，注意不可复现性 |
| 通用/本地语料 | `field=value` 或全文关键词 | 复用 `slr_query.py` 语法 | 只评测所给记录 |

每条逐库检索式至少记录：数据库、完整可粘贴字符串、字段、限制、日期范围、预计执行日期（离线未执行时保留 `search_date.status="not_executed_offline"` 与 `value=null`）。

### 1.3 检索方案检查表

- [ ] 每个核心概念至少有一个概念块，块内同义词 ≥2（单概念问题可为 1）。
- [ ] 每个数据库都渲染出完整检索式，字段与截词规则一致，未混用别库语法。
- [ ] 限制（年份/语言/类型）与 `scope` 和纳排标准一致，并写明理由。
- [ ] 在给定语料上运行验证：`validation.scope="supplied_corpus_only"`、`combined_boolean`、`misses_included`、`included_recall`；如组合式漏检已纳入记录，查看 `relaxed` 备选式与说明。
- [ ] 明确声明未联网执行检索；本地命中率不代表真实数据库查全率。

## 2. 纳排标准模板

```json
{"id": "I1", "type": "inclusion", "text": "<可执行的纳入条款>",
 "rule": {"field": "study_type", "op": "in", "value": ["rct", "cohort"]},
 "priority": 1, "machine_checkable": true, "stage": "title_abstract"}
```

```json
{"id": "E2", "type": "exclusion", "text": "<排除理由>", "rule": null,
 "priority": 2, "machine_checkable": false, "stage": "fulltext",
 "manual_check": "<人工核对要点>"}
```

- 显式条款优先于 scope 派生规则；每条排除理由用唯一代码（`E1`...）并在全流程复用。
- 含全文才可判断的条款标 `machine_checkable=false`，不要伪造自动通过；在 `protocol.criteria_inventory` 与 `unchecked_clauses` 中保留。
- 冲突策略：条款优先级相同时，排除条款与纳入条款冲突的记录先标 `uncertain` 并登记 `screening_uncertain`，由带证据的 overrides 决定。
- 标题摘要轮与全文轮的条款范围可不同（`stage` 字段），全文轮纳入自动继承题摘轮已通过的纳入条款。

## 3. 两轮筛选日志模板

流程：题摘轮（去重后全部记录）→ 仅纳入记录进入全文轮 → 全文不可读按全文缺失条款处理并登记不确定性 → 人工复核仅通过 overrides 覆盖并附原文引用。

每条决定记录模板（对应结果中的 `screening.decisions` 条目）：

| 字段 | 取值/说明 |
| --- | --- |
| `record_id` | 规范化记录 ID |
| `stage` | `title_abstract` / `fulltext` |
| `decision` | `include` / `exclude` / `uncertain` |
| `reason_code` | 排除或存疑理由代码（纳入为 `include` 或条款集合） |
| `reason` | 一句话理由，引用条款或事实 |
| `matched_criteria` | 纳入条款 ID 列表，或 `no_exclusion_triggered` |
| `criteria_checked` | 实际检查过的条款 ID |
| `evidence` | 至少一条 `{field, locator, quote}`，切片与原文逐字一致 |
| `source_of_decision` | `rule_engine` / `case_provided` / `agent_override` |

- 证据回退：全文轮 `fulltext → abstract → title`，题摘轮 `abstract → title → fulltext`；不得无证据纳入。
- 无理由的排除覆盖会被拒绝并记入 `override_issues`；规则与案例自带决定不一致时登记 `screening_disagreement`，人工核对后再覆盖。
- PRISMA 恒等式与 10 个 flow 框由程序自动复算；不要手改计数。

## 4. 数据提取表模板

统一按固定字段记录，每个字段保留来源定位器与逐字引文；缺失写 `null` 并说明原因，不推算、不补造。

| 字段 | 含义 | 来源优先级 | 缺失处理 |
| --- | --- | --- | --- |
| `design` | 研究设计 | 全文方法 > 摘要 > 标题 | `not_reported` |
| `population` | 人群/对象 | 全文 > 摘要 | `not_reported` |
| `intervention` | 干预/暴露 | 全文 > 摘要 | 不适用则 `not_applicable` |
| `comparison` | 对照 | 全文 > 摘要 | `not_reported` |
| `outcome` | 结局指标 | 全文结果 > 摘要 | `not_reported` |
| `effect` | 效应量与方向 | 全文结果 > 摘要 | 仅提取原文数值与方向，不换算 |
| `sample_size` | 样本量 | 全文方法 > 摘要 | 仅保留原文数字 |
| `follow_up` | 随访/时长 | 全文 > 摘要 | `not_reported` |
| `setting` | 场景/地区 | 全文 > 摘要 | `not_reported` |
| `publication_type` | 文献类型 | 题录 > 原文 | 保留原始值 |
| `limitations` | 作者自述局限 | 全文讨论 > 摘要 | `not_reported` |
| `funding` | 资助/利益冲突 | 全文声明 > 摘要 | `not_reported` |

- 数值提取模板：`<组别>: <数值><单位> (<统计量>, <p值>) -- "<逐字引文>" @ <locator>`。
- 文本抽取与人工核对分别记录；`extraction_notes` 会说明文本值来源与引文核验的区别。

## 5. 质量评价模板（SLR-Lite）

五维：`question_clarity`（问题/目标清晰）、`design_reporting`（设计与方法报告）、`sample_context`（样本与情境）、`analysis_reporting`（分析与结果报告）、`limitations_bias`（局限与偏倚）。每维 0–2 分：

- 2 = 有明确且可定位的陈述；1 = 部分/含糊；0 = 缺失或明确未报告；无法判断 = `not_assessable`。
- 总分 ≥8 `high`（权重 1.0）、5–7 `moderate`（0.75）、≤4 `low`（0.5）、无法评价 `not_assessable`（0.0）。
- 仅题录/摘要依据时 `provisional=true`，`high` 封顶 `moderate`；否定守卫：如 "No limitations were reported" 不算披露局限。
- 每个维度附 `quote` 与 `locator`；`grade_rationale` 由程序生成，人工覆盖时写明为何升降档。

人工覆盖模板：

```json
{"quality": {"<record_id>": {"dimensions": {
  "limitations_bias": {"score": 2, "quote": "<原文>", "locator": "<field>#sN[Lline][start:end]"}},
  "note": "<升/降档理由>"}}}
```

## 6. 综合、底线答案与空白模板

1. **分组**：按 `outcome`（缺失时并入显式 `unspecified_outcome` 组）分组，列出每组方向计数与记录 ID，不把不同结局混在一起下结论。
2. **方向规则**：`null`（未发现/无显著差异）优先于 `mixed` 与单一方向；识别到方向冲突时登记 `directional_conflict`，含无效应时用 `mixed_including_null` 并并排展示双方证据。
3. **底线答案模板**：`status` 为 `no_included_studies` / `consistent_within_corpus` / `conflicting_evidence` / `inconclusive` 之一；`statement` 写明纳入数、结局、方向与记录 ID；`certainty` 由质量权重与冲突共同决定（`how_grades_affect_conclusions`）；`caveats` 与 `what_cannot_be_concluded` 必须点明语料范围、质量暂定、检索未执行等限制。
4. **主张分级**：`material_fact`（有直接引文/记录事实）、`inference`（跨记录归纳，标置信度）、`uncertain`（证据不足或冲突）分别标注，不把推论写成事实。
5. **研究空白模板**：无纳入研究、年份空白、语言空白、结局方面缺失、数据提取缺口、证据冲突未解、筛选存疑等；每条空白写明"基于所给语料"及对应记录/字段。
6. **有界方案模板**：步骤编号 + 对应约束编号 `Kxx` + 所需人工审批门 + 未主张项（如不声称真实世界疗效、不替代数据库检索）；只引用语料内已有的证据与空白。

## 7. 人工复核检查点

| 时点 | 检查项 |
| --- | --- |
| 检索前 | 问题拆解/PICO 是否正确；概念块与同义词是否覆盖问题；逐库语法与限制是否一致 |
| 筛选前 | 条款是否可执行；不可机检条款是否列出；reason_code 是否唯一 |
| 筛选中 | 纳入决定是否绑定条款与证据；分歧与不确定是否有说明；PRISMA 计数是否守恒 |
| 综合前 | 质量评价依据是否充分；暂定标记是否保留；方向与冲突是否并排展示 |
| 交付前 | `verify` 15/15；契约字段齐全；`output_budget` 是否触发裁剪及裁剪阶段；`status` 与限制声明是否如实 |
