# 质量评价、数据提取、冲突、综合、空白与不确定性

实现位于 `scripts/slr_appraise.py`（`appraise_record`、`_grade_rationale`、`extract_study`、`detect_conflicts`、`build_synthesis`、`synthesize_answer`、`build_search`、`detect_gaps`、`classify_direction`）。所有自动结果都只是对给定文本的启发式判断，并附带原文摘录与定位器供人工复核。

## 1. SLR-Lite 五维质量评价

维度（各 0–2 分，总分 0–10）：

| id | 中文 | 英文 | 强信号（2 分，节选） | 弱信号（1 分，节选） |
| --- | --- | --- | --- | --- |
| `question_clarity` | 研究问题与目的 | Question clarity | aim / objective / we investigated / 研究目的 / 旨在 | purpose / research question / focus |
| `design_reporting` | 研究设计与方法报告 | Design reporting | randomized / cohort / controlled trial / 随机对照 / 队列 | method / design / survey / cross-sectional / 方法 |
| `sample_context` | 样本与情境 | Sample and context | n = 数字 / 64 adults 等 / 样本量 / 受试者 | sample / participants / dataset / 样本 |
| `analysis_reporting` | 分析与结果报告 | Analysis reporting | p = 0.02 / 百分比 / confidence interval / effect size / 显著 / 置信区间 | result / analysis / found / 结果 |
| `limitations_bias` | 局限与偏倚披露 | Limitations and bias | limitation / conflict of interest / funding / 局限 / 偏倚 / 资助 | bias / caution / 限制 |

- 依据文本选择：全文 ≥60 字符 → `basis="fulltext"`；否则摘要 ≥40 字符 → `abstract`；否则标题 → `title`；否则 `metadata_only`。从本地材料/PDF 载入的全文同样进入 `fulltext` 并作为评价依据，抽取方式记录在结果 `materials.extraction_methods` 中。
- 否定守卫：信号前 28 字符内出现 no/not/none/without/never（或中文 无/未/没有/不）视为被否定，例如「No limitations were reported.」不计为局限披露。
- 任一维度有信号才计分；五个维度全无信号 → `grade="not_assessable"`、`total=null`、`weight=0.0`，并登记 `not_assessable_quality` 不确定性。
- 仅摘要/标题依据（非 fulltext）时 `provisional=true`，`notes` 说明，且 `high` 封顶为 `moderate`；同时登记 `appraised_without_fulltext` 不确定性。
- 等级区间与权重：`high` 8–10 → 1.0；`moderate` 5–7 → 0.75；`low` 0–4 → 0.5；`not_assessable` → 0.0。`grade_meaning` 给出解释文本；每条评价附 `grade_rationale`（说明总分、等级带、权重、暂定封顶/覆盖来源与人工复核提示）。`quality_appraisal.summary` 含 `how_grades_affect_conclusions`：说明权重如何汇总为结论置信度（权重组和阈值、冲突强制降级、暂定上限）。
- 案例自带 `quality` 字段会被解析并保存在 `provided_quality`，不覆盖自动评价（两者并列呈现）。
- Overrides：`overrides.quality[RID] = {"dimensions": {dim_id: {"score": 0|1|2, "quote": "...", "locator": "...", "evidence": "..."}}, "note": "..."}`；未给分数的维度记 `score=null`、`judgment="not_assessable"`；`basis="agent_override"`、`provisional=false`；总分与等级按同一区间重算。带 `quote`/`locator` 的证据会参与逐字核验。

## 2. 数据提取与证据定位器

- 提取字段：`population`、`intervention`、`comparison`、`outcome`、`design`、`sample_size`、`key_finding`、`effect`、`direction`、`limitations`、`setting`。优先读取记录里的同名字段或别名（如 participant(s)、exposure、comparator、endpoint、样本量、结局、局限、方向 等）；缺失时从摘要/全文的线索句提取。线索句识别同时覆盖英文与中文：关键发现线索含 `results/findings/showed/found/concluded/no significant` 及 `结果/结果显示/发现/表明/提示/结论/显著/无显著/未见/未发现/未观察到/升高/降低/改善` 等；样本量识别 `n = 数字`、`64 adults/participants`、`1200名老年人/参与者/患者` 等；局限线索含 `limitation/funding/conflict of interest` 与 `局限/偏倚/利益冲突/资助/不足`，否定表述（如 `No limitations were reported`）跳过。
- 每个字段值为 `{value, source, locator, quote, field, ...}`（视来源而定）；从文本线索句抽出的字段带 `matched_terms`（命中的线索词）与逐字 `quote`/`locator`，无证据时 `quote=null` 并在 `extraction_notes` 标明是文本抽取值而非人工核验；定位器格式 `field#sN[:Lline][start:end]`：`field` ∈ title/abstract/fulltext/keywords，`sN` 为句子序号（1 起），fulltext 额外带 `:L<行号>`，`[start:end]` 为在该字段原文中的字符偏移，切片必须与 `quote` 完全一致。元数据来源使用 `year:value`、`type:value` 等。
- 未找到的字段列入 `missing_fields`；`limitations` 的否定表述（如「No limitations were reported」）不视为已报告。
- 证据矩阵 `evidence_matrix` 每行：`{record_id, citation, fields, missing_fields, quality, evidence_locators}`；`fields` 内每格为 `{value, source, field, quote, locator, matched_terms?}`，`publication_type`/`design` 分列避免重复列名。

## 3. 方向分类与冲突

- `classify_direction(text)` 返回 `(direction, matched_terms)`，优先级：`null`（no significant/not associated/no difference/无显著/无关联/无差异/未发现/未观察到/未见显著 等）> `mixed`（正负词同时出现）> `positive`（improved/increased/higher/提高/改善/升高/上升/提升/增大/优于 等）> `negative`（declined/worse/reduced/降低/减少/下降/减弱/恶化/变差 等）> `unclear`。方向判定基于已提取的 `key_finding` 文本及其定位器。
- `norm_direction_value` 可将案例自带方向值规范为 positive/negative/null/mixed。
- `detect_conflicts(included_recs, extractions)` 仅对已纳入研究运行，按结局域分组：`_assign_outcome_keys` 把缺少 `outcome` 的记录并入单一显式键（如 `unspecified_outcome`），避免缺失结局与有结局记录被人为拆成多组；
  - `directional_conflict`：同时出现 positive 与 negative 方向；
  - `mixed_including_null`：存在 null 与明确方向（或 mixed）并存；
  - 每条冲突含 `{id, outcome, outcome_key, type, severity, records, detail}`，`records` 内逐条并排给出 `record_id/direction/quote/locator/finding/grade`（冲突双方的方向、原文摘录、定位器与质量等级并列展示）。

## 4. 证据综合（`build_synthesis`）

- `claims` 列表，类型：
  - `material_fact`：逐条纳入研究的关键发现（附 quote 与 support 记录）；
  - `inference`：跨研究归纳（受质量权重、冲突、样本与不确定性影响，通常置信度较低并附范围说明）；
  - `uncertain`：冲突、证据不足或仅基于不可评估质量研究时，明确标注「不确定、不足以支持结论」。
- 每条 claim：`{id, type, statement, evidence, supporting_record_ids, confidence, scope_note}`。
- `summary`：纳入数、等级分布、方向分布、冲突数、claim 计数、`scope_note`（结论仅限所给语料与文本）以及 `answer_status` / `certainty`。
- `synthesis.answer`（底线答案）：`{question, status, certainty, statement, outcome_label, dominant_direction, direction_counts, direction_record_ids, supporting_record_ids, caveats, what_cannot_be_concluded, scope_note}`；`status` ∈ `no_included_studies`（无纳入）/ `consistent_within_corpus`（语料内方向一致）/ `conflicting_evidence`（存在方向冲突或含 null 冲突）/ `inconclusive`（证据不足或不可评价）；`certainty` 由质量权重与冲突共同决定（存在冲突时强制 `low`）。`statement` 写明纳入数、结局、方向与记录 ID，`caveats` 与 `what_cannot_be_concluded` 显式列出语料边界、暂定质量、检索未执行等限制；`executive_summary` 会引用该底线答案。
- `confidence` 顶层块汇总总体证据置信度及推理类 claim 的置信度。

## 5. 研究空白（`detect_gaps`）与不确定性

- 空白类型：`no_included_studies`（无纳入研究）、`temporal_gap`（scope 年份范围内有空缺年份）、`language_coverage`（纳入语料未覆盖 scope 允许语言）、`aspect_coverage`（scope 主题词/方面在纳入研究中缺失）、`extraction_gaps`（多个纳入研究缺少可提取字段，如 population/comparison/effect/limitations）、`conflicting_evidence`（存在未解决冲突）、`screening_uncertainty`（存在未解决的不确定筛选决定）；每条含 `{id, type, detail, basis, scope:"within_supplied_corpus_only"}`。
- 不确定性登记 `uncertainty`（`{id, type, detail, record_ids, effect_on_conclusion}`）覆盖：`question_missing`、`records_not_found`、`criteria_missing`、`unchecked_criterion`、`search_not_executed`、`search_query_missing`、`search_zero_hit_terms`、`search_misses_included`、`appraised_without_fulltext`、`not_assessable_quality`、`conflicting_evidence`、`screening_disagreement`、`screening_uncertain`、`source_unavailable`、`override_issue`、`pipeline_failed` 等。其中 `source_unavailable` 对应来源读取错误，`screening_disagreement`/`screening_uncertain` 对应案例自带决定与规则分歧或待人工判定的记录。
- 所有空白与不确定性均限定「仅基于所给语料」，不推断外部文献是否存在。

## 6. 模板

- 提取表、SLR-Lite 评分档位、底线答案措辞、空白与有界方案、人工复核检查点的空白模板见 `references/templates.md` 第 4–7 节。
- CLI 伴随产物 `evidence_matrix.csv` 与 `quality_appraisal.csv` 分别给出证据矩阵核心列（含定位器/引文）与五维评分/等级/权重/理由，便于独立复核。
