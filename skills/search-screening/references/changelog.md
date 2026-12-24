# 版本记录与维护指南

本文件记录 `search-screening` 的公开修订历史，并说明在保持确定性、离线与可复核前提下的维护方法。所有阈值与规则均为启发式自测配置，不代表官方评分标准。

## 1. 版本标识

| 位置 | 字段 | 当前值 |
| --- | --- | --- |
| `scripts/ss_core.py` | `VERSION` | `1.0.0` |
| `references/rules.md` | 规则集 | `ruleset 1.0.0` |
| 结果 JSON | `schema_version` / `skill_version` | `1.0` / `1.0.0` |

修改判定规则、阈值或输出字段语义时请同步更新 `VERSION`、`references/rules.md` 与本文件；`verify` 用同一套代码独立重算，改动规则后必须重新生成示例资产并复跑全部测试。

## 2. 修订历史

- **初始版本**：核心流水线（输入归一化、词项与覆盖度、判定与评分、去重与版本合并、标注冲突升级、排序与并列）、CLI `inspect`/`run`/`verify`/`demo`/`evaluate`、虚构样例 `assets/demo_case.json` 与 `assets/demo_gold.json`、规则与契约文档、单元测试。
- **v2**：补充 OpenAlex 风格字段别名与查询容器解析；同步 `task.md` 中的标准行；支持缩写与全称双向匹配；改进近似重复合并；输入错误/空输入写出诚实的 `error`/`empty` 结果。
- **v3**：修复回归——查询容器中仅含 ID 的引用不再生成占位记录、仅有排除条款时仍走 `P0`、排除条款不做同义扩展、同试验注册号报告只关联不合并；新增 `sources` 与 `change_records`、证据 `locator`、`verify` 第 19 项、输出契约别名与最小示例资产。
- **v4**：`task.md` 的列表式/散文式标准解析；纳入与排除条款共享词项的 `criteria_conflict` 提示；逐条 `record_id` 与 `rationale`；顶层 `time_range` 与 `human_review_ids`；契约嵌套字段别名自动回填（`ranking[]`、`screened_records[]` 等）；CLI 缺省路径与 `worksheet` 子命令；`demo` 增加 `ablation.json` 消融对照；新增 `references/annotation_guide.md`、`assets/review_template.csv` 与本文件。
- **v5（当前）**：修复题面补充边界——显式研究问题（含嵌套容器）、纳入/排除标准与时间范围优先，`task.md` 仅在对应字段缺失时回退；题面年份区间只在含时间/出版语义的行上解析，支持 `between X and Y` 与 `2020年` 等写法；`criteria_conflicts` 仅比较纳入条款词项与排除条款（研究问题中的词不触发）；合并副本 `rationale` 以 `[M1]` 标注代表记录；同步最小示例与回归测试（46 项）。

## 3. 调参位置（`scripts/ss_core.py`）

- 覆盖度阈值：`screen_unique` 中的 `core_min` / `off_min` / `design_min` / `pop_min`（正常 0.58 / 0.24 / 0.30 / 0.34；标题模式 0.35 / 0.14 / 0.18 / 0.20）。
- 字段权重：`FIELD_FACTORS`（摘要 1.0、关键词 0.9、标题 0.6）与 `FIELD_PRIORITY`。
- 评分：`score` 计算处各分项上限（相关性 45、证据 15、标准契合 15、元数据 10、来源质量 5、类型适配 5、标注一致性 5）；`criteria_fit` 的缺年份 −4 等扣分。
- 词项：`STOP_WORDS`、`CJK_STOP`、`EXCLUSION_GENERIC`、`NEGATION_CUES`；同义扩展集中在 `_EQUIV_WORDS`（按组添加等义词，构建 `EQUIV_STEMS`），只会作用于研究问题与纳入条款，不作用于排除条款；缩写别名由输入中同现的 3–4 词全称短语自动生成，没有静态医学缩写表。
- 去重：`build_dedup_groups` 中的 DOI/规范化标题/Jaccard 条件（0.92、0.85、0.90）与 `choose_representative` 的代表优先顺序。
- 改动任何阈值后：运行 `demo` 观察 `comparison.json` 与 `ablation.json`；若 `result.json` 摘要或 `top_k_ids` 变化，需同步更新 `assets/minimal_result_example.json`、`SUBMISSION.md` 中的表格与测试断言。

## 4. 扩展识别与交付

- 输入同义键：`FIELD_SYNONYMS`、`CANDIDATE_CONTAINER_KEYS`、`QUESTION_KEYS`、`INCLUDE_KEYS`、`EXCLUDE_KEYS`、`TIME_KEYS`、`TOP_K_KEYS`、`ANNOTATION_LIST_KEYS`、`INLINE_ANNOTATION_KEYS`、`QUERY_CONTAINER_KEYS`。新增键时加到对应列表即可，同时补一条单元测试。
- 输出契约别名：顶层 `CONTRACT_ALIASES`（契约字段名 → 结果中已有字段）；嵌套 `NESTED_FIELD_ALIASES`（如 `relevance_score` → `score`、`rationale` → `@rationale` 由 `reasons` 拼接、`reason_codes` → `@reason_codes`）。新增别名只需登记映射；`@` 前缀表示由已有字段派生的值。
- 复核工作表：`scripts/screen.py` 的 `WORKSHEET_COLUMNS` 必须与 `assets/review_template.csv` 表头一致；增删列时两处同步并更新测试。
- 消融对照：`ABLATION_METRICS` 决定 `ablation.json` 跟踪的 12 项指标；`run_ablation` 中的变体（去标注、去去重、去排除条款、去时间范围、仅标题压力测试）只用于合成样例自测，不改变主流程。
- 标签与去向：`LABELS`、`DECISIONS`、`LABEL_DECISION`、`DECISION_LABEL`、`TIER` 在 `ss_core.py` 顶部；改动需同步规则文档、`ss_verify.py` 校验与测试。

## 5. 维护流程

1. 本地修改脚本后运行 `python3 -B -m unittest tests.test_search_screening_skill -q`，确保示例端到端、篡改检测、确定性与错误处理测试全部通过。
2. 重新运行 `python3 -B scripts/screen.py demo /tmp/ss-demo`，核对 `verification.json` 19 项全部通过，并比较 `comparison.json` 与 `ablation.json` 的指标变化。
3. 用最小样例重新生成 `assets/minimal_result_example.json`（须保留 `example_only=true` 与含“示例”字样的 `example_notice`，且去掉这两个键后与 `run_pipeline(minimal_case)` 输出完全相等）。
4. 同步 `SKILL.md`、`SUBMISSION.md`、`references/rules.md`、`references/contract.md` 与本文件，确保文档描述与实际行为一致。
5. 公开文件只包含虚构/合成数据与占位路径，不写入本机绝对路径、邮箱、令牌或私有目录信息。

## 6. 反馈与许可

- 问题与建议：见 `GITHUB_URL.txt` 指向的仓库目录，提交 issue 时请附最小复现输入（虚构数据即可）与 `verification.json`。
- 许可：MIT，见 `LICENSE.txt`。
- 运行时不需要联网、数据库或凭据；任何需要在线检索或真实文献数据的需求不在本 Skill 范围内。
