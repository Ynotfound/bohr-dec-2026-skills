# Review Arguments · 论文论证与跨章节一致性审查

## 好任务

论文审查里最难查的不是错别字和格式，而是主张与证据之间的断裂：摘要说“证明因果”，方法却只是横断面问卷；引言承诺分析两个问题，结果只交付一个；摘要写 37%，结果章节找不到这个数；转述句挂了引用，但文献并不支持那句话。通读式审查容易退化成摘要复述，问题只定位到章节，严重度一律标“中”，建议写成“建议补充论证”。

这个 Skill 把论证审查做成可复跑、可逐句核对的流程：抽取作者主张并区分引用他人观点、假设/反事实与对照组；按设计、引用文本与跨章节字面逐条比对；每条问题给出原文逐字摘录、字符偏移、类型、可解释的严重度和落到具体句子的修改建议；确认不了的条目标待复核，不编造结论。它面向“发现问题，也给出证据”的评审交付。

## 好作品

仅依赖 Python 3.10+ 标准库，离线、确定性、稳定排序，输出 UTF-8 无 BOM。在 Skill 目录内运行：

```sh
python -B scripts/review_arguments.py demo /tmp/ra-demo
python -B scripts/review_arguments.py inspect /input/case.json
python -B scripts/review_arguments.py run /input/case.json --out /app/work/ra
python -B scripts/review_arguments.py verify /input/case.json /app/output/result.json
```

**流程**　`scripts/ra_core.py` 切分章节与句子并保留字符偏移，先判定保护句（hypothesis / counterfactual / control / cited_claim / limitation），避免把有意设置的假设、对照组和转述当成自相矛盾。`scripts/ra_rules.py` 执行 10 条确定性规则：R1 相关设计上的因果/绝对化结论，R2 转述与所给引用文本的支持检查（无引用文本时降级待复核），R3 引言/摘要承诺未在 Methods/Results 交付，R4 跨章节样本量冲突，R5 摘要/结论与结果方向相反，R6 相关性讨论中的无限定因果动词，R7 缺比较对象的比较级，R8 显著表述缺统计量（只查报告完整性，不重算），R9 无局限披露，R10 摘要数值在结果正文缺失（待复核）。每条 finding 带 `rule`、`type`、`category`、`severity`、`severity_basis`、`location`（章节、句序、段落、字符偏移）、逐字 `quote`、`basis` 与 `suggestion`。

**契约与自检**　`result.json` 保留输入 `case_id` 与 `output_contract` 全部字段（常见别名映射到 findings/status/evidence/report 等；未知字段置 `null` 并写入 `uncertainties`），包含 `status`（pass/issues/partial/incomplete）、`summary`、`claims`、`guards`、`evidence`、`needs_review`、`unchecked`、`uncertainties`、`verification`。`verify` 重算并核对 `case_id`、契约字段、摘录逐字出现且偏移一致、编号连续、严重度合法、建议非泛化短语、计数与状态自洽；退出码 0/1/2 分别表示通过、校验失败、输入错误。坏 JSON、空文件、非 UTF-8、缺正文、缺章节、缺引用、超长截断均输出可读诊断并按 `incomplete`/`partial` 诚实降级。

**边界**　不负责润色、查重、参考文献格式和原始数据重分析；规则是文本启发式，科学正确性与表格数值需人工按 `needs_review` 复核。

## 好效果

随附两份完全虚构的合成样例（`assets/sample_case.json` 与 `assets/sample_edge.json`，含 12 条人工标注的问题），用同一条 `demo` 命令同时运行本方法与朴素基线。基线模拟常见做法：对摘要、引言、讨论、结论的每个句子都报“medium”，只给章节名，建议统一写“建议补充论证，加强逻辑”。

| 方法 | 报出条数 | 精确率 | 召回率 | 句级定位率 | 可执行建议率 | 严重度一致率 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 朴素基线 | 13 | 0.7692 (10/13) | 0.8333 (10/12) | 0.0000 | 0.0000 | 0.0000 |
| 本 Skill | 12 | 1.0000 (12/12) | 1.0000 (12/12) | 1.0000 | 1.0000 | 1.0000 |

本方法在 `sample_case` 报出 12 条：4 critical、3 major、3 minor、2 needs_review；4 条保护句（假设、3 条引用转述）未误报，其中引用 [1] 的转述因所给引用文本共享 5 个实词被判为有支撑，引用 [3] 无关键词重叠报 major，引用 [4] 缺引用条目记待复核，摘要 37% 在结果正文缺席记待复核。`sample_edge`（随机对照、对照组、假设句与弱化讨论）报出 0 条、状态 `pass`，证明保护机制不会把对照与假设当缺陷。`verify` 对 12 条 finding 的摘录与偏移全部校验通过；篡改摘录、删改契约字段、伪造成严重度或通用建议都会被 `verify` 拒绝（退出码 1）。两次独立运行产出的 `result.json` 与 `report.md` 逐字节一致。

回归测试位于仓库 `tests/test_review_arguments_skill.py`，26 项 unittest 覆盖 frontmatter 与必需文件、样例规则与标注对齐、保护句、契约字段保留、verify 篡改进出、坏输入与不完整体降级、中英文稿件、字段别名、materials 目录、缺引用待复核、方向冲突合成例、CLI 退出码与两次运行字节一致、demo 对照产物。

以上数字全部来自随附自造样例的自测，**自造样例，不代表官方评分**；未使用官方固定案例，未预写正式答案，也不对平台相对基础 Agent 的收益作任何推断。
