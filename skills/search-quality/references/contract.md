# 输出契约与字段映射

`run` 与 `demo` 写出 `result.json`。契约以 `/input/case.json` 的 `output_contract`（或 `contract`、`required_fields`、`output_fields`、`must_include`，可嵌套在 `input`/`task` 等容器内，也可来自输入目录的 `output_contract.json`/`*contract*.json` 伴随文件）为准：契约可为字符串列表、字段说明字典、含 `fields`/`required_fields`/`output_fields`/`required`/`must_include` 的包装对象、JSON Schema 的 `properties`（或 `schema_fields`）对象或单键包装对象（如 `{"result.json": [...]}`、`{"result": {...}}`、`{"output": {...}}`），`version`/`schema`/`description`/`notes` 等元数据键会被忽略；原契约的每个字段名都会出现在 `result.json` 顶层，同时始终保留本 Skill 的固定字段。

## 1. 固定顶层字段

| 字段 | 内容 |
| --- | --- |
| `schema` | `search-quality/1.0` |
| `case_id` | 原样保留输入 `case_id`；缺失时为 `unknown-case` 并在不确定性中说明 |
| `query` | 从 `research_question` / `question` / `query` / `topic` / `title` 读取的研究问题 |
| `status` | `complete`、`partial`、`empty_no_candidates`、`failed_input` |
| `status_detail` | 已完成内容、限制原因（如弃权文档、待人工筛选、空候选集） |
| `candidates` | 全部候选（输入原序归并后按决策组—分数—年份—ID 排序），含元数据、来源、分数、`decision`、`reason_codes`、`reason`、`rank`、`duplicate_of`，以及 `urls`、`identifiers`（`pmid/pmcid/arxiv/openalex` 与输入 `is_fixture`/`synthetic*` 夹具标记等）、`keywords`、`reference_count`、`references_resolved`、`cited_by_in_corpus`；重复记录保留者缺失的元数据可由同组记录补齐并重算分数 |
| `ranking` | 与 `candidates` 同序的排序表：`rank`、`doc_id`、`score`、`decision`、`reason_codes`、`duplicate_of` |
| `evaluations` | 每篇文献的逐检查点评价、偏倚领域与总体等级（含 `overall.rule_trace`、`overall.dimension_counts`）、四类评价维度 `appraisal_dimensions`（列表，每项 `id`/`label_zh`/`level`/`level_label`/`checkpoint_ids`/`grade_counts`/`evidence_quotes`/`summary`） |
| `evidence_index` | 所有证据锚点的扁平索引（`E0001` 起） |
| `references` | 候选参考文献（`R0001` 起）与输入引用图边（`G0001` 起）的索引：`ref_id`、`source_doc_id`、`doi`、`title`、`year`、`venue`、`authors`、`resolved_doc_id`（语料内匹配到的 `doc_id` 或 `null`）、`match_by`（`doi`/`title`/`id`/`input_graph`/`null`）、`self_reference`；输入引用图条目另带 `origin: input_reference_graph` |
| `omissions` | 漏筛/合并/剔除/缺点/受限全文等遗漏说明 |
| `conflicts` | 同一 ID、同一 DOI 或同一标题的元数据冲突 |
| `query_log` | `research_query`、`queries`（输入顶层/嵌套/伴随工作流中的 `queries`/`query_log`/`search_log`/`query_history`/`searches` 或含查询键的 workflow 对象原样回显，否则为 `[query]`）、`queries_source`（`input_workflow`/`case_query`/`none`）、`query_terms`、`field_weights`、`thresholds`、`executed_iterations`（恒为 1） |
| `tracking` | `input_workflow_present`（输入含有的工作流/引用图/导入状态键，排序）、`input_workflow_echo`（原样回显）、`reference_graph`（`stats` 与 `edges`，边为 `from`/`to`/`via`/`ref_id`，输入引用图边带 `origin`；有输入引用图时 `stats.input_graph` 给出 `source_keys`/`nodes_total`/`edges_total`/`edges_indexed`/`edges_resolved_in_corpus`/`edges_external_or_unresolved`/`applied:false`/`note`）、`reference_graph_applied`（恒为 `false`）、`workflow_executed`（恒为 `false`）、`import_scope`（有导入/增量/状态类输入时为 `organizer_local_incremental`，否则 `none`）、`import_state_applied`（恒为 `false`）、`note` |
| `uncertainty` | 弃权、缺失元数据、预印本、类型推断、规则未报告、无工作流/输入检查点来源、organizer-local 增量导入状态只回显不应用、`scope_limits_declared` 等 |
| `search_summary` | 查询词、阈值、加权、筛选计数、遗漏、冲突、方法说明（不含 `screened`/`references`/`reference_graph`/`tracking_input`） |
| `eval_counts` | 文档数、检查点数、已报告/未报告/弃权数、证据数、总等级分布、`rubric_source`（`builtin`/`input`） |
| `rubric` | 量表概览：`version`、`source`（`input`/`builtin`）、`checkpoint_count`、`items`、`thresholds`；输入量表时 `source: input`，条目来自输入或伴随 `*rubric*.json`/编号列表 `.md`，每项含 `id`/`dimension`/`dimension_label`/`question`/`bias_domain`/`cue_source`；内置量表时另含 `dimensions`、`bias_domains`，条目含 `id`/`dimension`/`dimension_label`/`question` |
| `appraisal_dimensions` | 每篇评价文档的四类维度汇总，形如 `[{doc_id, dimensions: [...]}]`；`dimensions` 含四项（`id` 依次为 `research_design` 研究设计与样本、`measurement_and_analysis` 测量分析与报告完整性、`bias_risk` 偏倚风险、`evidence_sufficiency` 证据充分性），每维含 `id`、`label_zh`、`level`、`level_label`、`checkpoint_ids`、`grade_counts`、`evidence_quotes`、`summary` |
| `review_queue` | 人工复核队列（`queue_id` 为 `H0001` 起）：`doc_id`、`reason_code`（`borderline_review`/`high_concern`/`some_concern`/`abstained_insufficient_evidence`/`not_reported_checkpoints`/`missing_metadata`/`conflict:*`/`duplicate_merged`）、`priority`（`high`/`medium`/`low`）、`detail`、`suggested_action` |
| `scope_limits` | 显式边界声明：`live_remote_coverage`、`global_novelty_or_latest_publication_claim`、`fabricated_full_text_or_citation_or_status_claim`、`remote_fetch_or_database_calls` 均为 `false`，另含 `citation_verification`（仅链接所供应记录及其参考文献，不做外部核验）、`input_scope`（仅 organizer 供应的本地材料，伴随工作流/rubric/契约/引用图只回显与索引）与 `note` |
| `contract_fill` | 每个契约字段的填充来源与状态 |
| `run_meta` | 版本、`rubric_source`、方法、`rubric_thresholds`（总体等级阈值）、`screening_thresholds`（筛选阈值）、`reference_graph_stats`、确定性/离线声明、`self_check` |
| `change_log` | 生成步骤记录 |

## 2. 候选条目字段

`doc_id`、`title`、`year`、`venue`、`doi`、`authors`、`urls`、`identifiers`、`keywords`、`availability`（`full_text` / `abstract_only` / `metadata_only` / `restricted`）、`study_type_declared`、`missing_fields`、`score`、`matched_terms`（词→最高命中的字段）、`decision`、`reason_codes`、`reason`、`rank`、`duplicate_of`、`reference_count`、`references_resolved`、`cited_by_in_corpus`、`source`（`kind` 与 `notes`）。`missing_fields` 中的 `identifier_url` 仅在既无 URL 也无 DOI/PMID/PMCID/arXiv/OpenAlex 标识时出现。

- `decision=include`：加权匹配分 ≥ 2.0 且未被硬性排除。
- `decision=borderline_review`：分数在 [1.0, 2.0)、查询缺失，或查询含中文但双语词表扩展后仍零重叠（`cross_language_low_overlap`），需人工筛选。
- `decision=exclude`：`missing_metadata`（无标题且无摘要）、`year_out_of_range`、`exclusion_criterion`、`duplicate_record`、`no_query_overlap`。

`reason_codes` 可同时多个；所有非 include 结论、重复、缺失字段、非全文都进入 `omissions`，其中 `affects_decision` 标明是否影响取舍。

查询含中文时，`query_terms` 会附带内置双语词表扩展出的英文检索词（如 高血压→hypertension、blood pressure；远程监测→telemonitoring；随机对照→randomized controlled trial），与中文二元组一并写入 `query_log.query_terms` 并参与加权匹配；扩展后仍零重叠的中文查询记录转 `borderline_review`（`cross_language_low_overlap`），不静默排除。

## 3. 评价条目字段

每篇：`doc_id`、`title`、`year`、`study_type`、`study_type_source`（`declared` / `rule_score` / `rule_none`）、`availability`、`preprint`、`rubric_version`、`rubric_source`、`missing_fields`、`checkpoints`、`bias_domains`、`overall`、`appraisal_dimensions`、`evidence`、`uncertainty`。

每个检查点：`id`、`dimension`、`dimension_label`、`question`、`status`、`status_label`、`grade`、`grade_label`、`rationale`、`evidence`、`risk_evidence`；输入检查点清单时另带 `cue_source`（`explicit` / `derived`）与 `bias_domain`。`overall` 含 `grade`、`label`、`counts`、`dimension_counts`、`concern_ratio`、`rule_trace`、`abstained`。每个偏倚领域含 `domain`、`label_zh`、`level`、`label`、`checkpoint_ids`、`worst_checkpoint_id`、`worst_status`、`worst_grade`、`finding`、`evidence_quotes`、`checkpoint_details`（逐检查点 `evidence_quotes` 与 `rationale`）。

- 输入检查点清单（`rubric`、`quality_rubric`、`rubric_items`、`appraisal_items`、`quality_checklist`、`checklist`、`quality_criteria` 等）存在时，每篇文档只评输入的条目：`id` 取 `id`/`item_id`/`code`/`key`/`number`（或自动 `Q01` 起），`dimension` 取声明值或按条目文本猜测（`design`/`sample`/`measurement`/`analysis_reporting`/`other`），`cues` 取显式 `keywords`/`cues`/`evidence_cues`/`terms`/`indicators`/`markers`/`signals`，风险线索取 `risk_cues`/`risk_keywords`/`red_flags`/`risks`/`warning_signs`；两者皆无时从问题文本派生（英文词附词干变体、中文问题经内置双语词表扩展英文线索并补筛选后的中文二元组），标 `cue_source: derived` 并在 `rationale` 与 `uncertainty` 提示需人工确认；显式中文关键词也会自动扩展对应英文线索；也支持“维度→条目列表”的字典写法（如 `{"dimensions": {"design": ["问题", {...}], "sample": [...]}}` 或顶层 `{"design": [...], "sample": [...]}`），列表中的字符串/对象会展开并自动带维度，ID 默认 `<维度>-01` 起，问题文本键还可用 `prompt`/`statement`/`check`/`indicator` 等。
- 此时 `rubric_version` 为 `input-rubric/1.0`，`eval_counts.rubric_source` 与 `run_meta.rubric_source` 为 `input`；枚举/措辞完全照输入条目，不替换成内置量表。偏倚领域归并优先使用检查点的 `bias_domain`，否则用内置映射。

## 4. 契约字段映射

`fill_contract` 先看契约字段名是否已是顶层固定字段（`case_id`、`query`、`candidates`、`evaluations`、`evidence_index`、`omissions`、`conflicts`、`status`、`uncertainty`、`search_summary`、`ranking`、`references`、`query_log`、`tracking` 等），是则标 `native` 并保留原生类型（例如 `status` 仍是字符串）；其余按字段名小写包含匹配，按下列顺序先到先得（先 `case_id`、引文、排序、过程追踪、查询日志，再证据与评价，再候选与检索摘要，最后状态）：

| 目标字段 | 字段名包含的关键词 |
| --- | --- |
| `case_id` | `case_id`、`caseid`、`case id` |
| `references` | `reference`、`citation_graph`、`citation graph`、`cited_by`、`cited-by`、`参考文献`、`引文网络` |
| `ranking` | `ranking`、`rank`、`ordering`、`排序` |
| `tracking` | `iteration`、`round`、`import`、`workflow`、`tracking`、`history`、`provenance`、`incremental`、`state`、`transcript`、`迭代`、`导入`、`追踪`、`过程` |
| `query_log` | `query_log`、`queries`、`search_log`、`检索式`、`查询` |
| `evidence_index` | `evidence`、`quote`、`anchor`、`citation`、`证据`、`引用` |
| `evaluations` | `evaluat`、`apprais`、`quality`、`rubric`、`assessment`、`judgment`、`judgement`、`finding`、`rating`、`bias`、`评价`、`质量` |
| `omissions` | `omission`、`missing`、`gap`、`遗漏`、`缺失` |
| `conflicts` | `conflict`、`duplicate`、`冲突`、`重复` |
| `uncertainty` | `uncertain`、`limitation`、`disclaimer`、`abstain`、`claim`、`不确定`、`局限`、`声明` |
| `candidates` | `candidate`、`screening`、`screen`、`search_result`、`papers`、`literature`、`corpus`、`records`、`selected`、`候选`、`筛选`、`文献` |
| `search_summary` | `search`、`scope`、`criteria`、`检索`、`范围` |
| `review_queue` | `review_queue`、`manual_review`、`human_review`、`needs_review`、`待复核` |
| `scope_limits` | `scope_limit`、`scope`、`boundary`、`coverage`、`claim`、`边界`、`范围限制` |
| `status_detail` | `status`、`状态` |

特例（先于上表）：字段名同时含 `workflow`/`iteration`/`history`/`log`/`incremental` 与 `reference`/`citation`/`import` 时归 `tracking`；含 `rubric`/`checklist`/`instrument` 且不含 `evaluat`/`apprais`/`assess`/`score`/`quality` 时归 `rubric`；含 `appraisal` 与 `dimension`/`domain` 时归 `appraisal_dimensions`；固定顶层新增字段 `rubric`、`appraisal_dimensions`、`review_queue`、`scope_limits` 本身就是原生字段。

例：`ranked_literature` → `ranking`，`references` / `cited_by` / `reference_graph` → `references`，`import_state` / `iterations` / `reference_workflow` → `tracking`，`queries` → `query_log`，`evidence_records` → `evidence_index`，`quality_appraisals` / `quality_judgments` / `appraisal_rubric` → `evaluations`，`screening_rationale` / `literature_items` → `candidates`，`limitations` / `claim_boundaries` → `uncertainty`，`checklist_items` → `rubric`，`manual_review_queue` → `review_queue`；`reviewer_notes` 不匹配任何关键词，写 `placeholder`。

未被映射的契约字段写入 `{"status": "not_produced", "reason": "..."}` 并在 `contract_fill` 标记 `placeholder`；不删除字段、不编造内容。若隐藏案例字段语义与上表不同（例如契约要求特定的 `ranked_literature` 或 `missing_items` 结构），保留脚本结果，按 `task.md` 的字段说明用模型推理把相应固定字段的值整理到该字段，并在 `contract_fill` 改为 `mapped`、在 `uncertainty` 记录改动。`case_id` 永远不得改写。

## 5. 状态取值

- `complete`：有候选，所有评价文档均可读全文，且无需人工筛选的边界记录。
- `partial`：完成筛选与可得范围内的评价，但存在仅有摘要/元数据/受限全文、`borderline_review` 或冲突等待处理项；`status_detail` 列出原因。
- `empty_no_candidates`：输入无候选，不编造文献。
- `failed_input`：输入无法解析；CLI 返回退出码 2 与 `error/message`，同时把如实的空壳结果写到 `<outdir>/result.json`（`case_id` 尽量从原文提取，否则 `unknown-case`；空候选/排名/评价/证据/引用，`query_log` 与 `tracking` 占位，`uncertainty` 以 `input_failed:` 开头，`self_check.ok=false`）和 `<outdir>/verify.json`；可按 `task.md` 继续补充，但不得编造。

## 6. 调用示例（自造样例）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/sq_cli.py" demo /app/work/sq-demo
python3 -B "$S/scripts/sq_cli.py" run /input/case.json /app/work/sq-out --input-dir /input
python3 -B "$S/scripts/sq_cli.py" verify /input/case.json /app/work/sq-out/result.json
python3 -B "$S/scripts/sq_cli.py" baseline /input/case.json /app/work/sq-baseline --input-dir /input
cp /app/work/sq-out/result.json /app/output/result.json
```

`demo` 使用 `assets/case_demo.json`（10 条虚构记录，含 RCT、单臂试点、队列、系统评价、病例对照、重复记录、预印本、超年限、命中排除词、仅元数据）。输出包含 `result.json`、`screening.json`、`evaluations.json`、`verify.json`、`naive_screening.json`、`naive_evaluations.json`、`comparison.json`。示例契约字段 `reviewer_notes` 未映射，演示 `placeholder` 行为；合成 demo 中 `review_queue` 有 16 条待人工复核项。

若 `output_contract` 还规定了字段类型（如 `candidates` 必须为列表），本映射保持该类型；`status` 是原生字符串字段，契约要求 `status` 时直接得到该字符串（`contract_fill.status` 标 `native`），详细原因见 `status_detail`。若契约明确要求 `status` 为对象等其他形态，请在保留原值的前提下按 `task.md` 调整并在 `contract_fill` 与 `uncertainty` 注明。


## 7. 示意输出（节选，自造合成样例）

以下字段形态取自 `assets/case_demo.json`（虚构合成样例）运行 `demo` 后的 `result.json`，为便于阅读省略了其余字段与数组元素；实际输出始终包含第 1 节全部固定字段与完整数组。自造样例，不代表官方评分。

```json
{
  "case_id": "demo-sq-001",
  "status": "partial",
  "candidates": [
    {"doc_id": "trial-alpha", "title": "Telemonitoring of home blood pressure in hypertensive adults: a randomized controlled trial (fictional demo)", "year": 2021, "rank": 1, "score": 27.0, "decision": "include", "reason_codes": ["relevant_by_lexical_rank"]}
  ],
  "evaluations": [
    {
      "doc_id": "trial-alpha",
      "overall": {"grade": "some_concerns", "label": "存在一定担忧", "abstained": false, "rule_trace": ["some_concern=2, not_reported=0/17 -> some_concerns"]},
      "checkpoints": [
        {
          "id": "D3", "status": "reported_with_concern", "grade": "some_concern",
          "rationale": "positive cue and risk cue both present; risk cue: open-label",
          "evidence": [{"quote": "We conducted a randomized controlled trial enrolling adults with hypertension from two outpatient clinics.", "block_id": "trial-alpha-b000", "page": 2, "section": "Methods", "paragraph": 0, "sentence_index": 0, "char_start": 0, "char_end": 106, "match_type": "positive", "cue": "re:randomi[sz]ed", "quote_sha256": "7e399fcd9a4a00fc"}],
          "risk_evidence": [{"quote": "The trial was open-label and participants were not blinded to group allocation.", "block_id": "trial-alpha-b000", "page": 2, "section": "Methods", "match_type": "risk", "cue": "open-label", "severe": false}]
        }
      ]
    }
  ],
  "evidence_index": [
    {"evidence_id": "E0001", "doc_id": "trial-alpha", "checkpoint_id": "D1", "quote": "We conducted a randomized controlled trial enrolling adults with hypertension from two outpatient clinics.", "block_id": "trial-alpha-b000", "page": 2, "section": "Methods", "char_start": 0, "char_end": 106, "quote_sha256": "7e399fcd9a4a00fc"}
  ],
  "review_queue": [
    {"queue_id": "H0001", "doc_id": "trial-high", "reason_code": "high_concern", "priority": "high", "detail": "overall grade high: high_concern=1 >= 1 -> high", "suggested_action": "manual full-text appraisal; do not rely on automated grade alone"}
  ],
  "contract_fill": {
    "case_id": {"status": "mapped", "source": "case_id", "value_type": "str"},
    "reviewer_notes": {"status": "placeholder", "source": null}
  }
}
```

说明：`risk_evidence` 命中句 `The trial was open-label and participants were not blinded to group allocation.` 只作为风险证据；同句 `not blinded` 不会因正向线索 `blind` 被误记为已设盲，`block_id`/`char_start`/`char_end`/`quote_sha256` 均可由 `verify` 回查。示例契约字段 `reviewer_notes` 未映射，保留 `{"status": "not_produced", "reason": ...}` 占位（`contract_fill` 中记为 `placeholder`）。
