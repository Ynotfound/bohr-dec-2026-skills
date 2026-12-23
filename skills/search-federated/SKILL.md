---
name: search-federated
description: "多数据库联合检索：把多个学术数据库导出的检索记录归一化、跨库去重、按字段来源优先级合并并逐字段保留来源，输出可排序筛选、可回溯、带覆盖缺口与不确定性的结果 JSON。用于科研文献多源检索、去重合并、字段冲突处理、覆盖率核对与结果复核。Federated multi-database literature search: normalize heterogeneous exports, cross-database deduplication with identifier and fuzzy matching, provenance-preserving merge, ranking and coverage-gap reporting."
---

# Search Federated · 多数据库联合检索

把来自多个学术数据库（Crossref、PubMed/EuropePMC、OpenAlex、Semantic Scholar、arXiv 或同构导出）的检索记录归并成一份不重复、字段可用、逐字段可回溯的结果集，并明确说出没覆盖到的库、字段和待人工仲裁的重复判定。脚本只用 Python 3.10+ 标准库，离线、确定性；不联网查询、不补造文献。

## 1. 适用条件

- 输入是某个科研检索案例：`/input/case.json`（以及 `/input/task.md`，可能同目录附有 JSON/JSONL/CSV 导出文件）。
- case 中含有一个或多个数据库的检索结果记录；字段命名、嵌套结构、日期/作者/DOI 写法因库而异，甚至含失败/限流/空结果块。
- 输出需要：合并后的候选文献集、排序/筛选依据、每条记录的来源与字段级溯源、冲突与缺口说明、运行状态与不确定性。

不适用：需要真实在线查询或全文精读的任务；本 Skill 只处理已经提供的离线导出，不声称实时库覆盖。

## 2. 先读材料

1. 打开 `/input/case.json`、`task.md`，以及 `environment/resources.yaml`（若存在），列出 `output_contract`、`case_id`、研究问题、各库输入块与状态。只信实际文件内容，不依据文件名或标签猜测。
2. 用 `inspect` 看脚本自动识别出的来源、记录数、跳过项和契约字段，再决定是否需要补充说明。
3. 在工作目录 `/app/work` 操作，把最终结果写到 `/app/output/result.json`；先落盘一份诚实结果，再逐步完善。

## 3. 运行步骤（命令）

```sh
S=/skills/weekly-skill   # 普通环境指向本目录
python3 -B "$S/scripts/fedsearch.py" inspect /input/case.json
python3 -B "$S/scripts/fedsearch.py" run /input/case.json --out /app/output
python3 -B "$S/scripts/fedsearch.py" verify /input/case.json /app/output/result.json
```

- `run` 自动完成：来源发现（含同目录附件 JSON/JSONL/CSV 扫描）→ 字段归一（别名表见 `references/rules.md`）→ 去重（精确标识符 + 标题/作者/年份/期刊模糊比对，阈值与权重可配置）→ 按来源优先级合并并记录冲突 → 相关性打分、筛选与排序 → 覆盖统计、单库记录识别、缺口与不确定性 → 写 `result.json`。
- `run` 会保留 `case_id`，并按 `output_contract`（若有）补充缺失的契约字段（映射见 `references/contract.md`）；未知名称只标记不编造。
- 若 `task.md` 要求契约之外的补充说明，可在 `result.json` 中增加字段（保留全部核心段落，不动已有记录与溯源），然后运行 `verify --skip-recompute` 检查内部一致性。
- 可用 `--config assets/config.json` 覆盖来源优先级、阈值和排序权重；`--no-scan` 关闭同目录附件扫描。

## 4. 关键规则摘要

- 身份判定：DOI/PMID/arXiv 精确相等直接合并（`confidence=exact`）；DOI 同时存在且不同视为不同作品不合并；无精确标识符时按 `0.62*标题 + 0.20*作者 + 0.13*年份 + 0.05*期刊` 加权，`>=0.86` 自动合并，`0.62–0.86` 进入 `evidence.arbitration_queue` 等待人工仲裁（不自动合并）。
- 合并：每个字段按 `source_priority`（默认 Crossref > PubMed > EuropePMC > OpenAlex > Semantic Scholar > arXiv > 其他）取值；并列时取字段更完整者；来源间值不一致写入 `conflicts`，保留全部候选值。撤回标记任一来源为真即置真（安全优先）并记冲突。
- 排序与筛选：相关性 = 查询词在 title(3)/keywords(2)/abstract(1) 的加权命中率；综合分 = `0.55*相关性 + 0.25*多库一致性 + 0.20*元数据完整度`（无查询词时用 `0.45*一致性 + 0.35*完整度 + 0.20*有DOI`）。撤回记录默认 `exclude_retracted` 仍保留在 `records`。低相关记录标记 `exclude_low_relevance` 但不删除。
- 缺失 vs 未知：字段在所有来源都不存在记 `missing`，存在但无法解析（如年份 `n.d.`、DOI 格式非法）记 `unknown`/`invalid`；冲突单列在 `conflicts` 与 `evidence.conflicts`。
- 失败降级：来源带 error/429/timeout/denied 等标记时状态为 `failed`/`partial`，在 `gaps` 与 `status_detail.incomplete_parts` 明说；空结果块记 `source_empty`；无标题且无任何标识符的记录进 `skipped` 而不是硬塞进结果。

## 5. 输出与复核

`result.json` 顶层包含：`case_id`、`status`（completed/partial/empty/failed）、`status_detail`、`summary`、`research_question`、`queries`、`sources`、`coverage`、`records`（合并记录，字段+溯源+冲突+raw_members）、`candidates`（排序视图）、`evidence`（合并组、仲裁队列、冲突、配对评分）、`gaps`、`uncertainty`、`limitations`、`retracted_records`、`input_scan`、`method`、`contract_check`、`change_records`，以及 `output_contract` 要求的全部字段。字段级说明见 `references/contract.md`。

`verify` 默认从 `case.json` 重新跑确定性管线并逐项比对（`case_id`、契约字段、统计对账 `total_raw = parsed + skipped`、`parsed = merged + duplicate_removed`、每条记录的成员与溯源、排序名次 1..N）；失败返回码 1 并列出差异。`--skip-recompute` 只做内部一致性检查，用于人工补充字段后的复核。

## 6. 异常与限制

- case 无法解析：`run` 也会写出 `status=failed` 的最小 `result.json`（含 `case_id` 与错误说明），不编造记录。
- 日期/作者/期刊写法差异走别名与归一；仍无法解析时保留原始快照在 `raw_members` 并标 `unknown`。
- 乱码（mojibake）会被修复并标记 `encoding_anomalies_repaired`，原始值保留在 `raw_members`。
- 限制：只覆盖输入中提供的记录；相关性是词面重叠而非语义评审；模糊去重可能漏配或误配（后者进入仲裁或标 `fuzzy_merge`）；冲突按优先级裁决不代表语义正确；`output_contract` 未知字段名不猜测内容。

## 合成示例（虚构数据，非官方案例）

```sh
python3 -B "$S/scripts/fedsearch.py" demo /app/work/demo
```

读取 `assets/demo_case.json`（3 个库 + 1 个限流失败库，含重复、年份冲突、撤回、乱码、单库记录和一对边界近似重复），输出 `result.json`、`compare.json`（朴素拼接 vs 本流程对照）与 `verify.json`。示例数字只描述随附虚构样例。
