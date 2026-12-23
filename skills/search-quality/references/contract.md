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
| `candidates` | 全部候选（输入原序归并后按决策组—分数—年份—ID 排序），含元数据、来源、分数、`decision`、`reason_codes`、`reason`、`rank`、`duplicate_of` |
| `evaluations` | 每篇文献的逐检查点评价、偏倚领域与总体等级（含 `overall.rule_trace`） |
| `evidence_index` | 所有证据锚点的扁平索引（`E0001` 起） |
| `omissions` | 漏筛/合并/剔除/缺点/受限全文等遗漏说明 |
| `conflicts` | 同一 ID、同一 DOI 或同一标题的元数据冲突 |
| `uncertainty` | 弃权、缺失元数据、预印本、类型推断、规则未报告、方法边界等 |
| `search_summary` | 查询词、阈值、加权、筛选计数、遗漏、冲突、方法说明 |
| `eval_counts` | 文档数、检查点数、已报告/未报告/弃权数、证据数、总等级分布 |
| `contract_fill` | 每个契约字段的填充来源与状态 |
| `run_meta` | 版本、方法、阈值、确定性/离线声明、`self_check` |
| `change_log` | 生成步骤记录 |

## 2. 候选条目字段

`doc_id`、`title`、`year`、`venue`、`doi`、`authors`、`availability`（`full_text` / `abstract_only` / `metadata_only` / `restricted`）、`study_type_declared`、`missing_fields`、`score`、`matched_terms`（词→最高命中的字段）、`decision`、`reason_codes`、`reason`、`rank`、`duplicate_of`、`source`（`kind` 与 `notes`）。

- `decision=include`：加权匹配分 ≥ 2.0 且未被硬性排除。
- `decision=borderline_review`：分数在 [1.0, 2.0) 或查询缺失，需人工筛选。
- `decision=exclude`：`missing_metadata`（无标题且无摘要）、`year_out_of_range`、`exclusion_criterion`、`duplicate_record`、`no_query_overlap`。

`reason_codes` 可同时多个；所有非 include 结论、重复、缺失字段、非全文都进入 `omissions`，其中 `affects_decision` 标明是否影响取舍。

## 3. 评价条目字段

每篇：`doc_id`、`title`、`year`、`study_type`、`study_type_source`（`declared` / `rule_score` / `rule_none`）、`availability`、`preprint`、`rubric_version`、`missing_fields`、`checkpoints`、`bias_domains`、`overall`、`evidence`、`uncertainty`。

每个检查点：`id`、`dimension`、`dimension_label`、`question`、`status`、`status_label`、`grade`、`grade_label`、`rationale`、`evidence`、`risk_evidence`。`overall` 含 `grade`、`label`、`counts`、`concern_ratio`、`rule_trace`、`abstained`。

## 4. 契约字段映射

`fill_contract` 按字段名（小写包含匹配，按下列顺序先到先得；先匹配证据与评价，再匹配候选与检索摘要，避免 `evidence_records` 这类字段被候选关键词抢先命中）映射到固定字段：

| 目标字段 | 字段名包含的关键词 |
| --- | --- |
| `case_id` | `case_id`、`caseid`、`case id` |
| `evidence_index` | `evidence`、`quote`、`anchor`、`citation`、`证据`、`引用` |
| `evaluations` | `evaluat`、`apprais`、`quality`、`rubric`、`assessment`、`评价`、`质量` |
| `omissions` | `omission`、`missing`、`gap`、`遗漏`、`缺失` |
| `conflicts` | `conflict`、`duplicate`、`冲突`、`重复` |
| `uncertainty` | `uncertain`、`limitation`、`不确定`、`局限` |
| `candidates` | `candidate`、`screening`、`screen`、`search_result`、`papers`、`literature`、`候选`、`筛选`、`文献` |
| `omissions` | `omission`、`missing`、`gap`、`遗漏`、`缺失` |
| `conflicts` | `conflict`、`duplicate`、`冲突`、`重复` |
| `uncertainty` | `uncertain`、`limitation`、`不确定`、`局限` |
| `search_summary` | `search`、`query`、`检索` |
| `status_detail` | `status`、`状态` |

未被映射的契约字段写入 `{"status": "not_produced", "reason": "..."}` 并在 `contract_fill` 标记 `placeholder`；不删除字段、不编造内容。若隐藏案例字段语义与上表不同（例如契约要求特定的 `ranked_literature` 或 `missing_items` 结构），保留脚本结果，按 `task.md` 的字段说明用模型推理把相应固定字段的值整理到该字段，并在 `contract_fill` 改为 `mapped`、在 `uncertainty` 记录改动。`case_id` 永远不得改写。

## 5. 状态取值

- `complete`：有候选，所有评价文档均可读全文，且无需人工筛选的边界记录。
- `partial`：完成筛选与可得范围内的评价，但存在仅有摘要/元数据/受限全文、`borderline_review` 或冲突等待处理项；`status_detail` 列出原因。
- `empty_no_candidates`：输入无候选，不编造文献。
- `failed_input`：输入无法解析；CLI 返回退出码 2 与 `error/message`，此时手写最小如实结果并保留 `case_id`。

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

若 `output_contract` 还规定了字段类型（如 `candidates` 必须为列表），本映射保持该类型；若要求 `status` 为字段名而值需字符串，映射后的 `status` 为 `{"status": ..., "detail": ...}`，请按契约调整该字段的值形态并在 `contract_fill` 注明。
