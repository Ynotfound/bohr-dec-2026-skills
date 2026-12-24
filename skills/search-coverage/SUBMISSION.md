# Search Coverage · 检索覆盖率与遗漏分析

[作品说明](SKILL.md) · [规则与字段映射](references/rules.md) · [输出契约](references/contract.md) · [回归测试](../../tests/test_search_coverage_skill.py)

## 好任务

检索返回很多记录，不代表该找到的关键文献都在其中。常见失效有四种：用检索结果自身定义分母，覆盖率自然接近满分；把没找到的已知文献当作不相关直接划掉，遗漏无从统计；漏检原因只写“数据库覆盖不足”，落不到具体查询式、字段和时间窗；补充检索只是换同义词重跑，命中集合没有新增，却报告遗漏下降。

真实材料还把证据拆在多个附带文件里：参考关系图、组织方本地增量导入状态、质量复核/人工裁决记录和工作流说明，并常把状态写成标记字段（如 `retracted: true`、`retained: false`）而不是统一的状态词。查询返回里还常夹带超时、限流或权限报错，若当成零命中，就会把数据库故障误判成检索策略问题。只吃单个 `case.json`、只认一种契约写法或把大段输入原样塞进结果的工具，在这些材料上会漏读、误判来源或产物膨胀。

这个 Skill 针对科研检索的“算覆盖—列漏检—做补检”闭环：以冻结参考集为分母，逐条判定命中状态（标识符、近似匹配、待复核、排除），把每条残余遗漏归到可操作类别并附回放证据，再按新增参考命中核实每轮补检的边际收益与停止时机，最后输出与朴素口径的对照，并把附带材料清点、复核对照与输出预算一起交代清楚。只使用输入材料，不替代数据库接入、全文阅读或系统综述正式纳排。

## 好作品

在 skill 目录使用 Python 3.10 及以上版本，无需安装第三方库，脚本离线确定性运行。首次演示选择一个新输出目录：

```sh
python3 -B scripts/coverage.py inspect assets/demo_case.json
python3 -B scripts/coverage.py demo /tmp/sc-demo-out
python3 -B scripts/coverage.py result assets/demo_case.json /tmp/sc-demo-out
python3 -B scripts/coverage.py verify assets/demo_case.json /tmp/sc-demo-out
python3 -B scripts/coverage.py baseline assets/demo_case.json
```

打开 `demo-out/summary.md` 查看逐轮覆盖、空转补检与逐条证据；`report.json` 保留完整中间审计数据。

**核心流程**　`inspect` 先识别实际输入结构（支持别名与嵌套、扁平或迭代查询布局、附带材料扫描结果与各顶层段角色，含 `source_errors` 与 `state_hits_merged`）并报告无效查询与字段问题；`run` 归一化参考集、匹配命中、计算覆盖率与补检收益、归类残余遗漏（来源报错查询记 `source_error`，不计入成功查询与空转判定），并输出 `input_sections`、`input_scan`、`reference_graph`、`workflows`、`import_state`、`quality_review`；`verify` 从输入重算并核对 18 项报告检查与 10–11 项结果检查；`baseline` 给出“结果定义分母”的朴素口径对照；`result` 把报告映射为契约化 `result.json`（保留 `output_contract`、列出缺失契约字段、汇总不确定性与变更记录、按预算保留未消费输入段），`verify` 同时核对落盘 `result.json` 与报告一致。不带参数时 `inspect`/`baseline` 默认读 `/input/case.json`，`run`/`result`/`verify` 默认输入 `/input/case.json` 与输出目录 `/app/output`；所有子命令支持 `--no-scan`。

**换材料时**　按 [规则](references/rules.md) 检查键名别名、状态词（撤稿/无全文/不可用/重复）与标记字段推导（`retracted: true`→撤稿、全文可得标记为假→`no_fulltext`，排除清单保留 `derived_from_flag`）、查询字段与时间窗、可选概念词表；来源比较先规范化（`Europe PMC`/`europepmc rest` 归一，`PubMed` 与 `PubMed Central` 视为不同来源）。同目录或 `materials/`、`attachments/`、`inputs/`、`data/` 子目录中的 JSON/JSONL/CSV/TSV 材料默认自动扫描并按角色合并（查询的 `response`/`hits_file`、顶层的 `queries`/`reference_set`/`import_states`/`quality_review` 等显式路径指针在输入目录内原位解析为文件内容并记 `in_place=true`，其余按角色挂载，单文件 ≤500KB、最多 24 个材料文件/50 个指针文件，`input_scan` 记录已读与跳过）；查询列表按条目得分择优（只有轮次汇总的 `iterations` 摘要不会遮蔽 `queries`），记录字段可穿透 `metadata`/`record`/`csl` 等包装对象并兼容 `article-title`/`prism:doi`/`pubdate`/`uid`/`authorList` 等别名；显式查询与导入状态并存时只对缺少 `hits` 的查询按 `query_id` 补全（不改写显式 `hits: []`）；只有组织方导入状态而无查询列表时，按状态顺序重放其中查询作为迭代并标明 `scope=organizer_local_incremental`（此时结果状态至少为 `partial`）；输入显式标注来源报错（`error`、`ok: false`、`status: "timeout"`、`http_status` 4xx/5xx 等）时记为 `source_error` 写入 `diagnostics.errors` 与 `uncertainties`，不产生“无命中列表”告警，也不当作零命中或空转依据。发布商元数据兼容 `dc:creator`/`ce:surname`/`ce:indexed-name`/`prism:coverDate`，概念词表接受 `synonyms`/`variants`/`forms`/`aliases`；混合 `iterations` 中的摘要行会跳过并告警；扁平导入状态条目（`query_id`+`records`）也按 `query_id` 补全命中；指针字段补充 `result_file`/`results_file`/`records_file` 等。按 [输出契约](references/contract.md) 把 `report.json` 映射为 `result.json`，支持列表、字典（如 `{"coverage": "number 0..1", ...}`）与包装对象三种 `output_contract` 写法，字典中的 `version`/`schema`/`notes` 等元信息键不计入必填字段，约 60 组常见别名自动映射。主脚本 `scripts/cov_core.py` 可被独立导入复用；`assets/demo_case.json` 与 `assets/bad_case.json` 均为自造合成样例，标注为虚构，不对应任何真实论文、作者或数据库。

**边界与异常**　撤稿、无法获取全文、重复（同 DOI 或同标题+年份）与不可用条目排除出分母并单列原因；缺年份/标题或 DOI 非法归为记录标识异常；同标题不同 DOI 记为标识冲突而非命中；近似匹配落在 [0.75, 0.86) 只列待复核不计入分子；无法归类的条目如实标为 `compound_or_unclear`；非法查询、未知字段、非列表命中、缺失参考集、坏 JSON 均给出可读诊断。质量复核只做一致率对照（`pending_resolved` 单列不计入一致率分母）与裁决口径覆盖率差值，不改写自动判定；只有含 `quality`/`review`/`adjudicat`/`audit`/`rubric`/`protocol` 等关键词的段落（或工作流容器内的同名子段）会作为人工裁决来源，普通 `query_workflow`/`reference_workflow`/`iteration_workflow` 只回显；工作流只回显且固定 `executed=false`；参考关系图只统计节点/边、`applied=false`，不参与覆盖率，不声称执行图算法、在线覆盖、全局新颖性、最新发表或全文/撤稿实时状态；来源超时/限流/无权限只在输入显式标注时识别（不做网络探测），已返回的部分记录照常匹配，无返回记录时不归因为同义词或字段问题而落入 `compound_or_unclear`。大段未消费输入与超大结果受预算保护：单段 >6000 字符、超 12 段或合计超 24000 字符的保留段落替换为占位说明并列名，`result.json` 超过 120000 字符时按候选、诊断、大段、证据、`matched_by` 及参考/命中/查询/不确定性/遗漏明细逐级裁剪并写入 `output_budget`；`run`/`result`/`demo` 捕获顶层未预期异常时不输出 traceback，退出码 2 并写出 `status=failed` 的诚实 `result.json`。

## 好效果

以下数字全部来自本次实际运行的回归测试与合成示例（`python3 -B -m unittest discover -s tests -p "test_search_coverage_skill.py"`，42 项全部通过；`coverage.py demo` / `result` / `verify` / `baseline` 实跑）。**均为自造样例，不代表官方评分**；未使用官方固定案例或预写答案，也不据此推断相对平台基础 Agent 的收益。

虚构示例含 14 条参考记录（合格 11 条，排除 3 条：撤稿、重复、无全文）、初始 3 条查询与 3 轮 4 条补检查询：

| 口径 | 分母 | 覆盖率 | 报告遗漏数 | 补检收益认定 |
| --- | --- | ---: | ---: | --- |
| 朴素（结果定义分母、未找到视为不相关） | 初始轮 8 条去重返回记录 | 100.00% | 0 | 4 条有返回的补检查询全部算收益 |
| 本方法（冻结参考集分母） | 11 条合格参考 | 初始 27.27%，最终 72.73%（含待复核上界 81.82%） | 3 | 仅 3 条确实新增参考命中，1 条空转 |

最终 8/11 命中中，标识符命中 7 条、标题+作者+年份近似命中 1 条；残余 3 条分别为待复核（相似度 0.7835）、记录标识异常（DOI 非法）与原因不明（`compound_or_unclear`）。第 4 轮补检查询与前一查询命中集合完全相同，被标为 `idle` 且停止建议指向该轮，朴素口径却把它计为收益。初始 3 条遗漏的归因与标注一致：同义词未覆盖（`microfibres` vs `microplastic*`）、时间窗截断（2016 年 vs 2018 起）、来源库未检索（Scopus 未在初始查询中）。demo 续跑 `result` 得到 28153 字符的 `result.json`（预算内，`missing_contract_fields` 为空，4 条 uncertainties），随后 `verify` 28 项检查全部通过（报告 18 项 + 结果 10 项）。

坏输入示例（`assets/bad_case.json`）实跑：1 条非法查询被跳过并记入错误，6 条告警（非法 DOI、未知状态、未知字段、时间窗反转、命中非列表等），其余结构正常计算并可通过 `verify`。回归测试覆盖正常/边界/错误/确定性共 42 项，包括真实接口响应形状（Crossref 列表标题/对象作者/issued、EuropePMC authorString、原始响应信封与分批导入状态）、字典容器、来源归一化、`result` 契约映射与 `verify` 结果一致性，以及 BOM 输入、空参考集（覆盖率输出 `null` 而非 0%）、坏 JSON 与缺失文件的退出码 2 诊断、篡改 `report.json` 后 `verify` 退出码 1、重复运行产物逐字节一致、布尔查询优先级与通配符回放、嵌套别名结构识别等。新增 6 项覆盖：附带 `reference_graph.json` 自动扫描挂载为参考集（3 节点 1 边、`used_as_reference_list=true`、`applied=false`、`retained:false` 推导 `no_fulltext` 并记 `derived_from_flag`、覆盖率 0.5）、质量复核对照（一致率 0.6667、裁决口径覆盖率 0.6667、差值 0.3334、`unmatched_ids` 与不确定性）、`PubMed` 与 `PubMed Central` 不再混同（缺来源记 `source_gap`）、字典契约 + 9000 字符大段占位（`section_too_large_for_result_budget`）+ 120000 字符预算内 `final_chars` 精确等于实际序列化长度且 `verify` 通过、导入状态重放为两轮迭代（初始/补检、覆盖率 1.0、工作流回显 `executed=false`、`organizer_local_incremental`）、保留段落预算（单段/总量上限、占位原因、`--no-scan` 关闭扫描后 0 段附带材料）。此前新增 4 项覆盖：显式指针 `response`/`hits_file` 原位解析（`in_place=true`、2/2 命中、缺失指针记 `explicit_material_not_found` 且保留原字符串、普通文本键不被解析）、轮次汇总 `iterations` 不遮蔽 `queries` 与导入状态按 `query_id` 补全命中（`state_hits_merged=1`、显式 `hits: []` 不被覆盖）、来源报错 `error: request timed out`/`timeout`/`ok: false` 的 `source_error` 处理与停止规则（最后一轮 `queries_ok=0` 不判空转、建议 `continue`、结果 `partial`、仍有成功空转查询时照常 `stop`）、`metadata` 包装与发布商别名（`article-title`/`prism:doi`/`pubdate`/`uid`/`authorList`、`retained: false` 推导 `no_fulltext`）以及纯导入状态结果的 `organizer_local_incremental` 范围说明。本轮再新增 3 项覆盖：发布商字段 `dc:creator`/`ce:surname`/`ce:indexed-name`/`prism:coverDate`、概念 `synonyms`/`variants`、扁平导入状态条目 `query_id`+`records` 合并（`state_hits_merged=1`）与混合迭代列表跳过摘要行并告警；`results_file` 指针原位解析、嵌套 `result_contract.properties` 契约与 `hit_list` 别名同步、普通 `query_workflow`/`reference_workflow` 不被误读为人工裁决而嵌套 `workflow.quality_review` 正常核对；200 参考/60 查询/119 命中触发多级预算仍 `within_budget=true` 且 `verify_result` 通过、CLI 未预期异常返回 2 并写出 `status=failed` 的诚实 `result.json`（无 traceback）。测试仅使用临时目录，不在 skill 目录产生缓存。

已知限制：不做在线检索与 PDF 全文解析，也不做在线覆盖、全局新颖性、最新发表、全文可得性或撤稿实时状态声明；近似匹配基于标题字符相似度 + 年份 + 姓氏，不做语义嵌入；质量复核只对照不改写自动判定，工作流只回显不执行，参考关系图只统计不执行图算法；漏检细分依赖输入中 `indexed_in`、`fields`、时间窗与概念词表的真实性，缺失时宁可输出 `compound_or_unclear` 供人工复核；超出预算的输入段以占位说明替代原值；来源超时/限流/无权限仅按输入显式报错标记识别，不做网络探测。

作品按 MIT 许可公开。制作记录仅包含本题公开题面、独立工作台操作与合成样例。
