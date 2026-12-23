# research-slr — 系统文献综述可执行流水线

- 赛题：`challenge-51977f9b`「Systematic Literature Reviews（系统文献综述）」
- slug：`research-slr`
- 版本：`skill_version=1.1.0`；纯 Python 标准库、离线、确定性；入口 `scripts/slr.py`。
- 一句话：把病例给出的结构化文献记录（题录、摘要、可选全文、检索式、研究问题、纳入排除线索、输出契约）变成一条可复算、可追溯、可自检的系统文献综述流水线，产出带 PRISMA 计数、质量评价、证据矩阵、冲突与不确定性登记的 `result.json`。

## 好任务

系统文献综述是科研、医学、政策、工程综述中的高频任务，但大模型直接写综述常见四类可检查的错误：漏去重或 PRISMA 数字对不上、筛选没有逐条理由和轮次、结论里的「引用」找不到原文出处、把不确定/冲突证据写成确定结论。

本题输入是结构化案例（`research_question`、`scope`、`records[]` 含标题/作者/年份/摘要/全文片段/语言/类型/DOI 等、可选 `search`、`output_contract`），输出契约明确要求多个命名区块。它适合做成 Skills：规则边界清楚、数量恒等式可验、每条结论都能回指到原文偏移，而且完全可以在离线、纯标准库、确定性条件下实现与自测。

难点也具体：同一文献的 DOI/标题变体去重、纳入排除标准要「可执行」而不是口号、两轮筛选（题摘→全文）与人工覆盖的冲突处理、五维质量评价的缺失与暂定标记、方向性结论冲突、证据空白与不确定性、契约字段名中英文同义映射。

## 好作品

**结构**：`SKILL.md` + `references/`（protocol / screening / appraisal / output_contract 四份规则表）+ `scripts/`（7 个仅用 Python 标准库的模块）+ `assets/`（虚构合成演示输入与期望值）。

**核心设计（规则可执行、证据可定位、结果可复核）**：

1. **协议与标准编译**：PICOC 分解研究问题，scope 字段别名表（中英文），显式纳入/排除条款 + 派生规则（年份→E4、语言→E5、类型→E3、全文可读→E6、主题词→E1；无 topic_terms 且存在未机检条款时由研究问题自动派生 `D-question-topics`→E1，含词形变体匹配），规则算子输出 `True=触发排除`，元数据缺失给 `uncertain` 而非静默排除；不可机判条款保留并标注；标准带内容哈希版本号；支持 `protocol.json` 叠加与 `change_log`；还支持从 `protocol_text` 或长 `search_strategy` 文本扫描年份区间（含 between X and Y）、仅英文/中文、全文必需、仅 RCT/队列等方案表述。
2. **规范化与去重**：中英文别名归一（记录 ID、类型、语言、DOI），DOI 合法格式校验，精确 DOI 优先再按规范化标题 + 年份 + 首作者合并，跨年同名记为疑似重复；每次合并记录 `match_basis`、`merged_fields`、`method_counts` 与 `clusters[].merged_field_provenance`，可追溯被合并记录补全了主记录的哪些字段。来源读取错误（`status/error` 等）会标记 `source_error:<detail>`、`fulltext_unavailable_at_source`，保留 `retrieval_status/retrieval_error` 并登记 `source_unavailable`，缺全文按 E6 处理。
3. **检索可核查**：布尔检索式解析器（字段前缀 TI/AB/KW/FT/TS/TX/ALL、AND/OR/NOT、括号、引号、`*` 通配），输出命中/未命中、词项统计，并检查检索式是否漏掉已纳入研究。
4. **两轮筛选与分歧留痕**：题目摘要轮 → 全文轮；决定含 `reason_code`、理由、规则 ID、证据定位器、复核者来源；优先级 `agent_override > case_provided > rule_engine`；无理由的排除覆盖被拒绝并记录 `override_issues`；规则与自带决定不一致时写入分歧记录并登记 `screening_disagreement`；不确定记录不进入下一轮并登记 `screening_uncertain`；输出 `reason_catalog` 与 `excluded_reason_ids` 使每个排除/存疑记录都有理由代码与明细。
5. **PRISMA 恒等式与流程框**：`identified = duplicates_removed + screened`、`screened = ta_excluded + ta_uncertain + fulltext_assessed`、`fulltext_assessed = ft_excluded + ft_uncertain + included`，并逐项对齐去重与两轮决定明细；新增 10 个 `flow` 框（带 `n`、记录 `ids`、`by_reason`）、`excluded_ids`、`excluded_reason_ids`、`fulltext_missing_ids`、`duplicate_ids`，由第 14 项自检 `prisma_flow_consistent` 复算。
6. **SLR-Lite 质量评价**：五维（问题清晰、设计报告、样本情境、分析报告、局限偏倚）各 0–2 分，依据文本优先全文≥60 字符、再摘要≥40、再标题；否定守卫（如「No limitations were reported」不算披露）；非全文依据标 `provisional` 且 `high` 封顶为 `moderate`；等级权重 high 1.0 / moderate 0.75 / low 0.5 / not_assessable 0.0。
7. **数据提取与逐字定位**：11 个字段提取，定位器 `field#sN[:Lline][start:end]`，切片必须与原文逐字一致；提供证据矩阵与缺失字段清单。
8. **冲突、综合、空白与不确定性**：方向分类（null > mixed > positive/negative > unclear，含中文线索）→ `directional_conflict` / `mixed_including_null`；主张分 `material_fact` / `inference` / `uncertain` 并带支撑记录与置信度；空白（无纳入、年份、语言、方面、提取、冲突、筛选不确定）与 16 类不确定性登记（含 `source_unavailable`、`screening_disagreement`、`screening_uncertain`），均声明「仅限所给语料」。
9. **自检与契约**：14 项 `verify_result` 检查（PRISMA 恒等式与重算、PRISMA flow 框、轮次覆盖、去重账目、质量总分、逐字引用、契约字段等）；契约解析支持字符串/列表/字典（`properties`+`required`、`required_sections`/`fields`/`keys`/`outputs` 等列表键），按直接名/规范化名/中英同义词表/点号路径/关键词模糊别名/输入案例同名字段解析并回写顶层，未解析必需字段仍显式置 `null` → `status=partial`；坏输入给出 `failed` 结果（含完整顶层骨架）与可读诊断而非崩溃。
10. **分层覆盖与可复核**：支持 `/app/work/overrides.json`（含质量维度覆盖与带证据引用）与 `/app/work/protocol.json` 自动加载；CLI 同时支持位置参数与 `--case/--input`、`--output/--out/-o`、`--task-text`（文本或路径），并强制 UTF-8 输出；`--work` 写出 10 个中间文件；`verify` 可独立重跑；同一输入结果确定。
11. **可直接引用的综述产物**：除默认栏目外输出 `executive_summary`（中英双语确定性摘要）、`constraints`（K01… 约束登记：年份/语言/全文/离线检索/来源不可用/冲突等）与 `bounded_proposal`（仅基于所给语料的下一步方案、未主张项与审批门）；Markdown 报告同步含 `0. Executive summary`、`7. Bounded proposal and constraints`、`8. Self-verification`。

## 好效果

以下数字全部来自实际自测；输入 `assets/demo_case.json` 是手写虚构记录（`SYNTHETIC DEMO`，17 条，含 DOI/标题变体重复、缺失年份、PDF 文本层错误、案例自带排除决定与规则分歧），**自造样例，不代表官方评分**。

| 指标 | 本方法 | 朴素基线（标题含主题词即纳入） |
| --- | --- | --- |
| 纳入精确率 / 召回率 / F1 | 1.00 / 1.00 / 1.00（TP=4，FP=0，FN=0） | 0.23 / 0.75 / 0.35（TP=3，FP=10，FN=1） |
| 去除重复 | 3（与期望一致） | 0 |
| 排除/不确定理由正确 | 9/9 | 0/9（无理由） |
| 质量等级正确 | 4/4 | 0/4 |
| 方向判定正确 | 4/4 | 0/4 |
| 冲突识别 | 2（与期望一致） | 0 |
| 研究空白识别 | 6（与期望一致） | 0 |
| 不确定性类型与期望一致 | 是 | 否 |
| 逐字核验通过的引用数 | 33 | 0 |
| PRISMA 恒等式一致 | 是 | 否 |
| PRISMA flow 框（带记录 ID） | 10 | 0 |
| 下一步方案步骤 / 约束登记 | 9 / 12 | 0 / 0 |
| 自检通过项 | 14/14，`status=ok` | 未运行 |

- `slr.py demo` 输出 `PASS`（退出码 0），方法纳入 P/R/F1=1.00 且 10 个 PRISMA flow 框与计数一致；`run --work` 生成 10 个中间文件；带 overrides 的手工复核运行：合法纳入覆盖被接受、无理由的排除覆盖被拒绝并登记 `override_issue`，纳入 ID 与 PRISMA flow 同步更新，37 条引用全部逐字核验通过，自检 14/14。带空格/中文路径的 `--case/--output` 与内联 `--task-text` 调用也已通过测试。
- 坏输入（非法 JSON）返回 `status=failed`、退出码 2，仍保留全部顶层区块并在 `uncertainty` 登记 `pipeline_failed`；篡改结果后 `verify` 退出码 1 并指出失败检查项。
- 单元测试 `repo/tests/test_research_slr_skill.py` 共 36 个用例，自测命令 `python -B -X utf8 -m unittest discover -s tests -p "test_research_slr_skill.py" -v`：`Ran 36 tests in 4.9s / OK`（退出码 0），覆盖原有 24 项及新增 12 项：PRISMA flow 框与篡改检测、去重合并溯源与字段补全、来源读取错误/全文本缺失与不确定性、契约字典（`required_sections`/`properties`）与模糊别名/输入字段回退、prose 方案文本扫描、`D-question-topics` 派生规则、demo 新指标与 inspect 检索错误计数、CLI 选项形式/中文空格路径/内联 `--task-text`、缺失元数据不编造、仅错误记录语料、overrides 后 flow 一致性。

**演示命令**：

```bash
# 本地仓库内
python -B -X utf8 skills/research-slr/scripts/slr.py demo /tmp/slr_demo
# 运行环境内
python -B /skills/weekly-skill/scripts/slr.py demo /tmp/slr_demo
# 正式运行
python -B /skills/weekly-skill/scripts/slr.py run /input/case.json --output /app/output/result.json --work /app/work
```

**已知限制**：

- 质量评价与字段提取是基于线索词和句子的启发式，不是语义理解；语言以中英文为主，其他语言只做基础规范化。
- 方向冲突按整体结论与 `overall_finding` 粗粒度分组，不细分到每个结局指标。
- 规则引擎只能检查元数据可判条款；依赖全文内容的条款保留为 `not_machine_checkable` 并进入不确定性登记。
- 全文文本由案例提供，不抓取网络、不解析 PDF；来源读取错误按 `E6`/`source_unavailable` 记录，不解析或猜测缺失全文；prose 方案只解析常见中英文限制表述，复杂规则须结构化给出；结论与空白只针对所给记录集合，不代表真实世界文献全貌。
- 契约字段只能映射到已实现的区块；声明了未知字段时给出 `unresolved_fields` 并降级为 `partial`，不会编造内容。
