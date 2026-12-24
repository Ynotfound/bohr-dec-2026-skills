# 输出契约与字段映射

`run` 与 `demo` 写出 `result.json`。契约以 `/input/case.json` 的 `output_contract`（或 `contract`、`required_fields`）为准：原契约的每个字段名都会出现在 `result.json` 顶层，同时始终保留本 Skill 的固定字段。

## 1. 固定顶层字段

| 字段 | 内容 |
| --- | --- |
| `schema` | `search-quality/1.0` |
| `case_id` | 原样保留输入 `case_id`；缺失时为 `unknown-case` 并在不确定性中说明 |
| `query` | 从 `research_question` / `question` / `query` / `topic` / `title` 读取的研究问题 |
| `status` | `complete`、`partial`、`empty_no_candidates`、`failed_input` |
| `status_detail` | 已完成内容、限制原因（如弃权文档、待人工筛选、空候选集） |
| `candidates` | 全部候选（输入原序归并后按决策组—分数—年份—ID 排序），含元数据、来源、分数、`decision`、`reason_codes`、`reason`、`rank`、`duplicate_of`，以及 `urls`、`identifiers`（`pmid/pmcid/arxiv/openalex` 等）、`keywords`、`reference_count`、`references_resolved`、`cited_by_in_corpus` |
| `ranking` | 与 `candidates` 同序的排序表：`rank`、`doc_id`、`score`、`decision`、`reason_codes`、`duplicate_of` |
| `evaluations` | 每篇文献的逐检查点评价、偏倚领域与总体等级（含 `overall.rule_trace`） |
| `evidence_index` | 所有证据锚点的扁平索引（`E0001` 起） |
| `references` | 输入记录中参考文献的索引（`R0001` 起）：`ref_id`、`source_doc_id`、`doi`、`title`、`year`、`venue`、`authors`、`resolved_doc_id`（语料内匹配到的 `doc_id` 或 `null`）、`match_by`（`doi`/`title`/`null`）、`self_reference` |
| `omissions` | 漏筛/合并/剔除/缺点/受限全文等遗漏说明 |
| `conflicts` | 同一 ID、同一 DOI 或同一标题的元数据冲突 |
| `query_log` | `research_query`、`queries`（输入 `queries`/`query_log`/`search_log` 原样回显，否则为 `[query]`）、`queries_source`（`input_workflow`/`case_query`/`none`）、`query_terms`、`field_weights`、`thresholds`、`executed_iterations`（恒为 1） |
| `tracking` | `input_workflow_present`（输入含有的工作流/导入状态键，排序）、`input_workflow_echo`（原样回显）、`reference_graph`（`stats` 与 `edges`，边为 `from`/`to`/`via`/`ref_id`）、`import_state_applied`（恒为 `false`） |
| `uncertainty` | 弃权、缺失元数据、预印本、类型推断、规则未报告、无工作流/输入检查点来源、方法边界等 |
| `search_summary` | 查询词、阈值、加权、筛选计数、遗漏、冲突、方法说明（不含 `screened`/`references`/`reference_graph`/`tracking_input`） |
| `eval_counts` | 文档数、检查点数、已报告/未报告/弃权数、证据数、总等级分布、`rubric_source`（`builtin`/`input`） |
| `contract_fill` | 每个契约字段的填充来源与状态 |
| `run_meta` | 版本、`rubric_source`、方法、`rubric_thresholds`（总体等级阈值）、`screening_thresholds`（筛选阈值）、`reference_graph_stats`、确定性/离线声明、`self_check` |
| `change_log` | 生成步骤记录 |

## 2. 候选条目字段

`doc_id`、`title`、`year`、`venue`、`doi`、`authors`、`urls`、`identifiers`、`keywords`、`availability`（`full_text` / `abstract_only` / `metadata_only` / `restricted`）、`study_type_declared`、`missing_fields`、`score`、`matched_terms`（词→最高命中的字段）、`decision`、`reason_codes`、`reason`、`rank`、`duplicate_of`、`reference_count`、`references_resolved`、`cited_by_in_corpus`、`source`（`kind` 与 `notes`）。`missing_fields` 中的 `identifier_url` 仅在既无 URL 也无 DOI/PMID/PMCID/arXiv/OpenAlex 标识时出现。

- `decision=include`：加权匹配分 ≥ 2.0 且未被硬性排除。
- `decision=borderline_review`：分数在 [1.0, 2.0) 或查询缺失，需人工筛选。
- `decision=exclude`：`missing_metadata`（无标题且无摘要）、`year_out_of_range`、`exclusion_criterion`、`duplicate_record`、`no_query_overlap`。

`reason_codes` 可同时多个；所有非 include 结论、重复、缺失字段、非全文都进入 `omissions`，其中 `affects_decision` 标明是否影响取舍。

## 3. 评价条目字段

每篇：`doc_id`、`title`、`year`、`study_type`、`study_type_source`（`declared` / `rule_score` / `rule_none`）、`availability`、`preprint`、`rubric_version`、`missing_fields`、`checkpoints`、`bias_domains`、`overall`、`evidence`、`uncertainty`。

每个检查点：`id`、`dimension`、`dimension_label`、`question`、`status`、`status_label`、`grade`、`grade_label`、`rationale`、`evidence`、`risk_evidence`；输入检查点清单时另带 `cue_source`（`explicit` / `derived`）与 `bias_domain`。`overall` 含 `grade`、`label`、`counts`、`concern_ratio`、`rule_trace`、`abstained`。

- 输入检查点清单（`rubric`、`quality_rubric`、`rubric_items`、`appraisal_items`、`quality_checklist`、`checklist`、`quality_criteria` 等）存在时，每篇文档只评输入的条目：`id` 取 `id`/`item_id`/`code`/`key`/`number`（或自动 `Q01` 起），`dimension` 取声明值或按条目文本猜测（`design`/`sample`/`measurement`/`analysis_reporting`/`other`），`cues` 取显式 `keywords`/`cues`/`evidence_cues`/`terms`/`indicators`/`markers`/`signals`，风险线索取 `risk_cues`/`risk_keywords`/`red_flags`/`risks`/`warning_signs`；两者皆无时从问题文本派生（英文词与中文二元组），标 `cue_source: derived` 并在 `rationale` 与 `uncertainty` 提示需人工确认。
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
| `evaluations` | `evaluat`、`apprais`、`quality`、`rubric`、`assessment`、`评价`、`质量` |
| `omissions` | `omission`、`missing`、`gap`、`遗漏`、`缺失` |
| `conflicts` | `conflict`、`duplicate`、`冲突`、`重复` |
| `uncertainty` | `uncertain`、`limitation`、`不确定`、`局限` |
| `candidates` | `candidate`、`screening`、`screen`、`search_result`、`papers`、`literature`、`corpus`、`候选`、`筛选`、`文献` |
| `search_summary` | `search`、`scope`、`criteria`、`检索`、`范围` |
| `status_detail` | `status`、`状态` |

例：`ranked_literature` → `ranking`，`references` / `cited_by` → `references`，`import_state` / `iterations` → `tracking`，`queries` → `query_log`，`evidence_records` → `evidence_index`，`quality_appraisals` → `evaluations`，`screening_rationale` → `candidates`，`limitations` → `uncertainty`；`reviewer_notes` 不匹配任何关键词，写 `placeholder`。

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

`demo` 使用 `assets/case_demo.json`（10 条虚构记录，含 RCT、单臂试点、队列、系统评价、病例对照、重复记录、预印本、超年限、命中排除词、仅元数据）。输出包含 `result.json`、`screening.json`、`evaluations.json`、`verify.json`、`naive_screening.json`、`naive_evaluations.json`、`comparison.json`。示例契约字段 `reviewer_notes` 未映射，演示 `placeholder` 行为。

若 `output_contract` 还规定了字段类型（如 `candidates` 必须为列表），本映射保持该类型；`status` 是原生字符串字段，契约要求 `status` 时直接得到该字符串（`contract_fill.status` 标 `native`），详细原因见 `status_detail`。若契约明确要求 `status` 为对象等其他形态，请在保留原值的前提下按 `task.md` 调整并在 `contract_fill` 与 `uncertainty` 注明。
