---
name: research-slr
description: "系统文献综述（SLR）可执行流水线：读取 /input/case.json 与 /input/task.md，完成问题拆解、逐库可粘贴检索式与概念块、纳排标准编译、去重、本地全文/PDF 离线读取、两轮证据绑定筛选、PRISMA 校验、质量评价与评级理由、数据提取、底线答案与确定性分级、冲突与综合、研究空白、约束与有界方案、前瞻性方案流程、不确定性登记、离线自检与逐字证据核验；输出单行紧凑 result.json（200KB 确定性预算）与 6 个可复用伴随产物。 Systematic literature review pipeline: executable inclusion/exclusion protocol, Boolean search-record coverage, deduplication, offline local full-text/PDF ingestion, dual-round evidence-bound screening, PRISMA count identities, risk-of-bias appraisal, evidence matrix, traceable quote locators, synthesis, uncertainty register, bounded proposal and deterministic self-verification."
---

# research-slr — 系统文献综述执行技能

## 适用场景

- 输入 `/input/case.json` 与 `/input/task.md`：综述问题（或 PICO/PICOC）、范围（年份/语言/研究类型/全文要求/主题词/检索式）、检索记录（摘要、内嵌全文，或经 `fulltext_path` / `sources/` 提供的 PDF、TXT、HTML、JSON、CSV 全文）、`output_contract`，可选 `constraints` / `scenario` / 辅助 `sources` / `documents` 映射。
- 流程：问题拆解 → 标准编译 → 去重 → 本地材料读取 → 题摘与全文两轮筛选（纳入绑定条款与原文证据）→ PRISMA 恒等式与 10 个 flow 框 → SLR-Lite 质量评价 → 数据提取与证据矩阵 → 冲突 → 证据综合 → 研究空白、约束与有界方案 → 不确定性 → 15 项自检与契约核对。
- 不适用：联网检索数据库、Meta 分析数值合并、绘制 PRISMA 图/幻灯片。完全离线、确定性；结论仅基于输入语料，不编造研究或引文。

## 快速开始（harness 必读）

- **唯一主命令（零参数即可）**：`python -B /skills/weekly-skill/scripts/slr.py run`。默认 `/input/case.json` → `/app/output/result.json`（无 `/app/output` 时写当前目录 `result.json`）；自动加载 `/app/work/overrides.json`、`/app/work/protocol.json`、`/input/task.md`（若存在）。
- **先跑出诚实结果，再补齐人工判断**：`run` 无论成功、部分失败或输入损坏都会写出含全部默认栏目的 result.json（损坏输入 `status="failed"`、退出码 2）。之后根据 `inspect`/`verify` 诊断把人工判断（不可机检条款、质量复核、筛选分歧）写入 `/app/work/overrides.json`、`/app/work/protocol.json`，或用 `--fulltext-dir` 追加全文目录，重跑并确认 `verify` 15/15；可用 `--work /app/work/slr` 保留 10 个中间产物便于复核（中间产物只写到 `/app/work`，不要放进 `/app/output`）。
- **不要 `cat` / 整份打印大文件**：`/input/case.json` 可能含长摘要与全文；`result.json` 是单行紧凑 JSON（演示样例约 142KB，预算上限 200KB）。概览只读命令打印的紧凑摘要（stdout 为 ≤2KB 单行 JSON）；查看结果时只读所需顶层键（如 `prisma`、`verification`、`output_budget`）；也不要在最终答复中粘贴大段 JSON。
- **诊断与复核（均输出 ≤2KB 紧凑摘要）**：`inspect` 看输入诊断（记录数、别名、契约、材料、PICO）；`verify` 独立重算 15 项自检（`ok=true` 才通过，不重跑流水线）。同一输入与 overrides 输出逐字节确定，避免重复运行。
- **stdout 与错误**：各命令只打印紧凑 JSON 摘要（≤2KB，超长自动收缩并保留 `case_id`）；异常输出截短到 ≤240 字符的 `{"ok":false,"error":"..."}`；退出码 `run` 0（ok/partial）/2（failed），`verify` 0/1/2。
- **伴随产物**：`run` 在 `result.json` 同目录额外写出 6 个独立可复用文件：`report.md`（完整叙述报告）、`protocol.md`（方案与流程）、`search_strategy.md`（概念块与逐库检索式）、`screening_log.csv`、`evidence_matrix.csv`、`quality_appraisal.csv`；stdout 摘要的 `artifacts` 列出实际写出的文件，这些文件名自动排除在输入材料发现之外（不会在重跑时被当作全文材料）。
- **输出体积预算**：`result.json` 为单行紧凑 JSON，确定性预算 200KB（`slr_util.RESULT_BUDGET_BYTES`），只在超出时按 41 个固定阶段裁剪：前 25 个阶段先压缩次要文本与辅助信息（空字段、冗余记录字段、报告 Markdown、方案重复检索式与概念块细节、提取辅助键、长文本与数值字段、评价标签、矩阵摘要、矩阵重复定位器、提取字段重复键、评级理由/关键词命中、筛选辅助字段、来源 meta 等），仍超限时再进入 16 个证据兜底阶段（逐级截短引文并同步调整定位器偏移以保持逐字可核验、收缩单来源定位器数量；最后阶段才移除质量评价各维度的证据引用单元（评分/判定/等级仍保留）与证据矩阵引文，`stages_applied` 如实列出每一步；`output_budget` 记录 `{budget_bytes, initial_bytes, compact_bytes, trimmed, stages_applied}`。无损去重：`sources[].locators` 仅删除完全重复的条目，保留全部定位器与引文。正常体量 `trimmed=false`。不要手工删减判断、引文或定位器来压缩体积，也不要改写 result.json 中的证据字段。

## 读材料

- `/input/case.json`：记录列表（任意嵌套键，中英文字段别名）；`scope`/`protocol`（含 population/intervention/comparison/outcome/context 时自动 PICO 拆解）；`output_contract`；可选 `constraints`、`scenario`、`sources`/`documents`、案例自带筛选决定或质量值。`/input/task.md`：case 无研究问题时从「研究问题 / Research question」提取；契约缺失或不完整时从 `output_contract: {...}` JSON 块或「Output contract / 输出契约」章节补齐，并在 `contract.source`（`task`/`case+task`）与 `change_log` 登记。
- 材料文件：`fulltext_path` 指定的本地文件，或自动发现的 case 同目录与常见子目录（`sources/`、`fulltexts/`、`files/`、`materials/`、`docs/`、`papers/`、`pdfs/` 等）及 `/input/sources`、`/app/work/fulltexts` 下的 `.txt/.md/.html/.json/.csv/.pdf`；按记录 id/source_id/DOI/标题词匹配。PDF 依次尝试 `pdftotext`、已安装 pypdf/PyPDF2/fitz/pdfminer、标准库 zlib 文本流；不可读时保留错误标记并登记不确定性。**不联网**。
- 可选输入：`/app/work/overrides.json`、`/app/work/protocol.json`（存在即自动加载，也可 `--overrides`/`--protocol` 指定）；`--fulltext-dir DIR` 可重复。先运行 `inspect`，字段未识别或方案缺失时先补 overrides/protocol。

版本：`skill_version=1.3.0`；Python 3.8+ 仅标准库（离线确定性；本机有 `pdftotext`/PDF 库时作可选读取器，缺失自动回退）。评测路径 `/skills/weekly-skill`（本仓库 `skills/research-slr` 等价），入口 `scripts/slr.py`。

## 命令与模块

| 命令 | 职责 |
| --- | --- |
| `slr.py run [CASE [OUTPUT]]` 或 `run --case CASE --output OUT` `[--work DIR] [--overrides FILE] [--protocol FILE] [--task FILE] [--task-text TEXT] [--fulltext-dir DIR]` | 主流程：写紧凑 result.json 并打印 ≤2KB 摘要；默认 `/input/case.json` → `/app/output/result.json`；同目录尽力写出 6 个伴随产物（`artifacts`）；`--work` 另写 10 个中间文件 |
| `slr.py inspect [CASE] [--task FILE] [--fulltext-dir DIR] [--out FILE]` | 输入诊断：记录数、别名、内嵌全文数、scope、契约、材料、PICO |
| `slr.py verify [OUTPUT] [CASE] [--fulltext-dir DIR]` | 复核：独立重算 15 项自检（PRISMA/flow、逐字定位、纳入绑定、契约字段） |
| `slr.py demo OUTDIR` | 内置合成演示，与期望值及朴素基线对比 |

模块（均位于 `scripts/`）：`slr_util.py`（工具、规范化、定位器、材料发现与离线文本/HTML/JSON/CSV/PDF 读取、体积预算 `slim_result`/`enforce_result_budget`）；`slr_query.py`（Boolean 检索式解析与语料命中评测）；`slr_core.py`（规范化、辅助来源合并、去重、标准编译、两轮筛选证据绑定、PRISMA）；`slr_appraise.py`（SLR-Lite 质量评价与 `grade_rationale`、数据提取、冲突与综合、`synthesize_answer` 底线答案、检索覆盖、研究空白）；`slr_contract.py`（契约 `parse_contract` 与 `resolve_contract`）；`slr_case.py`（案例装配、问题拆解、约束/场景、overrides/protocol 合并、报告组装、预算/瘦身调用）；`slr_report.py`（`verify_result`、Markdown 报告、`build_protocol_md`/`build_search_md`、3 个 CSV 导出、`failed_result`）。规则表与可复用模板：`references/protocol.md`、`screening.md`、`appraisal.md`、`output_contract.md`、`templates.md`。

## 运行步骤

1. `inspect` 读懂输入；字段未识别、材料未发现或方案缺失时，先写 `/app/work/overrides.json` 或 `/app/work/protocol.json`，或用 `--fulltext-dir` 指向全文目录（也可预先把 PDF 抽取为 `/app/work/fulltexts/<record_id>.txt`）。
2. 运行主流程：`python -B /skills/weekly-skill/scripts/slr.py run`（零参数；等价写法 `run /input/case.json /app/output/result.json --work /app/work/slr`）。
3. 复核：`python -B /skills/weekly-skill/scripts/slr.py verify`，确认 `ok=true`（15/15）。

```sh
python -B /skills/weekly-skill/scripts/slr.py inspect /input/case.json
python -B /skills/weekly-skill/scripts/slr.py run
python -B /skills/weekly-skill/scripts/slr.py verify
```
4. 最终答案即 `/app/output/result.json`。人工判断（如不可机检条款）只能通过 overrides 的 `screening`/`quality` 条目给决定并附原文引文与定位器后重跑；不要手改 JSON 结论绕过证据。最终回复请给出简洁结构化摘要：status、PRISMA 计数与纳入 ID、主要综合结论/冲突/空白/不确定性、`verification` 15/15 与输出路径，并声明结论仅基于所给语料；不要把整份 result.json 贴进对话。
5. 异常兜底：case 非法 JSON 或缺失时，`run` 仍写出全部默认栏目、`status="failed"`、`verification.failed=["case_parsed"]` 与 `pipeline_failed` 不确定性，退出码 2。

## 判定规则摘要（细节见 references/）

- 问题拆解：`question_breakdown` 给出研究问题、PICO/PICOC（取自 scope/protocol 或启发式拆解）、设计、时间窗、语言、主题概念与状态（`structured`/`terms_only`/`missing_question`）。
- 纳排标准：显式条款优先；结构化 `rule`（字段/运算符同义词，如 `publication_year`→`year`、`study_design`→`type`、`>=`→`gte`）；scope 派生 `D-year`(E4)、`D-lang`(E5)、`D-type`(E3)、`D-fulltext`(E6)、`D-topic`(E1)；`protocol.criteria_inventory` 列出全部条款，`unchecked_clauses` 留待人工 overrides。`protocol_text`/长 `search_strategy` 文本可扫描年份区间、仅英文/中文、全文必需、仅 RCT/队列等表述。
- 纳入决定绑定：规则引擎 `include` 决定必带 `matched_criteria`（纳入条款 ID 或 `no_exclusion_triggered`）、`criteria_checked` 与至少一条可核验证据引文；全文轮继承题摘轮已通过的纳入条款；`include_decisions_bound` 强制检查。
- 去重、来源与优先级：先精确 DOI 再规范化标题，同年同题兼容作者合并，跨年同题仅标 `possible_duplicates`；合并记录含 `match_basis`/`merged_fields`，并输出 `method_counts`/`merged_field_provenance`。`sources`/`documents` 按 id/source_id/DOI/标题并入记录（纯文档条目不重复计数）；读取失败标 `source_error:<detail>`/`fulltext_unavailable_at_source` 并登记 `source_unavailable`，缺全文按 E6 处理。优先级 agent overrides > case 自带决定 > 规则引擎；无效 override 记入 `override_issues`；缺失元数据判 `uncertain`（U-metadata）而非静默排除。
- PRISMA 恒等式：`identified = duplicates_removed + screened`；`screened = ta_excluded + ta_uncertain + fulltext_assessed`；`fulltext_assessed = ft_excluded + ft_uncertain + included`；`prisma` 给出 10 个 `flow` 框（`n`、`ids`、`by_reason`）、`excluded_ids`、`excluded_reason_ids`、`fulltext_missing_ids`、`duplicate_ids`，由 `prisma_flow_consistent` 复算。
- 质量、冲突与综合：SLR-Lite 五维各 0–2 分，`high` ≥8（权重 1.0）、`moderate` 5–7（0.75）、`low` ≤4（0.5）、`not_assessable`（0.0）；仅摘要/标题依据时 `provisional=true` 且 `high` 封顶 `moderate`。方向 positive/negative/null/mixed（否定与无效应优先判 null，中英文线索均可识别）；仅对纳入研究检测 `directional_conflict` 与 `mixed_including_null` 并排展示双方记录、方向、证据与质量。claims 分 `material_fact`/`inference`/`uncertain` 并标注置信度。
- 定位器与额外分区：`field#sN[:Lline][start:end]`，切片复算须与摘录逐字一致。额外分区 `executive_summary`、`question_breakdown`、`materials`、`constraints`（K01…，案例约束保留为 `case_supplied`）、`bounded_proposal`（仅基于所给语料的下一步方案、`supplied_constraints`、`supplied_scenario`、未主张项与审批门）；报告含 `0. Executive summary`、`7. Bounded proposal and constraints`、`8. Self-verification`。

## 关键产物与可复核细节（v1.3）

- **问题拆解（`question_breakdown`）**：优先采用 `scope`/`protocol` 给出的 PICO/PICOC；缺失时对研究问题做中英文启发式拆解（如 `In P, does I (compared with C) affect O?`、`Does I affect O in P?`、`effect of I ... on O in P`、`在P中，I(与C相比)是否影响O？`），拆出 population / intervention / comparison / outcome 与设计、时间窗、语言、主题词。
- **检索方案（`search_strategy`）**：`concepts` 给出概念块（`id`/`element`/`boolean`/`synonyms`/`controlled_terms`（`status="proposed_not_verified"`，离线不声称已核对词表）/`intent`）；`database_queries` 按数据库渲染可直接粘贴的完整检索式（PubMed `[Title/Abstract]`、Web of Science `TS=(...)`、Scopus `TITLE-ABS-KEY(...)`、Embase `:ti,ab,kw`、CNKI `SU=`、Google Scholar、generic），并附 `limits`；`validation` 只在所给语料上评测（`scope="supplied_corpus_only"`、`combined_boolean`、`hits_included`、`misses_included`、`included_recall`），漏检已纳入记录时另给 `relaxed` 备选式与说明；`search_date` 如实记 `{status:"not_executed_offline", value:null, note}`，不编造检索执行时间。
- **数据提取（`evidence_matrix`）**：中英文线索词从题录/摘要/全文提取字段；文本抽取字段附逐字 `quote` 与 `locator`（`field#sN:Lline[start:end]`），`extraction_notes` 区分"文本抽取值"与"人工引文核验"。缺失写 `null`/`not_reported`，不推算、不补造数值。
- **底线答案（`synthesis.answer`）**：`{question, status, certainty, statement, outcome_label, dominant_direction, direction_counts, direction_record_ids, supporting_record_ids, caveats, what_cannot_be_concluded, scope_note}`；`status` 取 `no_included_studies` / `consistent_within_corpus` / `conflicting_evidence` / `inconclusive`；冲突存在时 `certainty=low`。`synthesis.summary` 同步 `answer_status`/`certainty`，`executive_summary` 引用底线答案；`quality_appraisal.summary.how_grades_affect_conclusions` 说明等级权重如何影响结论置信度，每条评价附 `grade_rationale`。
- **前瞻性方案流程（`protocol`）**：除条款与版本外，给出 `version`/`versioning`、`question_breakdown`、`search_plan`、`screening_procedure`（5 步）、`extraction_form`（12 字段）、`appraisal_plan`、`synthesis_plan`、`human_review_checkpoints`，作为可执行的前瞻方案而非事后叙述。
- **可复用模板**：`references/templates.md` 提供概念块/逐库语法、条款、筛选日志、提取表、SLR-Lite 评分、底线答案与空白、人工复核检查点模板，可直接复制到 `protocol.json` 或 overrides。

## overrides 与 protocol（可选输入）

```json
{"screening": {"R011": {"stage": "fulltext", "decision": "include", "reason": "摘要报告了相关 null 结果，经人工核对保留",
  "evidence": [{"field": "abstract", "locator": "abstract#s3[142:232]", "quote": "Results: ... (p = 0.31)."}]},
  "R005": {"stage": "title_abstract", "decision": "exclude", "reason_code": "E2", "reason": "属于综述而非原始研究"}},
 "quality": {"R001": {"dimensions": {"limitations_bias": {"score": 2, "quote": "...", "locator": "fulltext#s5:L5[10:60]"}}}},
 "contract_fields": {"额外字段": "值"},
 "protocol": {"year_min": 2018, "language": ["en"], "fulltext_required": true, "search_queries": ["TS=(\"fasting\" AND \"cognition\")"]},
 "notes": ["人工核对说明"]}
```

`protocol.json` 可直接是 scope 字段覆盖（也可加入 `concepts`、`database_queries`、`limits`、`search_queries` 与 `templates.md` 中的流程字段）；每次改动记入 `change_log` 并重算标准版本。

## 输出契约

- `/app/output/result.json` 为单行紧凑 JSON，顶层含全部默认栏目：`case_id`、`skill`、`skill_version`、`status`、`status_detail`、`language`、`research_question`、`question_breakdown`、`executive_summary`、`protocol`、`search_strategy`、`deduplication`、`screening`、`prisma`、`quality_appraisal`、`evidence_matrix`、`synthesis`、`confidence`、`conflicts`、`research_gaps`、`constraints`、`bounded_proposal`、`uncertainty`、`sources`、`records`、`materials`、`report`、`verification`、`contract`、`change_log`，以及诊断键 `output_budget`（被裁剪时 `change_log` 追加 `output_budget_trimmed`）。
- 严格保留 case `output_contract` 声明的每个字段（缺失时回退 task.md 契约）：支持字符串/列表/字典（`properties`+`required` 等）；按原名、规范化名、中英同义词表、点号路径、模糊别名（`fuzzy_alias`）或输入案例同名字段（`input_case_field`）映射并复制到原字段名下；无法映射的字段置 `null`、`status="partial"`，并写入 `contract.unresolved_fields` 与 `verification.failed`。
- `verification` 为 15 项确定性自检（栏目、case_id、PRISMA 恒等式与重算、flow 框、纳入一致性、排除理由、去重守恒、轮次覆盖、质量总分与等级、逐字证据定位、不可核验引用声明、纳入决定绑定、契约字段齐全、status）。`status` 取值：`ok`/`partial`/`failed`。字段含义、预算阶段与样例见 `references/output_contract.md`。

## 复核与限制

- 只有 `verify` 返回 `ok=true` 才声称完整通过；`partial` 必须如实报告未解析字段。实质判断一律以 overrides 证据条目表达，脚本逐字核验 `quote` 与定位器，不一致会被 `evidence_grounding` 抓获。
- 未联网执行检索时 `search_strategy.execution_status="not_executed_offline"` 并登记 `search_not_executed`；检索式只在给定语料上评测命中与漏检。不编造研究、样本量、效应或引文；无信号时评 `not_assessable` 并列入不确定性。
- 纯离线，PDF 读取依赖本地工具（`pdftotext` > 已装 PDF 库 > 标准库回退）；扫描版/加密/超大文件返回空文本与错误标记，不推测内容。质量评价与字段提取是线索词启发式，非语义理解，语言以中英文为主。
- 全新字段名无法解析时列入 `unresolved_fields`，请先 `inspect` 并用 overrides/protocol 补充；不可机检条款不假装检查；来源读取错误按 `E6`/`source_unavailable` 处理；非中英语言、极短文本、缺失元数据降级为 `uncertain`/`not_assessable`。
- 预算裁剪只在超过 200KB 时触发，共 41 个确定性阶段：前 25 个阶段压缩次要文本与辅助信息（空字段、记录冗余字段、报告 Markdown、方案重复检索式、提取辅助键、长文本/数值字段、评价标签、矩阵摘要与重复定位器、评级理由等），仍超限时才进入 16 个证据兜底阶段：逐级截短引文（同步调整定位器偏移，保持逐字可核验）、收缩单来源定位器数量，最后才移除质量评价各维度的证据引用单元（评分、判定、等级与结论仍保留）并丢弃证据矩阵引文；每一步都记入 `output_budget.stages_applied`。极端超大规模案例若全部阶段用尽仍可能高于 200KB，`output_budget` 如实给出实际 `compact_bytes` 与 `stages_applied`。

## 最小调用示例（虚构，仅示意，非正式结果）

输入 `/input/case.json`（虚构）：

```json
{"case_id":"demo-example","research_question":"在健康成人中，间歇性禁食是否影响工作记忆？","scope":{"year_min":2015,"year_max":2024,"language":["zh","en"],"study_types":["rct"],"fulltext_required":false},"output_contract":{"executive_summary":"string","prisma_flow":"object","evidence_matrix":"list"},"records":[{"id":"X1","title":"间歇性禁食与工作记忆随机对照试验（虚构）","abstract":"方法：64名健康成人随机分组。结果：工作记忆改善（p=0.02）。","year":2022,"study_type":"rct","language":"zh"}]}
```

调用：`python -B /skills/weekly-skill/scripts/slr.py run --case /input/case.json --output /app/output/result.json --work /app/work/slr`

示意输出（节选，仅示意，不代表真实案例结果）：`{"status":"ok","case_id":"demo-example","prisma":{"identified":1,"included":1,"flow":[...]},"evidence_matrix":[...],"executive_summary":"...","constraints":[...],"bounded_proposal":{...},"verification":{"ok":true,"checks_passed":15,"checks_total":15},"contract":{"unresolved_fields":[]}}`

## 演示与自测（自造合成样例，不代表官方评分）

`python -B /skills/weekly-skill/scripts/slr.py demo /tmp/slr_demo`：`assets/demo_case.json` 为手写虚构记录（17 条，含 DOI/标题变体重复、缺失年份、PDF 文本层错误、案例自带排除决定与分歧），`assets/demo_expected.json` 为期望值；demo 同时运行朴素基线并打印对照表（纳入 P/R/F1=1.00/1.00/1.00 vs 0.23/0.75/0.35；去重 3；理由 9/9；空白 6；逐字引用 36 vs 0；自检 15/15）。演示 result.json 为 141,581 B（`trimmed=false`，81 个定位器中 59 条带引文、20 个 `:provided`），另写出 6 个伴随产物（report.md 12,701 B、protocol.md 10,272 B、search_strategy.md 7,345 B、screening_log.csv 3,583 B、evidence_matrix.csv 3,691 B、quality_appraisal.csv 1,198 B）。
