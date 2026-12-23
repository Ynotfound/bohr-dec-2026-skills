# 量表、判定与阈值（sq-rubric/1.0）

本文件与 `scripts/sq_rules.py` 一一对应。所有检查点为可判断条目：每条给出问题、证据线索、风险线索与适用文献类型；脚本只匹配线索并定位原文，不把“未提到”推定为“没做”。

## 1. 文献类型

优先采用输入声明的类型（`study_type` / `design` / `article_type` / `doc_type`），否则按标题(3)、摘要(2)、正文(1)加权的类型线索打分，取最高分；无命中记为 `unclear` 并只跑通用量表。

| 类型 | 判定线索示例 | 特有检查点 |
| --- | --- | --- |
| `rct` | randomized controlled trial、randomly assigned、随机对照 | R1 随机序列、R2 分配隐藏与盲法、R3 意向性治疗 |
| `cohort` | prospective/retrospective cohort、队列研究 | O1 混杂校正、O3 随访与失访 |
| `case_control` | case-control、病例对照 | O1、C1 病例对照选择 |
| `cross_sectional` | cross-sectional、横断面 | O1、X1 代表性与应答率 |
| `systematic_review` | systematic review、meta-analysis、系统评价 | SR1 检索策略、SR2 偏倚风险评价、SR3 合并与异质性 |
| `qualitative` | qualitative、focus group、thematic analysis | Q1 可信度策略 |
| `diagnostic` | diagnostic accuracy、sensitivity and specificity | DG1 参考标准与准确性指标 |
| `other` / `unclear` | commentary、case report、无足够线索 | 仅通用检查点 |

## 2. 维度与通用检查点

四个维度：`design` 研究设计、`sample` 样本与抽样、`measurement` 测量与结局、`analysis_reporting` 统计分析与报告完整性。

| ID | 维度 | 判断问题 | 正向线索示例 | 风险线索示例 |
| --- | --- | --- | --- | --- |
| D1 | design | 研究设计类型是否说明 | randomized、cohort、研究设计 | pilot、uncontrolled、single-arm |
| D2 | design | 是否有对照/比较条件 | control group、usual care、compared with | high:no control group、high:uncontrolled、high:single-arm |
| D3 | design | 随机化/分配隐藏/盲法 | randomized、allocation concealment、blinded | open-label、not blinded、quasi-random |
| S1 | sample | 样本量与分析单位 | n = 240、240 participants、样本量 | pilot、small sample、convenience sample |
| S2 | sample | 抽样框架与纳排标准 | inclusion criteria、consecutive、随机抽样 | convenience sample、volunteer |
| S3 | sample | 缺失数据与失访 | missing data、lost to follow-up、imputation | high:high attrition |
| M1 | measurement | 主要结局与测量工具定义 | primary outcome、defined as、量表 | 无 |
| M2 | measurement | 测量信度、效度、标准化 | validated、reliability、kappa、calibrat | self-reported、unvalidated |
| M3 | measurement | 随访时长（rct/cohort/case_control） | follow-up、随访 | 无 |
| A1 | analysis_reporting | 统计方法 | regression、logistic、mixed model、ITT | 无 |
| A2 | analysis_reporting | 效应量与不确定性 | 95% CI、OR = 0.62、p = 0.001 | 无 |
| A3 | analysis_reporting | 混杂校正（观察性/unclear） | adjusted for、propensity score、校正 | high:unadjusted |
| A4 | analysis_reporting | 局限性、利益冲突、资助、注册、伦理 | limitation、funding、registered、ethic | 无 |
| B1 | analysis_reporting | 预注册/方案与选择性报告 | pre-registered、trial registration | high:outcome switching、selective reporting、not registered |
| B2 | analysis_reporting | 资助来源与利益冲突 | funded by、grant、no competing interest | industry fund、pharmaceutical、re:funded by ... company |

线索写法：普通短语按词匹配（允许空格/连字符互换，拉丁短语不区分大小写，长短语允许词尾变化如 limitation→limitations）；`re:` 前缀表示正则；风险线索前加 `high:` 表示严重风险（直接判 `high_concern`）。

## 3. 状态、等级与偏倚标签

| 条件（有全文） | status | grade |
| --- | --- | --- |
| 仅正向线索 | reported | low_concern |
| 正向 + 普通风险线索 | reported_with_concern | some_concern |
| 正向 + `high:` 风险线索，或仅 `high:` 风险线索 | reported_with_concern / concern_only | high_concern |
| 仅普通风险线索 | concern_only | some_concern |
| 全文可读但无线索 | not_reported | unclear（报告缺口） |
| 仅有摘要/元数据/受限全文 | insufficient_evidence | insufficient（弃权） |

`insufficient_evidence` 的检查点不输出任何证据，避免从摘要或元数据推断正文方法。

偏倚领域按检查点归并（最差等级优先）：`selection` 选择（D2/S2/R1/C1/X1/SR1）、`performance_detection` 实施与检测（D3/R2/M2/DG1）、`attrition` 失访（S3/M3/R3/O3）、`detection_measurement` 测量（M1/M2）、`reporting` 报告（A1-A4/B1/SR3）、`funding` 资助（B2）、`other` 其他（D1/S1/O1/SR2/Q1）。领域标签：`low_concern`→未见迹象，`some_concern`→可能存在，`high_concern`→明确存在，`insufficient`（全为 unclear 或 insufficient）→证据不足。

## 4. 总体等级阈值

输入为所有适用检查点结果与可得性，规则按顺序执行并写入 `overall.rule_trace`：

1. `availability != full_text` → `insufficient_evidence`（弃权）。
2. 无适用检查点 → `insufficient_evidence`。
3. 任一 `high_concern` → `high`。
4. `insufficient / applicable > 0.5` → `insufficient_evidence`。
5. 任一 `some_concern`，或 `not_reported / applicable > 0.3` → `some_concerns`。
6. 其余 → `low`。

`concern_ratio = (3*high + 2*some + not_reported + insufficient) / (3*applicable)` 仅作透明展示，不参与判定。

## 5. 边界与调整

- 线索表是词面启发式：同义表述、被动语态改写、OCR 错误可能漏检，导致 `not_reported`；有全文时应人工复核并把修正写入结果与 `uncertainty`。
- D2 的 `no control group` 等严重负向线索同时含正向短语时，按“正向+高风险”记为 high_concern，而不是误判为合格。
- 预印本通过 venue/标题/摘要线索或 `is_preprint` 识别，只写入不确定性，不单独决定等级。
- A4 把多个报告项合并为一个检查点：只要求至少出现一项，缺项需在复核时展开说明。
- 需新增检查点时，修改 `CHECKPOINTS` 并同步本文件；不要删除已有 ID，以保持跨运行可比。
