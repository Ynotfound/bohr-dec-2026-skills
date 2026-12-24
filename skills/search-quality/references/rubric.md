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
| D3 | design | 随机化/分配隐藏/盲法 | randomized、allocation concealment、blinded | open-label、not blinded、not randomized、quasi-random |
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

线索写法：普通短语按词匹配（允许空格/连字符互换，拉丁短语不区分大小写，长短语允许词尾变化如 limitation→limitations）；`re:` 前缀表示正则；风险线索前加 `high:` 表示严重风险（直接判 `high_concern`）。命中后先做否定语境检查：同一分句内被前置否定词（no/not/without/never/none/neither/nor/lacks 或中文 无/未/不/非/缺乏 等，最多回看 4 个英文词或 3 个汉字）或后置 `was not used/performed/reported` 等否定的线索不计命中；`no conflict of interest` / `no competing interest` 视为正向披露白名单。含否定词的风险线索（`high:no control group`、`not blinded`、`not randomized`）按完整短语整体命中，不受屏蔽影响。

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

偏倚领域按检查点归并（最差等级优先）：`selection` 选择（D2/S2/R1/C1/X1/SR1）、`performance_detection` 实施与检测（D3/R2/M2/DG1）、`attrition` 失访（S3/M3/R3/O3）、`detection_measurement` 测量（M1/M2）、`reporting` 报告（A1-A4/B1/SR3）、`funding` 资助（B2）、`other` 其他（D1/S1/O1/SR2/Q1）。领域标签：`low_concern`→未见迹象，`some_concern`→可能存在，`high_concern`→明确存在，`insufficient`（全为 unclear 或 insufficient）→证据不足。每个领域除 `domain`、`label_zh`、`level`、`label`、`checkpoint_ids` 外，还给出 `worst_checkpoint_id`、`worst_status`、`worst_grade`、`finding`（最差检查点的中文摘要）、`evidence_quotes`（最差检查点引句，最多 2 条）与 `checkpoint_details`（逐检查点 `id`/`grade`/`status`/`question`/`rationale`/`evidence_quotes`），便于人工复核领域结论依据。

## 4. 总体等级阈值

输入为所有适用检查点结果与可得性，规则按顺序执行并写入 `overall.rule_trace`（`overall` 同时含 `counts`、`dimension_counts`、`concern_ratio`、`abstained`）：

1. `availability != full_text` → `insufficient_evidence`（弃权）。
2. 无适用检查点 → `insufficient_evidence`。
3. 任一 `high_concern` → `high`。
4. `insufficient / applicable > 0.5` → `insufficient_evidence`。
5. 任一 `some_concern`，或 `not_reported / applicable > 0.3` → `some_concerns`。
6. 其余 → `low`。

`concern_ratio = (3*high + 2*some + not_reported + insufficient) / (3*applicable)` 仅作透明展示，不参与判定。`overall.dimension_counts` 按维度给出与 `counts` 同构的计数（`applicable`、`low_concern`、`some_concern`、`high_concern`、`not_reported`、`insufficient`），用于定位薄弱维度。

## 4.1 评价维度汇总（`appraisal_dimensions`）

`sq_eval._appraisal_dimensions` 把逐检查点结果映射为四类可读维度，每篇文献的检查点结果与顶层 `appraisal_dimensions` 各带一份（顶层形如 `[{doc_id, dimensions:[...]}]`；每维含 `id`、`label_zh`、`level`、`level_label`、`checkpoint_ids`、`grade_counts`、`evidence_quotes`、`summary`）：

| 维度 id | 中文 | 来源 | level 规则 |
| --- | --- | --- | --- |
| `research_design` | 研究设计与样本 | `design` + `sample` 检查点 | 非全文→`insufficient_evidence`；含 high→`high_concern`；含 some→`some_concern`；含 low→`low_concern`；否则 `not_reported`；无检查点→`not_assessed` |
| `measurement_and_analysis` | 测量、统计分析与报告完整性 | `measurement` + `analysis_reporting` 检查点 | 同上 |
| `bias_risk` | 偏倚风险 | `bias_domains` 各领域最差等级 | 非全文→`insufficient_evidence`；按 high/some/low 取最差 |
| `evidence_sufficiency` | 证据充分性 | `overall.counts` 与可得性 | 非全文或总体弃权→`insufficient_evidence`；已判定检查点 ≥ 适用检查点一半→`sufficient`；否则 `limited` |

## 4.2 人工复核队列（`review_queue`）

`sq_eval.build_review_queue` 将需要人工处理的条目汇总为队列，按优先级（high→medium→low）、`doc_id`、`reason_code` 排序并依次编号 `H0001` 起：

| reason_code | priority | 触发条件 |
| --- | --- | --- |
| `borderline_review` | high | 筛选决策为待人工复核 |
| `high_concern` | high | 总体等级 `high`（需人工全文评价，不单靠自动等级） |
| `some_concern` | medium | 总体等级 `some_concerns` |
| `abstained_insufficient_evidence` | medium | 总体等级 `insufficient_evidence`（需取得全文） |
| `conflict:*` | medium | 元数据冲突，`doc_id` 为逗号分隔的冲突记录 |
| `not_reported_checkpoints` | low | 已判定但存在未报告检查点（确认确未报告还是供应文本缺失） |
| `missing_metadata` | low | 纳入文献缺少元数据字段 |
| `duplicate_merged` | low | 重复记录被合并且进入排除，确认保留者信息更全 |

每条含 `queue_id`、`doc_id`、`reason_code`、`priority`、`detail`、`suggested_action`。

## 5. 边界与调整

- 线索表是词面启发式：同义表述、被动语态改写、OCR 错误可能漏检，导致 `not_reported`；有全文时应人工复核并把修正写入结果与 `uncertainty`。
- D2 的 `no control group` 等严重负向线索同时含正向短语时，按“正向+高风险”记为 high_concern，而不是误判为合格。
- 预印本通过 venue/标题/摘要线索或 `is_preprint` 识别，只写入不确定性，不单独决定等级。
- A4 把多个报告项合并为一个检查点：只要求至少出现一项，缺项需在复核时展开说明。
- 输入量表优先于内置量表：输入顶层/嵌套/伴随文件（`rubric`/`quality_rubric`/`checklist`/`own16` 等键或文件名，`.json` 对象/数组或编号列表 `.md`/`.txt`）会被规范化为检查点条目并记 `rubric_loaded_from_companion_file:<文件名>`，缺少 `cues`/`risk_cues` 时按条目文本派生（英文词附词干变体，中文问题经内置双语词表展开英文线索并保留筛选后的中文二元组；显式中文关键词也会扩展对应英文线索）并标 `cue_source: derived`；顶层 `rubric` 概览标明 `source: input` 与 `checkpoint_count`。
- 否定语境：`not randomized`、`not blinded`、`was not used` 等不会计入正向报告，D3/R2 另含 `not randomi` / `not randomly` 风险线索；`no conflict of interest` 等披露句仍判为正向。
- 输入检查点清单支持“维度→条目列表”的字典写法（如 `{"dimensions": {"design": ["问题1", {...}], "sample": [...]}}` 或顶层 `{"design": [...], "sample": [...]}`）：条目展开后自动带上维度，ID 缺省为 `<维度>-01` 起；问题文本键还可用 `prompt`/`statement`/`check`/`indicator`/`criterion_text` 等。
- 需新增检查点时，修改 `CHECKPOINTS` 并同步本文件；不要删除已有 ID，以保持跨运行可比。
