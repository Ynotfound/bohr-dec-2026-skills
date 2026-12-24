---
name: research-trends
description: "研究前沿与趋势分析：读取 /input/task.md 与 /input/case.json，通读全部实际文献材料（PDF/Word/HTML/Markdown/JSON 等），把逐字摘录与领域词表写入 /app/work/corpus_digest.json 与 /app/work/config.json，运行脚本完成可复核的文献综述（主题演化、年度趋势与拐点、阶段代表作、研究空白、研究前沿、冲突证据、限定研究方案、偏倚与边界、事实/推断/未知），语义回填全部 output_contract 字段并运行 42 项自查，写出 /app/output/result.json、report.md 与由你撰写的 answer.md 综述。Use for literature-based research frontier and trend analysis on real multi-source corpora: read the sources, build a digest, compute time trends and topic evolution, select representative works per stage, derive evidence-backed gaps and bounded proposals, write a synthesis answer and verify every claim against the evidence matrix."
keywords: research frontier, trend analysis, literature review synthesis, corpus digest, time trends, topic evolution, research gaps, evidence matrix, reproducible verification
---

# Research Trends · 研究前沿与趋势分析

## 0. 何时使用与交付物

对给定的真实文献语料（多个来源、多种格式）产出可复核的"研究前沿与趋势分析"：
- **输入**：`/input/task.md`、`/input/case.json`，以及 case 引用或 `environment/resources.yaml` 列出的实际材料（PDF/HTML/DOCX/Markdown/TXT/JSON/CSV）。材料以实际文件为准，不按领域标签假设内容。
- **输出**：`/app/output/result.json`（保留 `case_id` 与全部 `output_contract` 字段）、`/app/output/report.md`、`/app/output/answer.md`；工作文件在 `/app/work/`（`corpus_digest.json`、`config.json`、`contract_overrides.json`、`answer.md`）。
- **分工**：你负责读原始材料、建立领域词表、撰写契约字段与最终综述；脚本负责确定性统计（年度计数/窗口/拐点、主题归并、阶段与代表作、空白/冲突/前沿/方案、证据定位）与 42 项自查。不得补造缺失数据，不声明全球完整性、全球新颖性或已完成实验。

## 1. 工作流程（按顺序执行）

### 第 1 步 · 读题与契约
读 `/input/task.md` 与 `/input/case.json`，记下：`case_id`；`output_contract` 每个字段名与说明；研究问题；检索/筛选协议、纳排标准；显式约束（限定方案的允许/禁止范围）；材料位置。然后运行概览：
```sh
python3 -B /skills/weekly-skill/scripts/research_trends.py inspect
```
查看工具自动解析到的记录数、来源、字段覆盖率（title/explicit_year/citations/abstract/keywords/doi/limitations/fulltext）与 `work_inputs`。

### 第 2 步 · 通读全部实际来源（核心步骤）
列全并逐个打开 case 引用的真实文件（PDF/Word/HTML 用环境工具读正文），为每个来源记录**逐字**信息（不要改写、不要编造）：
- `id`（沿用原始 id）、`title`、`authors`、`venue`、`doi`、`year` 与年份口径（`print_date`/`online_date`/`preprint_date`）、`citations`、`keywords`、`type`；
- `limitations` / `open_questions`：局限、未解决问题、方法失效边界、争议的**原文句子**；
- `abstract`（摘要原文）或 `text`（关键段原文，用于证据引文与定位）；输入中的其他标量字段（如 `method`、`dataset`、`sample`、`finding`）保留，会进入比较字段。
`inspect` 已完整解析的来源可只补缺失字段；工具无法解析的来源（如无文本 PDF）必须由你按原文补齐。

### 第 3 步 · 写工作文件 `/app/work/`
1. `corpus_digest.json`：
```json
{
  "schema": "research-trends-digest/1",
  "records": [{"id": "S1", "title": "原文题名", "year": 2021, "citations": 12,
               "limitations": ["原文局限句"], "abstract": "原文摘要"}],
  "config": {"aliases": {"主题名": ["别名1", "别名2"]},
             "lexicon": {"主题名": ["匹配短语"]},
             "ambiguous_terms": ["歧义词"],
             "gap_themes": [{"id": "theme_id", "type": "unresolved_conflict",
                             "title": "空白主题", "terms": ["匹配词根"],
                             "statement_zh": "该空白的陈述"}]},
  "contract_fields": {"契约字段名": "据实撰写的值"},
  "notes": "读来源时的要点（只留痕，不参与计算）"
}
```
   - `records`：只写需要补充的来源（或全部来源）。`id`/`title`/`doi` 必须与原始材料一致；同 id、同 DOI 或同标题会被合并，不会重复计数。
   - `config`：领域词表与阈值。`aliases` 把缩写/全称/中英变体归并到同一主题；`lexicon` 给主题匹配短语（匹配关键词、标题、摘要与正文）；`ambiguous_terms` 列歧义词；`gap_themes` 定义空白聚类（`type` 用 `unresolved_conflict`/`method_failure_boundary`/`data_scarcity` 等）；可覆盖 `window_size`、`basis_priority`、`topic_min_records`、`reps_per_stage`、`gap_min_records`、`turning` 等阈值。
   - `contract_fields`：仅供脚本无法推导的契约字段（见第 2 节）。
2. `config.json`（可选，同 `config` 结构；未传 `--config` 时自动加载，优先于 `digest.config`）。
3. `contract_overrides.json`（可选）：`{"契约字段名": "你的值"}`，只对 `output_contract` 中的字段生效，优先于 `digest.contract_fields`。

### 第 4 步 · 运行分析
```sh
python3 -B /skills/weekly-skill/scripts/research_trends.py run
# 没有 python3 或安装路径不同：python -B "$SKILL_DIR/scripts/research_trends.py" run
```
- 零参默认：读 `/input/case.json`，写 `/app/output/result.json` 与 `/app/output/report.md`，自动读取 `/app/work/config.json`、`/app/work/corpus_digest.json`、`/app/work/contract_overrides.json`、`/app/work/answer.md`。
- 显式传参（任意环境）：`run CASE --out OUT.json --report REPORT.md [--workdir DIR] [--config CFG] [--digest FILE] [--overrides FILE] [--answer-file FILE] [--materials DIR]`。
- 输出一行 JSON 摘要：`status`、各块计数、`config_source`、`n_digest_records`、`n_unresolved_contract_fields`、`override_fields_applied`、`answer_loaded`、`verification_passed/failed`、`out`、`report`。不要在对话里逐条打印全部语料。

## 2. 核对结果与契约字段（第 5 步）

读 `/app/output/result.json`（或 `report.md`）逐项检查：
- `status`：`complete`＝核心块与契约字段齐全；`partial`＝看 `issues` 与 `completion.unresolved_contract_fields`；`insufficient_input`＝没有可纳入记录。
- **未解析字段**：`contract_fields` 中 `resolution=not_computed` 的字段，必须回到第 2 步据实撰写其内容，写入 `corpus_digest.json` 的 `contract_fields` 或 `contract_overrides.json`（字段名与 `output_contract` 完全一致），重跑第 4 步；解析结果变为 `override:agent`，`requirements_trace` 同步更新。不要用 overrides 覆盖脚本已正确推导的结构化块（`evidence_matrix`、`time_trends`、`topic_evolution` 等），除非 case 明确要求你撰写的文本字段。
- **核对统计与来源**：`time_trends`（年度计数、窗口、拐点、口径敏感性）；`topic_evolution`（主题状态与阶段）；`representative_works`（各阶段入选与理由）；`research_gaps`（`gap` 需 ≥`gap_min_records` 条独立文献，单源只算 `single_source_lead`）；`research_frontier`（新兴/增长主题或近期活跃代理）；`conflict_evidence`（只转述不裁决）；`research_proposal`（`status=proposed`、`bounded=true`、`executed=false`）；`uncertainty` 与 `boundaries`。主题归并或空白聚类不合理时改 `config` 重跑。

## 3. 写最终综述 `/app/work/answer.md` 并重跑（第 6 步）

写出 800–2500 字中文综述（引用真实数字与文献 id，禁止编造），覆盖：
1. 研究问题、语料与纳排（纳入 n 条、来源、排除/合并理由、年份口径与缺失）；
2. 时间趋势（年度计数、窗口占比、拐点年份与方向、离散波动、口径敏感性、样本限制）；
3. 主题演化（各主题状态、阶段划分依据、术语漂移与歧义）；
4. 各阶段代表作（入选理由、覆盖主题、方法首创、长尾）；
5. 研究空白与冲突（gap id、类型、独立支持文献数与 id；单源线索单列；冲突仅转述）；
6. 研究前沿与限定方案（前沿主题及依据、方案目标/问题/步骤、约束、不执行声明）；
7. 事实/推断/未知、偏倚与边界（明确不声明项）。
重跑第 4 步：`/app/work/answer.md` 会自动并入 `result.json` 的 `answer_synthesis` 块并写出 `/app/output/answer.md`。然后运行 `python3 -B /skills/weekly-skill/scripts/research_trends.py verify`（退出码 0＝42 项自查全过）。

## 4. 最终回复（第 7 步）

**直接给出结构化综述**（不是只报文件路径）：`status` 与纳排数量；年度趋势与拐点数字；主题状态；各阶段代表作 id；关键空白 id 与支持数；前沿主题；限定方案与边界；主要不确定性；产物路径（`/app/output/result.json`、`report.md`、`answer.md`）。预算不足时：先完成第 4 步写出诚实结果，再增量补第 6 步综述与 `answer.md`。

## 5. result.json 顶层输出块

- 基础：`schema_version`、`case_id`、`status`、`issues`、`research_question`、`summary`、`scope`、`screening`、`evidence_matrix`、`time_trends`、`topic_evolution`、`representative_works`、`research_gaps`、`research_frontier`、`conflict_evidence`、`research_proposal`、`claims`、`uncertainty`、`constraints`、`change_log`、`verification`、`contract_fields`（以及原始 `output_contract` / `contract_preserved`）。
- 综述与边界：`literature_review`、`fact_inference_unknown`、`bias_assessment`、`boundaries`、`search_protocol`（含未执行的 `prospective_protocol`）、`timeline`、`comparison_fields`、`references`、`recommendations`、`methods`、`completion`、`requirements_trace`。
- 智能体输入留痕：`agent_inputs`（`config_source`、`digest_loaded`、`n_digest_records`、`override_fields_applied`、`answer_loaded`、`warnings`）与 `answer_synthesis`（`status=agent_authored`、`source_file`、`n_chars`、`sha256_16`、`text`）；仅在存在工作文件时出现。

## 6. status 语义

- `insufficient_input`：没有可纳入记录（`issues` 含 `no_usable_records`）。
- `complete`：有纳入记录，且没有硬问题（契约字段全部可解析；至少一部分年份可解析）。
- `partial`：有纳入记录，但存在硬问题：`unresolved_contract_fields:N` 或 `no_parseable_years`。
- 数据限制（`records_missing_year:N`、`span_under_4_years`、`records_without_topics:N`、`no_sustained_turning_point:...`、`skipped_materials:N`）写入 `issues` 与 `completion.data_limitations`，不降级 `status`。先写诚实结果；不得留空文件。

## 7. 契约字段解析顺序

`override:agent`（`/app/work/contract_overrides.json` 或 `digest.contract_fields`，仅对契约字段生效，必须给出非空值）→ `native`（原名、去括号、ASCII 片段）→ `alias:<key>` → `alias_zh:<key>` → `semantic:<target>`（按字段名与说明关键词路由到原生块）→ `copied_from_case` → `not_computed`（带 `reason` 与 `available_fields` 的对象，绝不编造）。每项写入 `contract_fields[{field, resolution}]`；未解析项列入 `completion.unresolved_contract_fields` 与 `requirements_trace`（status=unresolved）。原始 `output_contract` 原样写入结果。`verify` 接受上述全部解析类型并重算比对。

## 8. 证据与复核要点（把常见错误变成检查）

1. 检索结果前若干条不是前沿；前沿由年度分布、阶段与主题状态证据支撑，或为低置信度的 `recent_activity_proxy`。
2. 关键词热度不是趋势；趋势必须有按年计数、窗口占比、拐点判据与支撑文献 id；年份口径（stated/print/online/preprint）分别统计并报告敏感性；缺失年份不猜测。
3. 术语换了说法不是新主题；先按 `aliases`/`lexicon` 归并再判断演化；代表作不按总被引排序，按阶段覆盖主题并保留方法首创。
4. 没检索到不是研究空白；空白需 ≥`gap_min_records` 条独立文献显式陈述，单源只记线索；冲突只转述不裁决；proposal 与 recommendations 一律 `status=proposed`、`executed=false`、`bounded=true`。
5. 证据矩阵每行带 `locator/source_file/excerpt/excerpt_field/excerpt_span/quote/quote_span/inclusion_reason/comparison_fields`（年份、被引、篇均被引、摘要、局限数、主题 + 输入额外标量字段）；`screening.rationale` 覆盖每条 include/exclude/merge/reject 决定；claims 带 `supports/numbers/evidence_quotes`。
6. 综述只重组所给语料证据，每节列出 supporting ids；事实、推断、未知分开；偏倚逐项给出等级与缓解；边界块写明适用/不适用与明确不声明项；前瞻性协议标注 proposed_not_executed；`answer_synthesis` 是智能体撰写的综述，与脚本统计块分开记录、分别可核。
7. `verify` 共 42 项：原 27 项（状态/年度/窗口/拐点/波动/口径/主题/阶段/代表作/空白/前沿/冲突/方案/claims 投影一致、引用闭包、计数守恒、契约保留、引文可追溯等）+ 10 项投影一致（文献综述、偏倚、边界、协议、事实/推断/未知、时间线、比较字段、建议、方法、需求追踪）+ 5 项结构检查（契约解析有效、证据行比较字段齐备、定位与纳入理由齐备、筛选 rationale 完整、引文有字符 span）。verify 失败时按提示修正工作文件后重跑 `run`，不要手改数字。

## 9. 边界与异常处置

| 情形 | 处置 |
| --- | --- |
| 语料为空或只有无法识别的文本 | `status=insufficient_input`，仍写出带 `case_id` 与全部契约字段的 result.json，并在 `uncertainty`/`boundaries` 说明缺口 |
| 材料缺失或无法解析（含 `resources.yaml` 引用） | 不猜测内容；列入 `scope.skipped_materials` 与 `issues`（`skipped_materials:N`），`boundaries.evidence_limits` 说明；可由你按原文补入 digest `records` |
| 年份缺失、无法解析或越界 | 不猜测；缺失年份记录仍入证据矩阵与主题统计，不进入年度/窗口统计；文本恢复年份在 `uncertainty.text_year_ids` 标出 |
| 年份跨度不足 4 年或样本过小 | 拐点返回 `insufficient_span` 或空表；偏倚 `small_sample` 升级，边界与未知项说明 |
| 契约字段无法推导 | `not_computed`（带 reason）且 `status=partial`；据实撰写后写入 `contract_overrides.json` 或 digest `contract_fields` 重跑 |
| 无新兴/增长主题或证据不足以提出方案 | 必要时给出 `recent_activity_proxy` 低置信度代理；有空白时方案仅依据空白，否则 `not_proposed` |
| 工作文件（config/digest/overrides/answer）非法或缺失 | 非法 JSON 记入 `agent_inputs.warnings` 并忽略该文件，不中断 run；显式 `--config` 优先于 `/app/work/config.json` |
| 畸形记录/case 或配置非法 JSON | 非对象记录计入 `screening.rejected_non_objects` 与 rationale；致命错误由顶层捕获走 `error_result` 诚实降级，返回非零但不打印 Traceback |

## 10. 命令与合成示例（虚构）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/research_trends.py" inspect    # 记录数/字段覆盖率/work_inputs 概览
python3 -B "$S/scripts/research_trends.py" run        # 分析并写 result.json + report.md（自动并入 answer.md）
python3 -B "$S/scripts/research_trends.py" verify     # 独立重算 42 项检查，退出码 0/1
python3 -B "$S/scripts/research_trends.py" demo /tmp/rt-demo   # 合成样例：result/naive/compare/verify/report
```

`assets/case.json` 与 `assets/demo-config.json` 是自造合成语料与演示配置（光催化 CO2 还原主题，全部文献、期刊、DOI 与数字均为虚构，仅用于自测，不代表官方评分；默认 `assets/config.json` 为通用配置，无领域词表）。实测数字见 [SUBMISSION.md](SUBMISSION.md)；字段细节见 [references/contract.md](references/contract.md)；算法见 [references/methods.md](references/methods.md)。
