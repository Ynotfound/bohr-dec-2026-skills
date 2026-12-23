# 运行契约与输出说明（research-novelty）

## 运行环境契约

- 技能安装位置：`/skills/weekly-skill`（技能根目录含 `SKILL.md`、`scripts/`、`references/`、`assets/`）。
- 输入：`/input/case.json` 与 `/input/task.md`；实际输入文件与题面是事实依据。若题面给出其他文件名或输出契约，以题面为准，并用 `inspect` 核对字段映射。
- 工作目录：`/app/work`；最终交付：`/app/output/result.json`（目录不存在时先创建）。
- 预算（题面给定）：64 次请求 / 900 秒 / 16384 tokens。本技能脚本离线、确定性、仅标准库，单次 `run` 即可完成，不需要外部检索或网络请求。
- 事实边界：不依据错误的领域标签补造数据、文献、引文或结论；输入中缺失的信息保持缺失并记入 `uncertainties` / `issues`。`case_id` 必须原样保留在结果顶层。

## 推荐执行流程

```bash
cd /skills/weekly-skill
python -B scripts/novelty.py inspect /input/case.json
python -B scripts/novelty.py run /input/case.json /app/work/out
python -B scripts/novelty.py verify /input/case.json /app/work/out
mkdir -p /app/output && cp /app/work/out/result.json /app/output/result.json
python -B scripts/novelty.py validate-result /app/output/result.json /input/case.json
```

退出码：`0` 成功或验证通过；`2` 输入/文件错误（stderr 为 `INPUT ERROR:` 或 `FILE ERROR:` 可读诊断）；`3` `verify` 或 `validate-result` 未通过。若标注文件可用，可在 `run` 追加 `--labels /app/work/labels.json` 生成 `comparison.json`（仅自测对照）。

## 输入字段（容错规范化）

| 概念 | 常见别名（节选） | 说明 |
| --- | --- | --- |
| case_id | `case_id`, `caseId`, `id`, `slug`, `task_id` | 缺失时结果留空并列入不确定性 |
| proposal | `proposal`, `research_proposal`, `idea`, `topic`, `study` | 可为对象或字符串；问题字段 `question` / `research_question` |
| 问题要素 | `object`, `variables`, `baseline`, `expected`/`expected_outcome`, `falsification` | 可放在 `proposal.components` 或平级；识别为 explicit / cue / missing |
| claims | `claims`, `novelty_claims`, `innovations`, `contributions` | 每项含 `id`、`text`、可选 `type`、`evidence` / `refs` |
| premises | `premises`, `feasibility_premises`, `constraints`, `assumptions` | 可位于 `proposal`、`feasibility` 或顶层 |
| sources | `sources`, `papers`, `literature`, `documents`, `references` | 列表或对象映射；可内嵌 `passages` / `evidence` / `findings` 记录 |
| records | `records`, `evidence_records`, `evidence` | 顶层证据记录，按 `source` / `source_id` 关联来源 |
| scope | `scope`, `retrieval`, `search_scope`, `protocol` | `include_keywords`, `exclude_keywords`, `date_range` |
| output_contract | `output_contract`, `outputContract`, `contract` | 可为对象、列表或字符串；提取 `required_fields` 等字段名 |
| labels（自测） | `claims`, `premises`, `conflicts`, `quote_issues`, `screening`, `testable`, `missing_components` | 仅用于 `--labels` 对照 |

字段被别名或对象形式读取时，`input_summary.mapping` 记录来源键名，`issues` 与 `change_log` 记录转换与输入问题。

## result.json 字段

| 字段 | 类型 | 内容 |
| --- | --- | --- |
| `case_id` | string | 原样保留输入 `case_id`（缺失为空字符串并在摘要/不确定性说明） |
| `schema_version` / `skill` | string / object | `research-novelty/1.0` 与名称、版本、确定性标记 |
| `status` | string | `complete` / `partial` / `insufficient_evidence` |
| `input_summary` | object | 输入规模、映射、`contract_present` 等 |
| `research_question` | object | 原始问题、五要素拆解（`status`/`text`）、`missing`/`weak`、`testable`、`score`、`rewrite`、`notes` |
| `screening` | object | 纳排条件、逐来源 `disposition`/`reason`/`matched_terms`、计数与候选池大小 |
| `comparison_matrix` | array | 每来源的任务/方法/数据/评价/结论字段与空字段记录 |
| `evidence_matrix` | array | 每条证据的编号、来源、定位、引文、`field`、极性、链接对象、`quote_status`、`grounded`、`verbatim` 等 |
| `novelty_assessment` | object | 每条创新陈述的类型、结论、相似度、最接近来源、重合/差异/未知维度、边界说明、`contested`、`ref_issues`；汇总、阈值与范围限定语 |
| `research_gaps` | array | 仅 `not_found_in_scope` 的候选空白，附范围限定说明 |
| `conflicts` | array | 方向相反或显式矛盾的证据组，`positions` 保留双方，`resolution=retained_both_no_average` |
| `feasibility` | object | 可行性结论、逐条前提状态/依据/降级、条件、阻碍前提、失败风险 |
| `uncertainties` | array | 代码化不确定性（范围受限、争议、引文问题、缺失要素、待定来源、前提风险等） |
| `issues` | array | 输入规范化与证据问题码、说明、关联 id |
| `summary` | string | 中文摘要（含范围受限与方法限制声明） |
| `sources` | array | 规范化来源清单（含筛后状态与字段） |
| `method_meta` | object | 方法版本、确定性、相似度公式、阈值、分词说明 |
| `change_log` | array | 规范化/补齐/降级等变更记录 |
| `limitations` | array | 方法与范围限制 |
| `output_contract` | object/null | 输入契约原样（未提供时为 `null`） |
| `contract_check` | object | `required` / `present` / `aliases` / `missing` |
| `verification` | object | `verify` 结果：`ok`、`failed`、`checks`（`run`/`demo` 生成时附带） |

## 契约字段别名补齐

若输入 `output_contract` 要求的字段名不是内置顶层键，`alias_canonical` 按关键词规则将其映射到内置章节（例如 `novelty_audit` → `novelty_assessment`，`comparison_table` → `comparison_matrix`，`question` → `research_question`，`risks_or_uncertainties` → `uncertainties`），并在结果顶层以原字段名写入同一内容、在 `contract_check.aliases` 记录映射。无法映射的字段进入 `contract_check.missing` 并触发 `validate-result` 失败与 `status=partial`；此时应回到输入核对契约，而不是编造字段内容。

## 常用枚举

- 覆盖结论 `verdict`：`covered`、`partially_covered`、`not_found_in_scope`、`cannot_determine`。
- 创新类型 `type`：`method`、`data`、`scenario_transfer`、`conclusion_revision`、`unspecified`。
- 引文状态 `quote_status`：`verified`、`mismatch`、`locator_only`、`not_verbatim`、`no_source_text`、`no_quote`、`unknown_source`。
- 前提状态 `status`：`supported_by_material`、`assumption`、`unsupported`、`unverified`。
- 筛选处置 `disposition`：`included`、`excluded`、`unclear`、`unclassified`。
- 可行性结论：`feasible_evidence_backed`、`feasible_conditional`、`blocked_on_unverified_or_unsupported_premises`、`cannot_determine`。
- 状态 `status`：`complete`、`partial`、`insufficient_evidence`。
