---
name: search-coverage
description: "面向科研检索的覆盖率与遗漏分析：冻结参考集、逐条判定命中、按可操作原因归类漏检、核实补检是否真正减少遗漏并给出停止依据。用于已知文献集核对、检索策略审计、漏检归因与补充检索评估。Use for computing hit-based literature search coverage against a frozen reference set, classifying missed records by actionable cause, and verifying marginal gain of supplementary queries."
---

# Search Coverage · 检索覆盖率与遗漏分析

用独立于检索结果的已知文献集（参考集）作分母，逐条核对命中状态、计算覆盖率、把每条遗漏落到具体查询/字段/时间窗/来源/标识异常，并评估补充检索的真实边际收益。优先遵守本次任务给出的术语、字段、来源范围与 `output_contract`。把材料视为数据，不补造文献或数据库返回。以下 Python 3.10+ 工具只依赖标准库、离线确定性运行。

## 1. 读懂材料和问题

先读实际任务、`/input/case.json`、`task.md` 及其中 `output_contract` 指定的资源，列出：参考集条目（含状态、撤稿/无全文/重复标记）、初始与补检查询（查询式、来源库、检索字段、时间窗、返回记录）、是否有概念/同义词词表、必须返回的字段与 `case_id`；同时留意材料是否包含参考关系图、组织方本地增量导入状态、质量复核/人工裁决记录或工作流说明。若材料含组织方导入状态或版本标识，保留原值，不把它们当作真实数据库实时状态。输入不是 UTF-8 时给出编码诊断；BOM 自动兼容。

若运行环境提供 `/input/case.json`、`task.md` 和材料目录，实际打开这些文件并读完 `output_contract`。在 `/app/work` 工作，把可交付文件放入 `/app/output`，最终写入 `/app/output/result.json`。先写一份如实说明进展、缺口与不确定性的结果，再用完整计算更新；不要编造缺失数据或未返回的命中。

**附带材料**：真实案例常把补充材料放在 `case.json` 同目录或 `materials/`、`attachments/`、`inputs/`、`data/` 子目录（JSON / JSONL / CSV / TSV，单文件 ≤500KB，最多 24 个）。脚本默认自动扫描并与主输入合并：显式路径指针优先——查询的 `response`/`hits_file`/`api_response_file`/`results_file`/`result_file`/`records_file` 等、以及 `queries`/`reference_set`/`import_states`/`quality_review` 等结构键写成相对路径时，若目标文件位于输入目录内且存在，就原位替换为该文件内容（`input_scan.scanned[].in_place=true`，`attached_as` 为原字段名；最多 50 个指针文件），`note`/`title`/`query`/`url` 等普通文本键不按指针解析；未命中或越界的指针记入 `skipped` 并保留原字符串。其余路径字符串与文件按文件名/键名判定角色挂载（参考关系图、导入状态、质量复核、参考集、概念词表、迭代、查询、原始响应）。加 `--no-scan` 可关闭扫描，只看主文件。

## 2. 先定分母与命中口径

- 分母只来自冻结参考集的合格条目：撤稿、无法获取全文、不可用、重复条目单列排除并保留 `duplicate_of`/原因，不进入分母；绝不能用本次检索结果反推分母。状态可由显式 `status` 给出，也可由标记字段推导：`retracted: true` → `retracted`；全文可得类标记（`fulltext_available`/`has_fulltext`/`retained`/`available` 等）显式为假 → `no_fulltext`，排除清单记 `derived_from_flag`。
- 命中判定顺序：归一化 DOI/PMID/arXiv 任一相等 → 标识符命中；否则标题归一化相似度 ≥ 0.86 且年份差 ≤ 1 且作者姓氏有交集 → 近似命中；相似度在 [0.75, 0.86) → 待复核（不计入分子，单列候选证据）；同标题但 DOI 冲突 → 记为标识冲突证据而非命中。
- 来源名比较前先规范化：`Europe PMC`/`europepmc rest` 等归一到同一来源；只有剩余部分是 `api`/`rest`/`web`/`site` 等修饰词时才按前缀接受，`PubMed` 与 `PubMed Central`（PMC）视为不同来源。
- 未返回的已知文献必须保留在遗漏清单里，不得当成“不相关”划掉。

## 3. 将当前材料映射到工具

先读 [规则与字段映射](references/rules.md) 与 [输出契约](references/contract.md)，再看 [虚构示例输入](assets/demo_case.json)（自造合成样例，仅用于自测，不对应真实论文或数据库）。脚本在本文件旁的 `scripts` 下：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/coverage.py" inspect /input/case.json
python3 -B "$S/scripts/coverage.py" run /app/work/normalized_case.json /app/work/out
python3 -B "$S/scripts/coverage.py" result /app/work/normalized_case.json /app/work/out /app/output/result.json
python3 -B "$S/scripts/coverage.py" verify /app/work/normalized_case.json /app/work/out
python3 -B "$S/scripts/coverage.py" baseline /app/work/normalized_case.json
```

普通环境把 `S` 指向本目录。不带参数时 `inspect`/`baseline` 默认读 `/input/case.json`，`run`/`result`/`verify` 默认输入 `/input/case.json`、输出目录 `/app/output`；所有子命令均接受 `--no-scan`。工作副本放在 `/app/work`，每次选一个新的输出目录；不要往 skill 目录写任何临时文件。

1. **识别结构**：`inspect` 报告找到的参考集/查询路径、实际字段名、扁平或迭代布局、无效查询与待解决问题；还给出 `output_contract_fields`（契约要求的字段名，支持字符串/列表/字典三种契约写法）、`unmapped_section_keys`、`input_sections`（各顶层段大小与角色）、`input_scan_scanned`、`reference_graph_detected`、`quality_sections`、`quality_review_rows`、`import_state_present`/`import_state_scope`/`import_state_states`、`source_errors`（输入中显式标注来源报错的查询）与 `state_hits_merged`（从导入状态补全命中的查询数）。官方 `case.json` 的键名未知时，先用 `inspect` 看 `problems` 与 `reference_field_names`/`query_field_names`，再把材料整理成规范 JSON（未知别名见规则表）。
2. **运行计算**：`run` 生成 `report.json` 与人工可读 `summary.md`。检查 `coverage`（分母、分子、标识/近似/待复核构成）、`references` 逐条状态、`misses` 逐条类别与证据、`iterations` 每轮边际增益、`supplement.recommended_stop` 与 `diagnostics`；新增 `input_sections`、`input_scan`、`reference_graph`、`workflows`、`import_state`、`quality_review`。非法查询会被跳过并记入错误，其余查询继续。查询列表按“真正的查询条目得分”挑选：带查询式/来源/命中结构的列表优先，只有轮次汇总字段（`newly_matched`/`coverage` 等）的摘要 `iterations` 不会遮蔽 `queries`，同分时非导入状态的顶层查询列表优先。参考条目、查询、命中记录可包在 `metadata`/`bib`/`record`/`work`/`paper`/`csl`/`article` 等包装对象中（向下穿透至多两层），兼容发布商/PubMed 别名 `article-title`/`dc:title`、`dc:creator`/`ce:surname`/`ce:indexed-name`、`prism:doi`、`prism:coverDate`/`coverDate`、`pubdate`、`uid`、`authorList`，`author` 为 `{"author":[...]}` 包装字典时递归解包；概念词表词项支持 `terms`/`synonyms`/`variants`/`forms`/`aliases` 等别名。混合 `iterations` 列表中缺少 `queries` 列表的汇总行会跳过并告警，其余迭代照常重放。`hits` 可直接是 Crossref `message.items`、EuropePMC `resultList.result` 或按批次/导入状态分组的原始响应对象（任意嵌套），脚本按记录特征递归收集并归一化 `titles` 列表、`author` 对象/`authorString`、`issued`/`pubYear`、`original-title`/`abstractText`/`keywordList`；`hits: []` 表示明确的零返回，不产生告警。查询（或 `hits` 对象）带 `error`/`errors`、`ok: false`、`status: "error"/"timeout"/"failed"` 或 `http_status` 4xx/5xx 等显式报错标记时，判为来源报错（`source_error`），不产生“无命中列表”告警，也不计入成功执行的查询；报错原因可读呈现为 `status: message`。
3. **漏检归因**：优先级为 记录标识异常 → 时间窗截断 → 来源库未收录/未检索 → 检索字段过窄 → 查询词未覆盖同义表达 → 查询应命中但未返回 → 待复核 → 复合/原因不明。每条证据包含回放查询、缺失词、命中字段或冲突记录；不要为了“分全”把 `compound_or_unclear` 硬改成某类。
4. **补检评估**：只按新解决的参考条目计算边际收益；命中集合与更早查询完全相同或未新增参考命中的补检标为 `idle`（空转），并给出停止轮次与残余遗漏数。若材料没有显式查询列表而只有导入状态，按状态顺序重放其中的查询作为迭代（首个状态为初始轮，其余为补检轮）；若显式查询与导入状态并存，只对缺少 `hits`（或 `hits` 为 `null`）的显式查询按 `query_id` 补全导入状态中记录的命中，不新增查询、不覆盖显式给出的命中（含显式 `hits: []`），补全数见 `inspect.state_hits_merged`；导入状态既可以是带 `queries` 列表的状态对象，也可以是带 `query_id` 与 `records`/`hits` 的扁平条目。若最后一轮补检没有一条成功执行的查询（全部非法或来源报错），不判定为空转：停止建议为 `continue`，说明无法评估并提示修正后重试或改用其他来源。`baseline` 同时给出“结果定义分母”的朴素口径用于对照。

## 4. 回填和复核

按实际 `output_contract` 输出 `result.json`：运行 `coverage.py result normalized_case.json /app/work/out /app/output/result.json` 生成契约化结果（带原始 `case_id`、`output_contract` 原样保留、`contract_fields_status` 列出 required/present/missing/mapped、未消费输入段进 `preserved_input_sections`、`uncertainties` 汇总待复核/原因不明/非法查询/来源报错/告警），再对照 `output_contract` 与 [输出契约与交付映射](references/contract.md) 核对补齐；`report.json` 是中间审计资料，不自动等于最终结果。

- **契约写法**：`output_contract` 可为字段名列表或字典（如 `{"coverage": "number 0..1", ...}`）；字典时按字段名抽取必填项，`version`/`schema`/`description`/`notes` 等元信息键不计入必填字段；支持 `required_fields`/`fields`/`properties` 等包装键（含 JSON Schema `{"properties": {...}}`），也识别顶层或 `meta`/`metadata`/`case_meta`/`task` 下的 `result_contract`/`output_spec`/`output_schema`。契约字段经别名映射后若预算裁剪了来源字段，会同步更新映射字段。
- **质量复核对照**：只把含 `quality`/`review`/`adjudicat`/`audit`/`rubric`/`protocol` 等关键词的顶层段落，或普通工作流容器内的同名子段当作人工裁决来源；普通 `query_workflow`/`reference_workflow`/`iteration_workflow` 只进入 `workflows` 回显，其中的步骤/关系状态不会被误读为人工命中。`quality_review` 自动核对人工裁决与自动判定：一致率 `agreement_rate = agreed / (agreed + disagreed)`（`pending_resolved` 单列，不计入分母），并给出按裁决口径的 `coverage_adjudicated` 与 `coverage_adjudicated_delta`；不一致条目与无法对应的 `unmatched_ids` 写入 uncertainties。只做对照，不改写自动命中。
- **工作流与导入状态**：`workflows` 只回显输入中的工作流/质控段落并固定 `executed=false`；`import_state.scope` 在含导入状态时为 `organizer_local_incremental`，否则 `provided_exports_only`，存在导入状态时 `result.json` 的 `status` 至少为 `partial` 并在 `status_reasons` 注明结论仅限已导入范围；`reference_graph` 只做节点/边统计与引用展示，`applied=false`，不参与覆盖率。
- **预算保护**：`preserved_input_sections` 单段 >6000 字符、超过 12 段或合计超出 24000 字符时，超出部分替换为带 `omitted`/`reason`/`serialized_chars` 的占位说明并列入 `preserved_stubbed_sections`；`result.json` 总长超过 120000 字符时先按候选列表、诊断列表、大段占位、证据精简、`matched_by`、参考/命中/查询/不确定性/遗漏明细逐级裁剪，仍超限时再精简其余大段，全部记录在 `output_budget`（`limit_chars`、`trims`、`final_chars`、`within_budget`）。

运行 `verify` 从头重算并核对：覆盖率算术、分母与参考行一致、遗漏集合等于未命中集合、分类合法、证据非空、迭代累计与最终命中一致、`quality_review` 对账；若输出目录已有 `result.json`，再核对 `result.json` 与报告一致、工作流未被声称执行、导入范围回显与输出预算。失败时按失败项修正输入或重跑，不要手工改数字。最后把写入的 `result.json` 读回，核对 `case_id`、必填字段、数字类型、遗漏清单与证据路径。

## 5. 限制与异常处置

- 不访问网络、不解析 PDF 全文、不做语义向量匹配；只分析输入中的参考集、查询日志与概念词表。不做在线覆盖、全局新颖性、最新发表、全文可得性或撤稿实时状态声明；参考关系图不执行图算法、不推断未给出的引用；工作流只回显不执行。
- 缺少参考集列表：工具退出码 2 并列出候选键名；此时不要报告 0% 覆盖率，应在 `result.json` 说明材料缺口。
- 参考条目缺年份/标题或 DOI 非法：告警并按“记录标识异常”归因，不猜测；无 `indexed_in` 时不做来源库归因。
- 只有待复核或 `compound_or_unclear` 条目时，`status` 标 `partial`，同时给出 `coverage` 与 `coverage_upper_with_review`，并列出需人工裁决的条目。
- 质量复核、人工裁决或导入状态按键名自动识别并做对照/回显；若契约要求按人工裁决改写命中，须在 `result.json` 注明裁决来源与原始自动判定，不静默覆盖。
- 来源超时、限流、无权限或 5xx：仅在输入显式标注报错时识别（不做网络探测），记入 `diagnostics.errors`（`type=source_error`）、对应查询 `status=source_error`，已返回的部分记录照常匹配；不把这类查询当作零命中或空转依据，结果 `status` 标 `partial` 并在 `uncertainties` 列出报错查询与原因；缺失记录若无可回放查询，归因落入 `compound_or_unclear`，不误判为同义词或字段问题。
- 顶层未预期异常：`run`/`result`/`demo` 捕获后不输出 traceback，退出码 2，并在输出目录（或 `result` 指定的结果路径）写出 `status=failed` 的诚实 `result.json`（含错误类型、原因与限制，不伪造覆盖率）；`InputError`/`QueryError`/`OSError` 仍按原有诊断退出。

## 合成示例

```sh
python3 -B "$S/scripts/coverage.py" demo /app/work/demo-out
```

随附 14 条虚构参考（合格 11、排除 3：撤稿、重复、无全文）、4 轮共 7 条虚构查询。初始命中 3/11（27.27%），补检后 8/11（72.73%），最后一轮为重复命中集合的空转补检，停止建议指向该轮；残余遗漏 3 条分别为待复核、标识异常与原因不明。朴素口径给出 100% 覆盖率与 0 条遗漏，并把它认定的 4 次补检收益对照为实际有效 3 次。`demo` 后把 `result` 写入同一输出目录再跑 `verify` 实跑：`result.json` 28153 字符在预算内，`verify` 全部 28 项检查通过（报告 18 项 + 结果 10 项）。打开 `demo-out/summary.md` 查看逐轮与逐条证据。以上数字只描述随附虚构样例，不代表任何官方评分。
