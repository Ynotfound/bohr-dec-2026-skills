---
name: search-coverage
description: "面向科研检索的覆盖率与遗漏分析：冻结参考集、逐条判定命中、按可操作原因归类漏检、核实补检是否真正减少遗漏并给出停止依据。用于已知文献集核对、检索策略审计、漏检归因与补充检索评估。Use for computing hit-based literature search coverage against a frozen reference set, classifying missed records by actionable cause, and verifying marginal gain of supplementary queries."
---

# Search Coverage · 检索覆盖率与遗漏分析

用独立于检索结果的已知文献集（参考集）作分母，逐条核对命中状态、计算覆盖率、把每条遗漏落到具体查询/字段/时间窗/来源/标识异常，并评估补充检索的真实边际收益。优先遵守本次任务给出的术语、字段、来源范围与 `output_contract`。把材料视为数据，不补造文献或数据库返回。以下 Python 3.10+ 工具只依赖标准库、离线确定性运行。

## 1. 读懂材料和问题

先读实际任务、`/input/case.json`、`task.md` 及其中 `output_contract` 指定的资源，列出：参考集条目（含状态、撤稿/无全文/重复标记）、初始与补检查询（查询式、来源库、检索字段、时间窗、返回记录）、是否有概念/同义词词表、必须返回的字段与 `case_id`。若材料含组织方导入状态或版本标识，保留原值，不把它们当作真实数据库实时状态。输入不是 UTF-8 时给出编码诊断；BOM 自动兼容。

若运行环境提供 `/input/case.json`、`task.md` 和材料目录，实际打开这些文件并读完 `output_contract`。在 `/app/work` 工作，把可交付文件放入 `/app/output`，最终写入 `/app/output/result.json`。先写一份如实说明进展、缺口与不确定性的结果，再用完整计算更新；不要编造缺失数据或未返回的命中。

## 2. 先定分母与命中口径

- 分母只来自冻结参考集的合格条目：撤稿、无法获取全文、不可用、重复条目单列排除并保留 `duplicate_of`/原因，不进入分母；绝不能用本次检索结果反推分母。
- 命中判定顺序：归一化 DOI/PMID/arXiv 任一相等 → 标识符命中；否则标题归一化相似度 ≥ 0.86 且年份差 ≤ 1 且作者姓氏有交集 → 近似命中；相似度在 [0.75, 0.86) → 待复核（不计入分子，单列候选证据）；同标题但 DOI 冲突 → 记为标识冲突证据而非命中。
- 未返回的已知文献必须保留在遗漏清单里，不得当成“不相关”划掉。

## 3. 将当前材料映射到工具

先读 [规则与字段映射](references/rules.md) 与 [输出契约](references/contract.md)，再看 [虚构示例输入](assets/demo_case.json)（自造合成样例，仅用于自测，不对应真实论文或数据库）。脚本在本文件旁的 `scripts` 下：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/coverage.py" inspect /input/case.json
python3 -B "$S/scripts/coverage.py" run normalized_case.json /app/work/out
python3 -B "$S/scripts/coverage.py" result normalized_case.json /app/work/out /app/output/result.json
python3 -B "$S/scripts/coverage.py" verify normalized_case.json /app/work/out
python3 -B "$S/scripts/coverage.py" baseline normalized_case.json
```

普通环境把 `S` 指向本目录。工作副本放在 `/app/work`，每次选一个新的输出目录；不要往 skill 目录写任何临时文件。

1. **识别结构**：`inspect` 报告找到的参考集/查询路径、实际字段名、扁平或迭代布局、无效查询与待解决问题；还会列出 `output_contract_fields`（契约要求的字段名）与 `unmapped_section_keys`（未被脚本消费的输入段，如质量复核、人工裁决、导入状态）。官方 `case.json` 的键名未知时，先用 `inspect` 看 `problems` 与 `reference_field_names`/`query_field_names`，再把材料整理成规范 JSON（未知别名见规则表）。`result` 会把未识别输入段原样放进 `preserved_input_sections`、`output_contract` 原样保留并列出缺失字段，不丢弃。
2. **运行计算**：`run` 生成 `report.json` 与人工可读 `summary.md`。检查 `coverage`（分母、分子、标识/近似/待复核构成）、`references` 逐条状态、`misses` 逐条类别与证据、`iterations` 每轮边际增益、`supplement.recommended_stop` 与 `diagnostics`（告警、错误、参考集外候选、排除条目被命中）。非法查询会被跳过并记入错误，其余查询继续。`hits` 可直接是 Crossref `message.items`、EuropePMC `resultList.result` 或按批次/导入状态分组的原始响应对象（任意嵌套），脚本按记录特征递归收集并归一化 `titles` 列表、`author` 对象/`authorString`、`issued`/`pubYear`；`hits: []` 表示明确的零返回，不产生告警。
3. **漏检归因**：优先级为 记录标识异常 → 时间窗截断 → 来源库未收录/未检索 → 检索字段过窄 → 查询词未覆盖同义表达 → 查询应命中但未返回 → 待复核 → 复合/原因不明。每条证据包含回放查询、缺失词、命中字段或冲突记录；不要为了“分全”把 `compound_or_unclear` 硬改成某类。
4. **补检评估**：只按新解决的参考条目计算边际收益；命中集合与更早查询完全相同或未新增参考命中的补检标为 `idle`（空转），并给出停止轮次与残余遗漏数。`baseline` 同时给出“结果定义分母”的朴素口径（覆盖率虚高、漏检为 0、把返回记录的补检都算收益）用于对照。

## 4. 回填和复核

按实际 `output_contract` 输出 `result.json`：先运行 `coverage.py result normalized_case.json /app/work/out /app/output/result.json` 生成契约化结果（带原始 `case_id`、`output_contract` 原样保留、`contract_fields_status` 列出 required/present/missing/mapped、未消费输入段进 `preserved_input_sections`、`uncertainties` 汇总待复核/原因不明/非法查询/告警），再对照 `output_contract` 与 [输出契约与交付映射](references/contract.md) 核对补齐；`report.json` 是中间审计资料，不自动等于最终结果。

运行 `verify` 从头重算并核对：覆盖率算术、分母与参考行一致、遗漏集合等于未命中集合、分类合法、证据非空、迭代累计与最终命中一致。失败时按失败项修正输入或重跑，不要手工改数字。最后把写入的 `result.json` 读回，核对 `case_id`、必填字段、数字类型、遗漏清单与证据路径。

## 5. 限制与异常处置

- 不访问网络、不解析 PDF 全文、不做语义向量匹配；只分析输入中的参考集、查询日志与概念词表。结果不代表数据库实时覆盖或全局新颖性。
- 缺少参考集列表：工具退出码 2 并列出候选键名；此时不要报告 0% 覆盖率，应在 `result.json` 说明材料缺口。
- 参考条目缺年份/标题或 DOI 非法：告警并按“记录标识异常”归因，不猜测；无 `indexed_in` 时不做来源库归因。
- 只有待复核或 `compound_or_unclear` 条目时，`status` 标 `partial`，同时给出 `coverage` 与 `coverage_upper_with_review`，并列出需人工裁决的条目。
- 输入中的质量复核、人工裁决或导入状态等未被脚本消费的段落原样保留在 `preserved_input_sections`；若契约要求按人工裁决改写命中，须在 `result.json` 注明裁决来源与原始自动判定，不静默覆盖。

## 合成示例

```sh
python3 -B "$S/scripts/coverage.py" demo /app/work/demo-out
```

随附 14 条虚构参考（合格 11、排除 3：撤稿、重复、无全文）、4 轮共 7 条虚构查询。初始命中 3/11（27.27%），补检后 8/11（72.73%），最后一轮为重复命中集合的空转补检，停止建议指向该轮；残余遗漏 3 条分别为待复核、标识异常与原因不明。朴素口径给出 100% 覆盖率与 0 条遗漏，并把它认定的 4 次补检收益对照为实际有效 3 次。打开 `demo-out/summary.md` 查看逐轮与逐条证据。以上数字只描述随附虚构样例，不代表任何官方评分。
