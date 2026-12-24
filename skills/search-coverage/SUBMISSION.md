# Search Coverage · 检索覆盖率与遗漏分析

[作品说明](SKILL.md) · [规则与字段映射](references/rules.md) · [输出契约](references/contract.md) · [回归测试](../../tests/test_search_coverage_skill.py)

## 好任务

检索返回很多记录，不代表该找到的关键文献都在其中。常见失效有四种：用检索结果自身定义分母，覆盖率自然接近满分；把没找到的已知文献当作不相关直接划掉，遗漏无从统计；漏检原因只写“数据库覆盖不足”，落不到具体查询式、字段和时间窗；补充检索只是换同义词重跑，命中集合没有新增，却报告遗漏下降。

这个 Skill 针对科研检索的“算覆盖—列漏检—做补检”闭环：以冻结参考集为分母，逐条判定命中状态（标识符、近似匹配、待复核、排除），把每条残余遗漏归到可操作类别并附回放证据，再按新增参考命中核实每轮补检的边际收益与停止时机，最后输出与朴素口径的对照。只使用输入材料，不替代数据库接入、全文阅读或系统综述正式纳排。

## 好作品

在 skill 目录使用 Python 3.10 及以上版本，无需安装第三方库，脚本离线确定性运行。首次演示选择一个新输出目录：

```sh
python3 -B scripts/coverage.py inspect assets/demo_case.json
python3 -B scripts/coverage.py demo /tmp/sc-demo-out
python3 -B scripts/coverage.py result assets/demo_case.json /tmp/sc-demo-out2 /tmp/sc-result.json
python3 -B scripts/coverage.py verify assets/demo_case.json /tmp/sc-demo-out2
python3 -B scripts/coverage.py baseline assets/demo_case.json
```

打开 `demo-out/summary.md` 查看逐轮覆盖、空转补检与逐条证据；`report.json` 保留完整中间审计数据。

**核心流程**　`inspect` 先识别实际输入结构（支持别名与嵌套、扁平或迭代查询布局）并报告无效查询与字段问题；`run` 归一化参考集、匹配命中、计算覆盖率与补检收益、归类残余遗漏；`verify` 从输入重算并核对覆盖率算术、分母与参考行、遗漏集合、分类税表、证据非空、迭代累计；`baseline` 给出“结果定义分母”的朴素口径对照；`result` 把报告映射为契约化 `result.json`（保留 `output_contract`、列出缺失契约字段、汇总不确定性与变更记录、原样保留未消费输入段），`verify` 同时核对落盘 `result.json` 与报告一致。

**换材料时**　按 [规则](references/rules.md) 检查键名别名、状态词（撤稿/无全文/不可用/重复）、查询字段与时间窗、可选概念词表；按 [输出契约](references/contract.md) 把 `report.json` 映射为 `result.json`，保留原始 `case_id` 与 `output_contract` 全部字段，写清 `status`、不确定性与证据路径。主脚本 `scripts/cov_core.py` 可被独立导入复用；`assets/demo_case.json` 与 `assets/bad_case.json` 均为自造合成样例，标注为虚构，不对应任何真实论文、作者或数据库。`hits` 可直接接收 Crossref `message.items`、EuropePMC `resultList.result` 或分批导入状态等原始响应对象并自动展平；兼容 `titles` 列表、`author`/`authorString`、`issued`/`pubYear` 等真实接口字段形状。

**边界与异常**　撤稿、无法获取全文、重复（同 DOI 或同标题+年份）与不可用条目排除出分母并单列原因；缺年份/标题或 DOI 非法归为记录标识异常；同标题不同 DOI 记为标识冲突而非命中；近似匹配落在 [0.75, 0.86) 只列待复核不计入分子；无法归类的条目如实标为 `compound_or_unclear`；非法查询、未知字段、非列表命中、缺失参考集、坏 JSON 均给出可读诊断。

## 好效果

以下数字全部来自本次实际运行的回归测试与合成示例（`python3 -B -m unittest discover -s tests -p "test_search_coverage_skill.py"`，29 项全部通过；`coverage.py demo` / `verify` / `baseline` 实跑）。**均为自造样例，不代表官方评分**；未使用官方固定案例或预写答案，也不据此推断相对平台基础 Agent 的收益。

虚构示例含 14 条参考记录（合格 11 条，排除 3 条：撤稿、重复、无全文）、初始 3 条查询与 3 轮 4 条补检查询：

| 口径 | 分母 | 覆盖率 | 报告遗漏数 | 补检收益认定 |
| --- | --- | ---: | ---: | --- |
| 朴素（结果定义分母、未找到视为不相关） | 初始轮 8 条去重返回记录 | 100.00% | 0 | 4 条有返回的补检查询全部算收益 |
| 本方法（冻结参考集分母） | 11 条合格参考 | 初始 27.27%，最终 72.73%（含待复核上界 81.82%） | 3 | 仅 3 条确实新增参考命中，1 条空转 |

最终 8/11 命中中，标识符命中 7 条、标题+作者+年份近似命中 1 条；残余 3 条分别为待复核（相似度 0.7835）、记录标识异常（DOI 非法）与原因不明（`compound_or_unclear`）。第 4 轮补检查询与前一查询命中集合完全相同，被标为 `idle` 且停止建议指向该轮，朴素口径却把它计为收益。初始 3 条遗漏的归因与标注一致：同义词未覆盖（`microfibres` vs `microplastic*`）、时间窗截断（2016 年 vs 2018 起）、来源库未检索（Scopus 未在初始查询中）。

坏输入示例（`assets/bad_case.json`）实跑：1 条非法查询被跳过并记入错误，6 条告警（非法 DOI、未知状态、未知字段、时间窗反转、命中非列表等），其余结构正常计算并可通过 `verify`。回归测试覆盖正常/边界/错误/确定性共 29 项，包括真实接口响应形状（Crossref 列表标题/对象作者/issued、EuropePMC authorString、原始响应信封与分批导入状态）、字典容器、来源归一化、`result` 契约映射与 `verify` 结果一致性，以及 BOM 输入、空参考集（覆盖率输出 `null` 而非 0%）、坏 JSON 与缺失文件的退出码 2 诊断、篡改 `report.json` 后 `verify` 退出码 1、重复运行产物逐字节一致、布尔查询优先级与通配符回放、嵌套别名结构识别等。测试仅使用临时目录，不在 skill 目录产生缓存。

已知限制：不做在线检索与 PDF 全文解析；近似匹配基于标题字符相似度 + 年份 + 姓氏，不做语义嵌入；漏检细分依赖输入中 `indexed_in`、`fields`、时间窗与概念词表的真实性，缺失时宁可输出 `compound_or_unclear` 供人工复核。

作品按 MIT 许可公开。制作记录仅包含本题公开题面、独立工作台操作与合成样例。
