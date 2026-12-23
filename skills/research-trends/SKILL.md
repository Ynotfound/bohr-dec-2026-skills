---
name: research-trends
description: "研究前沿与趋势分析：读取 /input/case.json 与 /input/task.md，对给定语料做可复核的文献综述综合（主题、时间趋势、共识与分歧、代表作、空白、前沿、冲突）、偏倚评估、事实/推断/未知分离、前瞻性检索协议、边界声明、比较字段与限定研究方案，写出 /app/output/result.json。保留原始 case_id 与 output_contract，按语义路由回填契约字段，运行 42 项自查（verify）。Use for literature-based research frontier and trend analysis: evidence synthesis, bias assessment, prospective search protocol, boundaries, facts/inferences/unknowns, comparison fields, timeline, recommendations and bounded unexecuted proposal with traceable verification."
keywords: research frontier, trend analysis, literature review synthesis, bias assessment, evidence matrix, research gaps, prospective protocol, reproducible verification
---

# Research Trends · 研究前沿与趋势分析

## 0. 立刻执行（唯一必需命令）

```sh
python3 -B /skills/weekly-skill/scripts/research_trends.py run
# 没有 python3 或安装路径不同：python -B "$SKILL_DIR/scripts/research_trends.py" run
```

- 零参数默认：读 `/input/case.json`，写 `/app/output/result.json`（无 `/app` 时写当前目录 `result.json`），并在同目录写 `report.md`。
- 这一条命令完成全部工作：契约解析 → 语料读取（case 内联记录、多格式材料、`environment/resources.yaml`）→ 去重与筛选（含逐条 rationale）→ 主题与时间趋势 → 文献综述/偏倚/事实-推断-未知/时间线/比较字段/检索协议/边界/建议/方法 → 空白/冲突/前沿/限定方案/claims → 语义契约回填 → 42 项自查 → 写 `result.json` 与 `report.md`。
- 不要先读 `references/`、demo 或输出样例；只有需要核对判据或字段细节时再查 [方法说明](references/methods.md) 与 [输出契约](references/contract.md)。
- 普通环境可显式传参：`run /path/case.json --out /path/result.json --report /path/report.md`；`verify /path/case.json /path/result.json` 从输入重算并比对（退出码 0/1）。
- 命令只打印一行 JSON 摘要：`status`、各块计数、`n_verification_checks`、`verification_failed`、`out`、`report`。不要在对话里逐条打印语料或重复整轮试跑。

## 1. 运行时契约（Harbor）

- 输入：`/input/case.json`、`/input/task.md`；输出：`/app/output/result.json`；工作目录 `/app/work`；Skill 安装目录 `/skills/weekly-skill`。
- 预算：64 次请求 / 900 秒 / 单次响应 16k tokens。最小路径 = 一次 `run`（必要时再一次 `verify`）；查询概览用 `inspect`（只输出契约字段、来源与字段覆盖率，不输出全文）。
- 脚本纯 Python 标准库、离线、确定性、UTF-8、可从任意当前目录运行；顶层 try/except，意外异常写出诚实降级 `result.json`（保留 `case_id`、`output_contract` 与契约字段，`status=insufficient_input`），不打印 Traceback，不覆盖已有可用结果。
- 把语料当数据：不补造缺失字段，不声明全球完整性、全球新颖性或已完成的实验。

## 2. result.json 顶层输出块

- 基础：`schema_version`、`case_id`、`status`、`issues`、`research_question`、`summary`、`scope`、`screening`、`evidence_matrix`、`time_trends`、`topic_evolution`、`representative_works`、`research_gaps`、`research_frontier`、`conflict_evidence`、`research_proposal`、`claims`、`uncertainty`、`constraints`、`change_log`、`verification`、`contract_fields`（以及原始 `output_contract` / `contract_preserved`）。
- 综述与边界：`literature_review`（按 scope/evidence_base/theme/time_trends/agreements/disagreements/representative_works/research_gaps/frontier_proposal/boundaries 小节综合，含 references）、`fact_inference_unknown`（facts/inferences/unknowns 分离）、`bias_assessment`（偏倚条目与总体等级）、`boundaries`（in_scope/out_of_scope/assumptions/evidence_limits/not_claimed/适用与不适用）、`search_protocol`（case 协议 + 实际应用纳排 + 未执行的前瞻性协议 `prospective_protocol`）、`timeline`、`comparison_fields`、`references`、`recommendations`（全部 proposed、未执行）、`methods`（流程、参数、规则、复现命令）、`completion`（核心交付块、契约字段解析、数据限制）、`requirements_trace`（case 要求与契约字段逐条核对）。

## 3. status 语义

- `insufficient_input`：没有可纳入记录（`issues` 含 `no_usable_records`）。
- `complete`：有纳入记录，且没有硬问题（契约字段全部可解析；至少一部分年份可解析）。
- `partial`：有纳入记录，但存在硬问题：`unresolved_contract_fields:N`（契约字段只能 `not_computed`）或 `no_parseable_years`。
- 数据限制（`records_missing_year:N`、`span_under_4_years`、`records_without_topics:N`、`no_sustained_turning_point:...`、`skipped_materials:N`）写入 `issues` 与 `completion.data_limitations`，不降级 `status`。先写诚实结果；没有把握时 `partial`/`insufficient_input` 都可接受，但不得留空文件。

## 4. 契约字段解析顺序

`native`（含候选键：原名、去括号、ASCII 片段）→ 英文别名 `alias:<key>` → 中文别名 `alias_zh:<key>` → 语义路由 `semantic:<target>`（用字段名与说明按关键词路由到 `literature_review`、`search_protocol`、`bias_assessment`、`boundaries`、`fact_inference_unknown`、`comparison_fields`、`timeline`、`references`、`recommendations`、`requirements_trace`、`methods`、`evidence_matrix`、`time_trends` 等原生块）→ `copied_from_case` → `not_computed`（值为带 `reason` 与 `available_fields` 的对象，绝不编造）。每项解析写入 `contract_fields[{field, resolution}]`；未解析字段列入 `completion.unresolved_contract_fields` 与 `requirements_trace`（status=unresolved）。原始 `output_contract` 原样写入结果。

## 5. 证据与复核要点（把常见错误变成检查）

1. 检索结果前若干条不是前沿；前沿由年度分布、阶段与主题状态证据支撑，仅指语料内相对增长或低置信度近期活跃代理。
2. 关键词热度不是趋势；趋势必须有按年计数、窗口占比、拐点判据与支撑文献 id；年份口径（stated/print/online/preprint）分别统计并报告敏感性；缺失年份不猜测。
3. 术语换了说法不是新主题；先归并别名再判断演化；代表作不按总被引排序，按阶段覆盖主题并保留方法首创。
4. 没检索到不是研究空白；空白需 ≥ `gap_min_records` 条独立文献显式陈述，单源只记线索；冲突只转述不裁决；proposal 与 recommendations 一律 `status=proposed`、`executed=false`、`bounded=true`。
5. 证据矩阵每行带 `locator/source_file/excerpt/excerpt_field/excerpt_span/quote/quote_span/inclusion_reason/comparison_fields`（年份、被引、篇均被引、摘要、局限数、主题 + 输入额外标量字段）；`screening.rationale` 覆盖每条 include/exclude/merge/reject 决定与理由；claims 带 `supports/numbers/evidence_quotes`（id/field/quote/char_span/locator/source_file）。
6. 综述只重组所给语料证据，每节列出 supporting ids；事实、推断、未知分开；偏倚评估逐项给出等级与缓解；边界块写明适用/不适用与明确不声明项；前瞻性协议标注 proposed_not_executed。
7. `verify` 共 42 项：原 27 项（状态/年度/窗口/拐点/波动/口径/主题/阶段/代表作/空白/前沿/冲突/方案/claims 投影一致、引用闭包、计数守恒、契约保留、引文可追溯等）+ 10 项投影一致（文献综述、偏倚、边界、协议、事实/推断/未知、时间线、比较字段、建议、方法、需求追踪）+ 5 项结构检查（契约解析有效、证据行比较字段齐备、定位与纳入理由齐备、筛选 rationale 完整、引文有字符 span）。verify 失败时重跑 `run`，不要手改数字。

## 6. 边界与异常处置

| 情形 | 处置 |
| --- | --- |
| 语料为空或只有无法识别的文本 | `status=insufficient_input`，仍写出带 `case_id` 与全部契约字段的 result.json，并在 `uncertainty`/`boundaries` 说明缺口 |
| 材料缺失或无法解析（含 `resources.yaml` 引用） | 不猜测内容；列入 `scope.skipped_materials` 与 `issues`（`skipped_materials:N`），`boundaries.evidence_limits` 说明 |
| 年份缺失、无法解析或越界 | 不猜测；缺失年份记录仍入证据矩阵与主题统计，不进入年度/窗口统计；文本恢复年份在 `uncertainty.text_year_ids` 标出 |
| 年份跨度不足 4 年或样本过小 | 拐点返回 `insufficient_span` 或空表；偏倚 `small_sample` 升级为 high/medium，边界与未知项说明 |
| 契约字段无法推导 | 记 `not_computed`（带 reason）；`status=partial`；列入 `completion.unresolved_contract_fields` 与 `requirements_trace` |
| 无新兴/增长主题或证据不足以提出方案 | 必要时给出 `recent_activity_proxy` 低置信度代理；有空白时方案仅依据空白，否则 `not_proposed` |
| 畸形记录/case 或配置非法 JSON | 非对象记录计入 `screening.rejected_non_objects` 与 rationale；尽量容错并写出合法 result.json；致命错误由顶层捕获走 `error_result` 诚实降级，返回非零但不打印 Traceback |

## 7. 可选命令与合成示例（虚构）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/research_trends.py" run        # 唯一必需命令
python3 -B "$S/scripts/research_trends.py" verify     # 独立重算 42 项检查，退出码 0/1
python3 -B "$S/scripts/research_trends.py" inspect    # 契约字段/来源/覆盖率概览
python3 -B "$S/scripts/research_trends.py" demo /tmp/rt-demo   # 合成样例：result/naive/compare/verify/report
```

`assets/case.json` 与 `assets/demo-config.json` 是自造合成语料与演示配置（光催化 CO2 还原主题，全部文献、期刊、DOI 与数字均为虚构，仅用于自测，不代表官方评分；默认 `assets/config.json` 为通用空配置，只有 `demo` 或显式 `--config` 才加载 demo 配置）。实测数字见 [SUBMISSION.md](SUBMISSION.md)。
