# research-novelty 提交说明

## 好任务

科研选题与创新性评估是立项、开题和基金申请中反复出现的高风险判断：研究者提出一个设想和若干“创新点”，但很难逐条回答——研究问题是否可检验？创新陈述在给定文献范围内是否已被覆盖？相互矛盾的证据是否被看见？可行性前提是有材料依据还是隐含假设？

这道题值得做，因为它要求把“新颖性”从口号变成可核查、有边界、可复核的判断：每条结论必须回链到来源与定位，引文需逐字核对，证据冲突要保留双方，证据不足时要明说不能确定，而不是编造“首创”结论或补造数据。这对科研写作、评审辅助和选题决策都有直接价值。

## 好作品

本作品是一个离线、确定性、仅依赖 Python 3.10+ 标准库的技能，安装于 `/skills/weekly-skill`，通过 `scripts/novelty.py` 提供 `inspect` / `run` / `verify` / `validate-result` / `demo` 五个子命令。

**怎么用**

```bash
python -B scripts/novelty.py inspect /input/case.json
python -B scripts/novelty.py run /input/case.json /app/work/out
python -B scripts/novelty.py verify /input/case.json /app/work/out
cp /app/work/out/result.json /app/output/result.json
python -B scripts/novelty.py validate-result /app/output/result.json /input/case.json
```

**关键流程**

1. 规范化与字段映射诊断：容忍常见字段别名与列表/对象两种写法，记录 `mapping` 与输入问题码，不静默丢数据。
2. 来源筛选：依据 `scope` 纳排关键词与来源显式处置给出 `included` / `excluded` / `unclear` / `unclassified`；排除与待定来源保留在矩阵中但不进入覆盖打分。
3. 证据矩阵与引文核对：来源段落、创新陈述引用、前提引用统一编号；引文按空白归一化逐字核对，给出 `verified` / `mismatch` / `unknown_source` 等状态与定位。
4. 研究问题拆解：拆为研究对象、关键变量/指标、比较基线、预期结论、可证伪条件五项，区分显式/线索/缺失；缺失项在改写模板中以【待补充】标出，不编造内容。
5. 创新陈述覆盖判断：按线索与声明归类为方法/数据/场景迁移/结论修正；使用中文字符二元组 + 拉丁词的 IDF 余弦相似度（整段 0.5 + 最相近句子/标题片段 0.5），阈值 0.55/0.32；部分重合但有已核实引文回链到近似来源时按覆盖处理；低于阈值仅判 `not_found_in_scope` 并强制附“仅限给定证据范围，不等于全球首创”。
6. 冲突证据登记：同字段方向相反的记录成组保留，不投票、不平均；相关陈述标 `contested`。
7. 可行性前提审计：逐条核对显式状态、假设线索与引文核实；引文不匹配或缺失时降级为 `unverified` / `unsupported`，给出条件与阻碍项。
8. 输出与自查：按输入 `output_contract` 保留全部字段和 `case_id`，别名补齐并输出 `contract_check`；`verify` 从输入重算 17 项检查并据此返回退出码。

**输入输出**

- 输入：`/input/case.json`（来源、证据记录、研究设想、创新陈述、前提、检索范围、输出契约）与 `/input/task.md`；字段别名由规范化层处理，`/app/work` 为工作目录。
- 输出：`/app/output/result.json`，包含 `case_id`、`status`、`research_question`、`comparison_matrix`、`evidence_matrix`、`novelty_assessment`、`conflicts`、`feasibility`、`uncertainties`、`summary` 及输入契约要求的其他字段，附带 `issues`、`change_log`、`limitations`、`contract_check`、`verification`。

**适用条件与限制**

- 只对给定证据范围内材料负责：`not_found_in_scope` 不是全球首创证明，`supported_by_material` 不是现实可行性证明。
- 相似度为词面统计而非语义理解，同义改写、跨语言与极短文本可能漏判；阈值基于合成样例校准，迁移领域需抽检。
- 引文核对为逐字子串匹配（仅空白归一化），转述、翻译、OCR 噪声需标 `verbatim: false` 或修正引文，否则报 `mismatch`。
- 日期范围不参与自动剔除，冲突不做多数裁决；未知输入会导致可读的 `INPUT ERROR:` 诊断与退出码 2。

## 好效果

自测使用技能自带的虚构合成样例 `assets/case_demo.json` / `assets/labels_demo.json`（8 篇虚构来源、10 条证据记录、7 条创新陈述、6 条可行性前提），对比对象是脚本内置的朴素基线（子串匹配判覆盖、问题非空即视为可检验、直接信任输入的前提状态、不核对引文、不登记冲突、不筛除来源）。**自造样例，不代表官方评分。**

| 对照项 | 本技能 | 朴素基线 |
| --- | --- | --- |
| 创新陈述覆盖结论（7 条） | 7/7（100%） | 2/7（28.57%） |
| 无边界地宣称“未见覆盖”的陈述数 | 0 | 7 |
| 研究问题可检验性与缺失要素判断 | 正确（不可检验，缺“可证伪条件”） | 错误（判为可检验且无缺失） |
| 可行性前提状态（6 条） | 6/6（100%） | 5/6（83.33%） |
| 冲突证据召回（1 组） | 1/1（100%） | 0/1（0%） |
| 引文问题召回（3 处不匹配/未知来源） | 3/3（100%） | 0/3（0%） |
| 来源筛选（8 篇） | 8/8（100%） | 6/8（75%） |

- `demo` 演示输出 `verify` 17 项检查全部通过（`verification.ok=true`）；`contract_check.missing=[]`。
- `tests/test_research_novelty_skill.py` 共 21 个测试（覆盖文本规则、规范化别名、契约字段与别名补齐、覆盖判断、冲突保留双方、前提降级、引文与未知来源、筛选处置、问题可检验性、空来源边界、verify 防篡改、确定性字节一致、CLI 错误诊断、朴素基线对照等），在 Python 3.10+ 标准库环境运行全部通过。
- 同一输入重复运行 `result.json`、`analysis.json`、`verification.json`、`comparison.json`、`report.md` 字节一致，输出为 UTF-8 无 BOM。
- 演示命令：`python -B /skills/weekly-skill/scripts/novelty.py demo /app/work/demo`（示例输出见 `assets/example_result.json`，为虚构合成样例运行结果，非官方固定案例答案）。

官方固定案例与评分由平台运行，本提交未包含任何预生成正式答案；材料缺失、无法判断与运行失败分别通过 `status=insufficient_evidence`、`cannot_determine` 与退出码 2/3 区分。
