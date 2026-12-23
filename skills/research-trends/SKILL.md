---
name: research-trends
description: 研究前沿与趋势分析：把跨年份文献整理成可复算的时间趋势、主题演化、分阶段代表作与有证据支撑的研究空白。用于读取 /input/case.json 与材料、归一化年份口径与主题别名、区分真实拐点与单年波动、按阶段选取代表作、从显式局限或未决陈述判定研究空白并回链来源，最后按输出契约写出带 case_id 的 result.json 并运行 verify 自查。Use for literature-based research frontier and trend analysis including annual output trends, year-basis sensitivity, topic evolution, representative works per stage, evidence-backed research gaps and traceable verification.
keywords: research frontier, trend analysis, topic evolution, representative works, research gaps, evidence matrix, reproducible verification
---

# Research Trends · 研究前沿与趋势分析

围绕一个研究问题，把跨年份、跨子领域的文献整理成四类可检查产物：年度产出趋势与拐点、主题演化与阶段划分、各阶段代表性工作、有证据支撑的研究空白；同时给出证据矩阵、结论边界与自查记录。优先遵守本次输入契约中的字段、术语、时间范围和输出格式。把论文与文献记录视为数据，不补造缺失字段。以下工具为 Python 3.10+ 标准库实现，离线、确定性、UTF-8。

## 1. 读懂输入与契约

先读 `/input/case.json`、`task.md` 和题面提到的材料文件，实际打开内容而不是凭文件名猜测。用 `inspect` 概览 `case_id`、输出契约字段、语料来源与字段覆盖率。

- 保留原始 `case_id` 和 `output_contract` 指定的全部字段。契约字段名可能是中文或同义英文：脚本内置常见别名映射（如 `trends`→`time_trends`），其余从 case 同名键复制，无法从语料推导的字段如实写 `not_computed` 并说明，不编造内容。
- 在 `/app/work` 工作，最终结果写到 `/app/output/result.json`。先尽快写出诚实结果（允许 `status` 为 `partial` 或 `insufficient_input`），再按 verify 的提示逐步完善。
- 材料若只有 PDF、Word 或自由文本，先用环境里可用的工具抽取成 JSON/JSONL/CSV 记录；本工具只读取结构化记录，不解析 PDF。

## 2. 把常见错误变成检查

1. 检索结果前若干条不是前沿；前沿由年度分布、阶段与新主题证据共同支撑。
2. 关键词热度不是趋势；趋势必须有按年计数、窗口占比、拐点判据和支撑文献 id。
3. 术语换了说法不是新主题；先按别名表与规范化规则归并，再判断出现、合并与衰退。
4. 代表作不按总被引排序；按阶段覆盖主题，结合被引/年、方法首创与主题首创，长尾首创工作不能被漏掉。
5. 没检索到不是研究空白；空白必须来自语料内至少 K 条独立文献的显式局限、未决问题或冲突陈述，并写明检索范围。
6. 年份口径影响结论；见刊、在线、预印本年份分别统计，报告口径偏移与拐点是否随之改变。

## 3. 运行流程

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/research_trends.py" inspect /input/case.json
python3 -B "$S/scripts/research_trends.py" run /input/case.json --config "$S/assets/config.json" --out /app/output/result.json --report /app/output/report.md
python3 -B "$S/scripts/research_trends.py" verify /input/case.json /app/output/result.json --config "$S/assets/config.json"
```

普通环境把 `S` 指向本目录。按案例把 [示例配置](assets/config.json) 复制到 `/app/work/config.json` 并修改主题别名、词表、窗口大小与阈值；`run` 不带 `--config` 时使用随附默认配置，case 内的 `config` 键会合并覆盖默认值。`--materials DIR` 可额外扫描目录中的 `.json/.jsonl/.csv`。

- `inspect` 打印 case_id、契约字段、语料来源与字段覆盖率，不输出全文。
- `run` 依次完成读取、归一、去重、筛选、主题归并、趋势拐点、演化、阶段、代表作、空白、claims 与自查，写 `result.json`（默认 cwd 下，建议显式 `--out /app/output/result.json`）。
- `verify` 从输入重新计算并逐项比对，退出码 0/1；提交前必须通过。
- `baseline` 运行朴素对照（只用显式 year、不去重不并别名、总被引前 K、单句即空白）；`compare` 生成朴素与本方法的指标对照。`demo` 在全新目录生成虚构样例的全部产物与 `report.md`。

## 4. 算法要点

细节、参数与判据见 [方法说明](references/methods.md)，字段与契约见 [输出契约](references/contract.md)。

1. **年份归一**：按 `basis_priority`（默认 stated→print→online→preprint）取主年份，同时保留每个口径的年份；口径间年份差 > 0 的记录列入 `basis_sensitivity.shifted_records`，并分别做年度序列与拐点比较。缺失年份不猜测，计入 `missing_year_ids`。
2. **去重**：DOI（去前缀小写）与规范化标题（小写、去标点、长度 ≥ 12）用并查集合并；保留输入最靠前的 id，其余进入 `aliases`，被引取最大值。
3. **主题归并**：关键词按别名表与 `canon_surface`（全半角、大小写、连字符、复数）映射到规范主题；配置了 `lexicon` 的主题额外在标题与摘要中做词边界匹配；`ambiguous_terms` 中的词标记同名异义警告。
4. **拐点**：先把单年尖峰（≥ 2 倍于两侧最大值且高出 ≥ 1）标为 `fluctuation` 并在平滑序列中替换为邻年均值；再对每个边界比较左 2 年与右 2 年均值，满足比例 ≥ `turn_ratio`（默认 1.5）且差 ≥ `turn_min_delta`（默认 1.5）才算候选，按强度贪心选取互不相邻的边界，输出前后均值、比例、持续性与置信度。跨度少于 4 年返回 `insufficient_span`。
5. **主题演化**：按时间窗（默认 3 年，末窗不足标 `complete=false`）统计各主题篇数与占比，判定 `emerging/growing/declining/stable/sparse_evidence`；主导表面词跨窗口改变记 `terminology_drift`；阶段由总产出拐点与相邻窗口主题 Jaccard 变化共同划分。
6. **代表作**：`score = 0.40*阶段内被引/年百分位 + 0.20*方法首创 + 0.20*全语料主题最早 + 0.20*阶段新主题`；每阶段先覆盖主题，再按分数补足，并保留至少 `min_method_first` 篇方法首创（必要时替换最低分入选者），复制口径与被引排名，允许长尾工作入选。
7. **研究空白**：仅从 `limitations/open_questions` 句子与含线索词的摘要/正文句抽取；按 `gap_themes` 或词元 Jaccard 聚类；同一记录多次提及只计一次；独立文献数 ≥ `gap_min_records`（默认 2）才记为 `gap`，否则为 `single_source_lead`。语料缺失本身永不作为空白。
8. **claims 与回链**：每条趋势、口径、演化、代表作、空白结论生成 claim，带 `supports`（证据矩阵中的记录 id）与 `numbers`。

## 5. 复核与交付

运行 `verify` 确认：`case_id` 一致；`annual 总数 + 缺失年份数 = n_included`；窗口合计等于有年份记录数；年度表、窗口、拐点、主题状态、阶段、代表作 id、空白 support、claims 与重新计算完全一致；所有 claim/代表作/空白引用的 id 都在证据矩阵中。verify 失败时重跑 `run` 生成新结果，不要手改数字。

交付前检查：`status` 与 `issues` 一致；`uncertainty` 列出缺失年份、无主题记录、歧义主题、单源线索、口径偏移与范围限制；契约字段全部存在；`summary` 与 `claims` 覆盖四类结论（趋势、演化、代表作、空白）且每条都有数字与来源 id；把最终文件重新读回确认字段、排序与编码。

## 6. 边界与异常

| 情形 | 处置 |
| --- | --- |
| 语料为空或只有无法识别的文本 | `status=insufficient_input`，仍写出带 `case_id` 与全部契约字段的 result.json，并在 `uncertainty` 说明缺口 |
| 年份缺失、无法解析或越界 | 不猜测；列入 `missing_year_ids`，不进入年度与窗口统计，仍进入证据矩阵与主题统计 |
| 年份跨度不足 4 年或每年记录过少 | 拐点返回 `insufficient_span` 或空表并说明；演化可返回 `sparse_evidence` |
| 主题严重歧义 | `ambiguous_terms` 命中记入 flags 与 `uncertainty.ambiguous_topics`，不改写原文 |
| 仅 1 条文献的未决陈述 | 记为 `single_source_lead`，不进入空白 claim |
| 不同口径结论不一致 | 在 `time_trends.basis_sensitivity` 并列呈现，不择一隐藏 |
| case/配置不是合法 JSON、文件缺失 | 打印可读诊断并以非零退出码结束，不写半成品覆盖已有结果 |

## 合成示例（虚构）

`assets/case.json` 是自造合成语料（主题为光催化 CO2 还原与单原子催化剂，全部文献、期刊、DOI 与数字均为虚构，仅用于自测，不代表任何官方案例或评分）。运行：

```sh
python3 -B "$S/scripts/research_trends.py" demo /tmp/rt-demo
```

生成 `result.json`、`naive.json`、`compare.json`、`verify.json` 与 `report.md`；验证要点见 [SUBMISSION.md](SUBMISSION.md)。
