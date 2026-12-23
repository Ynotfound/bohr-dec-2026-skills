---
name: research-slr
description: "系统文献综述（SLR）可执行流水线：解析综述问题与纳排标准、规范化检索记录、去重、标题摘要与全文两轮筛选、PRISMA 计数校验、质量与偏倚评价、数据提取、冲突识别、证据综合、研究空白与不确定性登记，并进行离线自检与逐字证据定位核验。 Systematic literature review pipeline: executable inclusion/exclusion protocol, Boolean search-record coverage, deduplication, dual-round screening with disagreement records, PRISMA count identities, risk-of-bias appraisal, evidence matrix, traceable quote locators, synthesis, uncertainty register and deterministic self-verification."
---

# research-slr — 系统文献综述执行技能

## 适用场景

- 输入为 `/input/case.json`（以及 `/input/task.md`）：给定综述问题、范围（年份/语言/研究类型/全文要求/主题词/检索式）、检索记录（可含摘要与全文）以及 `output_contract`，要求产出可复算、可追溯的系统文献综述结构化结果。
- 覆盖任务环节：方案与纳排标准落地 → 检索记录规范化与去重 → 标题/摘要与全文两轮筛选（含分歧与人工覆盖）→ PRISMA 数量恒等式 → 质量/偏倚评价 → 数据提取与证据矩阵 → 冲突识别 → 证据综合与置信度 → 研究空白与不确定性 → 自检与契约核对。
- 不适用：需要联网检索真实数据库、Meta 分析数值合并、绘制 PRISMA 流程图或幻灯片。本技能完全离线、纯 Python 标准库、确定性输出；所有结论仅基于输入语料，不编造研究或引文。

## 读材料（先读实际输入）

1. `/input/case.json`：记录列表（可位于任意嵌套键下，支持英文与中文字段别名）；`scope` / `protocol` / 研究方案；`output_contract`；可选的案例自带筛选决定或质量值。
2. `/input/task.md`：当 case 未给出研究问题时，脚本从 task.md 的「研究问题 / Research question」段提取；也可用 `--task-text` 直接传入任务文本或路径。
3. `/app/work/overrides.json` 与 `/app/work/protocol.json`（若存在会自动加载；也可显式用 `--overrides` / `--protocol` 指定）。
4. 先运行诊断，确认记录数量、字段别名识别、scope 汇总与契约字段：

```sh
python -B /skills/weekly-skill/scripts/slr.py inspect /input/case.json
```

版本与运行环境：`skill_version=1.1.0`；Python 3.8+ 纯标准库（无第三方依赖、无需安装、离线确定性）；评测环境安装路径 `/skills/weekly-skill`（本仓库 `skills/research-slr` 等价），入口 `scripts/slr.py`。全部脚本、规则表与合成演示素材随包提供，不依赖作者个人文件或手工步骤。

## 映射到工具

| 模块 / 命令 | 职责 |
| --- | --- |
| `scripts/slr.py inspect CASE [--out FILE]` | 诊断：记录列表位置、中文/英文字段识别、内嵌全文数、检索错误记录数、scope、契约字段 |
| `scripts/slr.py run CASE OUTPUT` 或 `run --case CASE --output OUT` `[--work DIR] [--overrides FILE] [--protocol FILE] [--task FILE] [--task-text TEXT]` | 主流程：写结果 JSON（`-o/--output/--out` 均可）；`--work` 另写 10 个中间文件；`--task-text` 可直接传任务文本或路径 |
| `scripts/slr.py verify OUTPUT CASE` | 复核：14 项自检，重算 PRISMA 与 flow 框、逐字核验摘录定位器与契约字段（exit 0/1/2） |
| `scripts/slr.py demo OUTDIR` | 运行自造合成演示并与朴素基线对比 |
| `scripts/slr_util.py` | 文本清洗、DOI/语言/类型规范化、句子切分、定位器 |
| `scripts/slr_query.py` | Boolean 检索式解析与语料命中评测（字段 title/abstract/keywords/fulltext/all） |
| `scripts/slr_core.py` | 记录规范化、去重、标准编译、两轮筛选、PRISMA 计算 |
| `scripts/slr_appraise.py` | SLR-Lite 质量评价、数据提取、冲突与综合、检索覆盖、研究空白 |
| `scripts/slr_case.py` | 案例装配、契约解析与映射、overrides/protocol 合并、报告组装 |
| `scripts/slr_report.py` | 自检 `verify_result`、Markdown 报告、`failed_result` |

## 运行步骤

1. `inspect` 读懂输入；如发现字段未识别或缺少方案信息，先把补充内容写入 `/app/work/overrides.json` 或 `/app/work/protocol.json`。
2. 运行主流程并落盘（尽早得到诚实结果）：

```sh
python -B /skills/weekly-skill/scripts/slr.py run /input/case.json /app/output/result.json --work /app/work/slr
```

3. 复核：`python -B /skills/weekly-skill/scripts/slr.py verify /app/output/result.json /input/case.json`，确认 `ok=true`。
4. 最终答案即 `/app/output/result.json`。需要人工判断（例如不可机检的纳排条款）时，只能通过 overrides 的 `screening` / `quality` 条目给出决定并附证据引文与定位器，然后重跑；不要手改 JSON 结论绕过证据。
5. 异常兜底：即使 case 不是合法 JSON 或文件缺失，`run` 仍会写出包含全部默认栏目、`status="failed"`、`verification.failed=["case_parsed"]` 与 `pipeline_failed` 不确定性的结果，并以退出码 2 结束，不会崩溃或静默成功。

## 判定规则摘要（细节见 references/）

- 纳排标准：显式条款优先；scope 字段派生 `D-year`(E4)、`D-lang`(E5)、`D-type`(E3)、`D-fulltext`(E6)、`D-topic`(E1，仅当无其他文本规则时)；若既无 topic_terms 也无文本规则且存在未机检条款，则从研究问题自动派生 `D-question-topics`(E1，词形变体匹配，优先级 90，供人工复核)。无法机检的条款原样保留在 `protocol.unchecked_clauses`，必须由执行者以 overrides 判定并给证据。方案可为结构化 scope，也可为 `protocol_text` / 长 `search_strategy` 文本：脚本自动扫描年份区间（含 between X and Y）、仅英文/中文、全文必需、仅 RCT/队列等表述。
- 去重：先精确 DOI，再规范化标题；同年同题兼容作者合并，跨年同题只标 `possible_duplicates`，不擅自合并。每条合并记录 `{id, merged_into, reason, match_basis, merged_fields}`，并输出 `deduplication.method_counts` 与 `clusters[].merged_field_provenance`；被合并记录可补全主记录缺失字段。
- 来源错误：记录 `status`/`error`（或 `retrieval_status`/`retrieval_error`）标记读取失败时，规范记录标记 `source_error:<detail>` 与 `fulltext_unavailable_at_source`，`sources` 保留 `retrieval_status`/`retrieval_error`，登记 `source_unavailable` 不确定性；缺全文按 E6 处理而非假装可评估。
- 判定优先级：agent overrides > case 自带决定 > 规则引擎。无效 override（exclude 必须同时给 `reason_code` 与 `reason`）记入 `screening.override_issues` 并回退规则结果。
- 缺失元数据不静默排除：产生 `uncertain`（U-metadata），除非其他规则已决定。
- PRISMA 恒等式：`identified = duplicates_removed + screened`；`screened = title_abstract_excluded + title_abstract_uncertain + fulltext_assessed`；`fulltext_assessed = fulltext_excluded + fulltext_uncertain + included`。`prisma` 同时给出 10 个 `flow` 框（带 `n` 与记录 `ids`、`by_reason`）、`excluded_ids`、`excluded_reason_ids`、`fulltext_missing_ids`、`duplicate_ids`，并由 `prisma_flow_consistent` 自检复算。
- 质量评价（SLR-Lite 5 维，各 0–2 分）：`high` ≥8（权重 1.0）、`moderate` 5–7（0.75）、`low` ≤4（0.5）、`not_assessable`（0.0）。只有摘要/标题依据时 `provisional=true`，且 `high` 封顶为 `moderate`。
- 方向与冲突：positive / negative / null / mixed，否定与无效应表述优先判 null；仅对已纳入研究检测 `directional_conflict` 与 `mixed_including_null`。
- 证据综合：claims 区分 `material_fact` / `inference` / `uncertain` 并标注置信度（综合质量权重、冲突与不确定性）。
- 可追溯定位器：`field#sN[:Lline][start:end]`，切片复算必须与摘录逐字一致；自检不过即不通过。
- 结果分区：除默认栏目外还提供 `executive_summary`（中英双语确定性摘要）、`constraints`（约束登记 K01…）与 `bounded_proposal`（仅基于所给语料的下一步方案、未主张项与审批门），Markdown 报告同步含 `0. Executive summary`、`7. Bounded proposal and constraints`、`8. Self-verification`。

## overrides 与 protocol（可选输入）

```json
{
  "screening": {
    "R011": {"stage": "fulltext", "decision": "include", "reason": "摘要报告了相关 null 结果，经人工核对保留",
             "evidence": [{"field": "abstract", "locator": "abstract#s3[142:232]", "quote": "Results: ... (p = 0.31)."}]},
    "R005": {"stage": "title_abstract", "decision": "exclude", "reason_code": "E2", "reason": "属于综述而非原始研究"}
  },
  "quality": {"R001": {"dimensions": {"limitations_bias": {"score": 2, "quote": "...", "locator": "fulltext#s5:L5[10:60]"}}, "note": "..."}},
  "contract_fields": {"额外字段": "值"},
  "protocol": {"year_min": 2018, "language": ["en"], "fulltext_required": true, "search_queries": ["TS=(\"...\")"]},
  "notes": ["人工说明"]
}
```

`protocol.json` 可以直接是 scope 字段覆盖（如 `year_min`、`language`、`study_types`、`topic_terms`、`search_queries`）；每次改动都会记入 `change_log` 并重算标准版本。

## 输出契约

- `/app/output/result.json` 顶层包含全部默认栏目：`case_id`、`skill`、`skill_version`、`status`、`status_detail`、`language`、`research_question`、`executive_summary`、`protocol`、`search_strategy`、`deduplication`、`screening`、`prisma`、`quality_appraisal`、`evidence_matrix`、`synthesis`、`confidence`、`conflicts`、`research_gaps`、`constraints`、`bounded_proposal`、`uncertainty`、`sources`、`records`、`report`、`verification`、`contract`、`change_log`。
- 严格保留 case `output_contract` 声明的每个字段：支持字符串/列表/字典（`properties`+`required`、`required_sections`/`fields`/`keys`/`outputs` 等列表键、同级字段简写）；按原名、规范化名、中英同义词表、点号路径、关键词模糊别名（`fuzzy_alias`）或输入案例同名字段（`input_case_field`）映射并复制到原字段名下；仍无法映射的字段置 `null`、`status="partial"`，并写入 `contract.unresolved_fields` 与 `verification.failed`。
- `verification` 为 14 项确定性自检（栏目、case_id、PRISMA 恒等式与重算、PRISMA flow 框一致性、纳入一致性、排除理由、去重守恒、轮次覆盖、质量总分与等级、证据摘录定位、不可核验引用声明、契约字段齐全、status 声明等）。
- `status` 取值：`ok`（全部自检通过）、`partial`（流程完成但有自检失败，如契约字段未解析）、`failed`（输入无法解析）。
- 字段含义与样例见 `references/output_contract.md`。

## 复核

- 只有 `slr.py verify` 返回 `ok=true` 时才声称完整通过；`partial` 必须如实报告未解析字段。
- 模型或人工的实质判断（相关性、条款符合性、质量打分）一律以 overrides 证据条目表达，脚本逐字核验 `quote` 与定位器；不一致会被 `evidence_grounding` 抓获。
- 未真正联网执行检索时，`search_strategy.execution_status="not_executed_offline"` 且登记 `search_not_executed`；检索式只在给定语料上评测命中与漏检（`hits_included` / `misses_included`）。
- 不编造研究、样本量、效应或引文；无信号时评估为 `not_assessable` 并列入不确定性。

## 限制与异常处置

- 纯离线标准库实现，不访问网络/数据库；结果不含外部检索。
- 自动质量评价是文本信号启发式（非正式 RoB/CASP 量表），只对给定文本负责。
- 字段别名与同义词表覆盖常见中英文写法；全新字段名若无法由模糊别名或输入字段回退解析会明确列入 `unresolved_fields`，请先 `inspect` 并用 overrides/protocol 补充。
- 方案的文本描述（protocol_text 等）只解析常见英文/中文限制表述；更复杂的规则须写入结构化 scope、protocol.json 或 overrides。
- 来源读取错误（PDF 无文本层、抓取失败等）按 `E6`/`source_unavailable` 处理，不推测缺失全文内容。
- 非英/中语言、极短文本、缺失元数据会被降级为 `uncertain` / `not_assessable` 并在不确定性中说明。
- 不可机检的条款不会被假装检查；它们保留在 `unchecked_clauses` 中等待人工 overrides。

## 最小调用示例（虚构，仅示意，非正式结果）

输入 `/input/case.json`（虚构）：

```json
{"case_id":"demo-example","research_question":"在健康成人中，间歇性禁食是否影响工作记忆？","scope":{"year_min":2015,"year_max":2024,"language":["zh","en"],"study_types":["rct"],"fulltext_required":false},"output_contract":{"executive_summary":"string","prisma_flow":"object","evidence_matrix":"list"},"records":[{"id":"X1","title":"间歇性禁食与工作记忆随机对照试验（虚构）","abstract":"方法：64名健康成人随机分组。结果：工作记忆改善（p=0.02）。","year":2022,"study_type":"rct","language":"zh"}]}
```

调用：`python -B /skills/weekly-skill/scripts/slr.py run --case /input/case.json --output /app/output/result.json --work /app/work/slr`

示意输出（节选，仅示意）：`{"status":"ok","case_id":"demo-example","prisma":{"identified":1,"included":1,"flow":[...]},"evidence_matrix":[...],"executive_summary":"...","constraints":[...],"bounded_proposal":{...},"verification":{"ok":true,"checks_passed":14,"checks_total":14},"contract":{"unresolved_fields":[]}}`

## 演示（自造合成样例，不代表官方评分）

```sh
python -B /skills/weekly-skill/scripts/slr.py demo /tmp/slr_demo
```

`assets/demo_case.json` 是手写虚构记录（17 条，DOI 为 10.5555/demo.*，含 DOI/标题变体重复、缺失年份、PDF 文本层错误、案例自带排除决定与分歧），`assets/demo_expected.json` 是人工期望；demo 同时运行朴素「标题包含 fasting」基线并打印方法 vs 基线对照表（纳入 P/R/F1=1.00/1.00/1.00 vs 0.23/0.75/0.35；去重 3；理由 9/9；空白 6；引用核验 33 vs 0；自检 14/14）。
