# search-quality — 文献研究质量评价 Skill 提交说明

- slug：`search-quality`
- challenge id：`challenge-bace1c46`
- 题目：文献研究质量评价 / 科研检索：找到文献，也保留筛选依据
- 仓库地址：https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-quality

> 说明：本文所有数字均来自本 Skill 的自测（合成 demo 样例与单元测试）；自造样例，不代表官方评分。

## 好任务

题目的关键不在“多找几篇”，而在让每一步取舍都留下可复核的依据：检索命中的文献要能说清为什么纳入或排除；质量评价要能定位到原文句子；证据不足时要敢于弃权而不是编造。本 Skill 把这条链路拆成可执行、可验证的固定流程：

1. **保留输入完整性**：`result.json` 始终保留 `case_id` 与全部固定字段，并按输入 `output_contract` 把所有契约字段补齐；无法生产的字段显式写 `not_produced` 与原因，不删除、不编造。
2. **筛选有据**：按字段加权的词汇评分、年份范围、排除短语、DOI/标题去重与元数据冲突检测，输出每篇的 `decision`、`reason_codes`、`reason`、`matched_terms`，所有非纳入结论进入 `omissions`。
3. **评价锚定到句**：每个检查点给出 `status`、等级、理由与证据锚点（`block_id`、`page`、`section`、`paragraph`、`char_start`、`char_end`、`quote_sha256`），并汇总到偏倚领域和带规则轨迹（`rule_trace`）的总体等级。
4. **缺证据就弃权**：只有全文才做检查点判断；仅有摘要或元数据的文献统一弃权为 `insufficient_evidence`，摘要线索不会被当作判定依据。
5. **可复核**：独立 `verify` 重新计算等级阈值、逐条回查证据引文是否在原文块中逐字出现，并检查契约字段、统计一致性；篡改任一处都会失败。

## 好作品

- **结构**：`SKILL.md`（YAML frontmatter + 中文流程与命令）；`references/rubric.md`、`references/evidence.md`、`references/contract.md`（评分规则、证据锚定与输出契约）；`scripts/` 下 7 个 Python 3.10+ 标准库模块（`sq_io`、`sq_rules`、`sq_search`、`sq_locate`、`sq_eval`、`sq_verify`、`sq_cli`）；`assets/case_demo.json`（标注虚构的合成样例）；`agents/openai.yaml`、`GITHUB_URL.txt`、`LICENSE.txt`。
- **算法核心**：字段加权词汇检索与去重/排除/冲突筛选 → 研究类型识别 → 检查点 cue 规则匹配与逐句证据定位 → 偏倚领域聚合 → 阈值规则给出总体等级与 `rule_trace` → 独立校验与朴素基线对照。
- **确定性**：无网络、无随机、无时间依赖；排序键固定为（决策组、分数降序、年份降序、doc_id），同一输入重复运行结果逐字节一致。
- **异常处理**：坏 JSON、空文件、非 UTF-8、缺失查询、空候选集、未知研究类型均给出可读错误或显式弃权说明，CLI 以退出码 0/1/2 区分成功、校验失败与输入错误。
- **测试**：`repo/tests/test_search_quality_skill.py` 共 18 个 unittest 用例，覆盖文本解析（BOM/CRLF/页码标记/分句）、规则与证据定位、弃权策略、阈值聚合、筛选去重与冲突、CLI 端到端幂等、篡改检测、错误诊断与朴素基线对照；经 studio python 动作运行结果为 `Ran 18 tests ... OK`。

## 好效果

合成样例 `assets/case_demo.json`（10 条候选文献，含重复记录、超年份、动物实验、仅摘要/仅元数据、预印本与一篇单臂高风险试验）上的自测结果：

| 指标 | 本 Skill | 朴素基线 |
| --- | --- | --- |
| 筛选纳入数 | 7（另有 0 条待人工、3 条排除、1 条重复合并） | 10（不排除、不去重） |
| 筛选精确率 / 召回率 | 1.0 / 1.0 | 0.7 / 1.0 |
| 逐检查点判定数 | 50（全部带证据） | 0 |
| 证据锚点数（全部通过 verify） | 56 | 0 |
| 平均覆盖偏倚领域数 | 4.0 | 0.0 |
| 弃权文献数 | 6 | 0 |
| 总体等级分布 | low 1、some_concerns 2、high 1、insufficient_evidence 6 | 全部 acceptable 10 |
| 与合成金标准总体等级一致 | 7/7 | 0/7 |

- `verify` 返回 `ok: true`，56 条证据逐条回查通过，契约字段映射完整（未识别的 `reviewer_notes` 以 `not_produced` 占位并说明原因）。
- 重复 DOI 冲突（`case-delta` 与 `dup-delta`）被检出并记入 `conflicts`，重复记录进入 `omissions`。
- 演示命令：`python -X utf8 /skills/weekly-skill/scripts/sq_cli.py demo /tmp/sq-demo`；正式运行：`python -X utf8 /skills/weekly-skill/scripts/sq_cli.py run /input/case.json /tmp/sq-out --input-dir /input`。

## 已知限制

- 筛查与检查点匹配均为确定性的词汇/规则匹配，不理解语义改写与跨语言同义表达，需配合人工复核 `borderline_review`。
- 研究类型识别依赖声明字段与标题/摘要线索，线索缺失时退回通用检查点并记入不确定性。
- 仅处理文本或 JSON 输入，不解析 PDF/Word 原文件；无全文的文献一律弃权，可能低估部分可用摘要支持的结论。
- 合成样例仅用于自测，自造样例，不代表官方评分。
