# Search Screening · 文献筛选与智能排序

[作品和示例](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-screening) · [SKILL.md](SKILL.md) · [规则说明](references/rules.md) · [契约与复核](references/contract.md) · [标注与复核指南](references/annotation_guide.md) · [版本与维护](references/changelog.md)

## 好任务

检索结果里常混着几类难处理的记录：同一论文的预印本、正式版和数据库重复导出；缺少摘要或年份的条目；对同一篇文献互相矛盾的筛选意见；以及看起来关键词很多、实则主题或设计不符的噪声。只按标题关键词计数，会把噪声排到前面，把重复导出当成多篇独立证据，还会把冲突意见按多数或平均值悄悄压平。

本题要求对候选文献做全量筛选与智能排序：解析检索记录、规则化纳入/排除标准、去重与版本合并、给出相关性/质量得分与理由、稳定排序并处理并列，最后按输出契约交付可复核结果。这个 Skill 面向 `/input/case.json` 与 `task.md`，把每条记录的处置、证据切片、得分构成和不确定性都落到 `/app/output/result.json`。

## 好作品

在本目录使用 Python 3.10 及以上版本，仅依赖标准库，离线、确定性运行，不访问网络或数据库。首次演示选择一个不存在的输出目录：

```sh
python3 -B scripts/screen.py demo /tmp/ss-demo
python3 -B scripts/screen.py verify assets/demo_case.json /tmp/ss-demo/result.json
```

`demo` 会写出 `result.json`、`verification.json`、`naive_result.json`、`comparison.json` 与 `ablation.json`，并打印指标对照表与消融摘要；`worksheet` 把结果导出为 21 列复核 CSV（列名与 `assets/review_template.csv` 一致，队列 `suggested_keep`/`human_review`/`suggested_exclude`，`human_decision`/`human_notes` 留空）。`verify` 从头重算并核对 19 项不变量：逐条去向/标签/分数/名次/理由规则码、排序次序与层级、名次连续、并列组、`top_k_ids`、摘要计数、证据引文精确切片、契约字段（含嵌套条目字段）、`ranking`/`screened_records` 的 `url` 一致性、`queries`/`limitations`/`data_access` 辅助字段，以及 `sources`/`change_records` 溯源与变更记录。

**换材料时**　先用 `inspect` 看实际输入识别出的候选容器、字段覆盖率、标准来源、时间范围、`top_k`、标注数量、`query_inputs` 与契约要求字段，再 `run` 并检查 `output_contract_check.missing_from_result`。脚本自动识别常见同义键与 OpenAlex 风格字段（`display_name`、`abstract_inverted_index`、`authorships`、`primary_location`、`publication_year`、`keywords` 对象列表、`landing_page_url`），自动读取同目录 `task.md`（也可 `--task-md` 指定）补充研究问题、`Include:`/`Exclude:`/`纳入:`/`排除:` 标准行、`Inclusion criteria:`/`Exclusion criteria:` 标题下的项目符号/编号列表与 `eligible if ...`/`excluded if ...` 散文句、top-N 提示；输入中显式给出的研究问题、纳入/排除标准与时间范围优先，对应字段不缺失时不用 `task.md` 追加或覆盖，题面年份区间仅在含时间/出版语义的行上解析（支持 `between X and Y` 与 `2020年` 等写法）；`criteria` 支持字符串、列表、嵌套对象或键值映射，无显式研究问题但提供 `queries` 时用查询文本作为问题来源。命令路径均可省略（默认 `/input/case.json`、`/app/output/result.json`、`/app/work/*`）；`output_contract_check` 同时按顶层别名与嵌套字段别名（如 `rationale`、`record_id`、`relevance_score`、`tier`、`reason_codes`）自动回填，并在 `nested_checks` 报告缺失。纳入与排除条款共享词项时在 `criteria_conflicts` 标记（仅比较纳入条款词项与排除条款，研究问题中的词不触发）并写入 warning/uncertainty/limitations，状态降为 `partial`，逐条判定仍按硬性排除优先。查询容器中仅含 ID 的引用不会生成重复占位记录（无法对应完整记录的引用写 warning 并忽略）；同义组扩展只用于问题/纳入词项，不用于排除条款。输入缺失/非法时 `run` 仍写出 `status="error"` 的诚实结果并返回退出码 2。输入形态、输出字段表、契约别名和回填步骤见 [契约与复核清单](references/contract.md)；阈值、规则码、评分公式、去重与并列策略见 [规则说明](references/rules.md)。所有候选都有去向，不丢记录、不补造内容；未识别到研究问题或纳入标准时按 `P0` 全部保守置为 `pending`，不臆测排除或排序。

**可解释与可复核**　每条保留项都带 `score_components`（相关性 45、证据 15、标准契合 15、元数据 10、来源质量 5、类型适配 5、标注一致性 5）、`coverage`、`matched_terms`（前 8 条命中预览）、带规则码的 `reasons` 和精确回查的 `evidence` 引文（`record_id`、`field`、`start`、`end`、`quote`、`locator`）。结果顶层含 `sources`（逐条输入来源与 `locator`）和 `change_records`（`seq`/`type`/`target`/`detail`：读取输入、标准解释、合并/补全、待定复核、排序、契约别名等）。`ranking`、`top_k_entries`、`pending`、`excluded` 与 `screened_records` 每条都带 `record_id` 与可读的 `rationale`（由带规则码的 `reasons` 拼接），结果顶层另有 `time_range`（`start`/`end`/`sources`）与 `human_review_ids`。待定、冲突、缺失元数据进入 `pending` 与 `handoff`，不混入排序；同一试验注册号的不同报告只在 `linked_reports` 关联，不误合并；带注册号的多篇报告不参与近似重复合并。人工复核可运行 `worksheet` 导出工作表，按 `queue`/`priority` 逐条填写 `human_decision` 与 `human_notes`，流程与裁决协议见 [标注与复核指南](references/annotation_guide.md)。

**最小调用示例**　输入 `assets/minimal_case.json`（自造合成小样例：3 条候选、1 条 DOI 重复导出、1 条动物研究排除，`top_k=2`）：

```sh
python3 -B scripts/screen.py run assets/minimal_case.json /tmp/ss-min.json
python3 -B scripts/screen.py verify assets/minimal_case.json /tmp/ss-min.json
```

`assets/minimal_result_example.json` 是该输入的示例输出（`example_only=true`，示例输出，由脚本离线确定性生成），仅演示输入/调用/输出格式；数据为自造合成样例，不代表真实文献或官方评分。

## 好效果

随附 26 条虚构候选（`assets/demo_case.json`，`assets/demo_gold.json`）与一个只按标题原始关键词计数、不做词干/去重/冲突处理的基线对照。`k=6`，关键论文为 8 篇 `core`。**自造样例，不代表官方评分。**

| 方法 | 决策准确率 | 标签准确率（全部） | 标签准确率（去重后） | top-k 召回 | top-k 精确率 | 重复合并 | 冲突升级 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 标题关键词基线 | 0.4615 | 0.3077 | 0.3478 | 0.2500 | 0.3333 | 0.00 | 0.00 |
| 本 Skill | 1.0000 | 1.0000 | 1.0000 | 0.7500 | 1.0000 | 1.00 | 1.00 |

样例中 26 条输入含 3 条重复/版本导出，合并为 23 条独立记录；保留 12 条（8 `core`、2 `method`、2 `background`），待人工复核 4 条（缺摘要 `P1`、缺年份 `P2`、标注冲突 `P6`），排除 7 条（人群/动物/方案/社论等排除条件 `EX1`、超时间范围 `EX2`、主题不符 `EX3`），1 条冲突意见升级待定，2 条同注册号报告关联不合并。排序前 6 为 `P01`、`D1-PUB`、`R2`、`R1`、`P04`、`P02`。完整仓库中运行 `python -B -m unittest discover -s tests -p test_search_screening_skill.py -v` 可复跑 46 项回归测试，覆盖示例端到端、去重与版本、标注冲突、契约别名与缺口、空输入、畸形记录、中文输入、全标题模式、篡改检测、确定性、CLI 退出码与文件卫生、OpenAlex 风格字段与查询容器、缩写/全称匹配、摘要近似去重、无标准时的 P0 保守行为、`task.md`/`--task-md` 解析、错误输入结果与辅助字段校验，以及查询 ID 引用线索化与 warning、结构化/中英文标准解析、`sources`/`change_records` 溯源与 verify 核对、仅有排除条款仍走 P0、排除条款不做同义扩展、同试验注册号报告只关联不合并、内联标注键收窄、显式字段优先于题面噪声（时间提示语门控、`between … and …`、中文年份、嵌套研究问题优先、冲突词项仅限纳入条款）与最小示例资产一致性。

**消融对照（自造样例，`demo` 输出的 `ablation.json`）**　同一 gold、同一 k 下逐项关闭一个能力后相对完整 Skill 的变化：

| 变体 | 关闭的能力 | 决策准确率 | 重复合并 | 冲突升级 | 待定数 |
| --- | --- | ---: | ---: | ---: | ---: |
| 完整 Skill | — | 1.0000 | 1.00 | 1.00 | 4 |
| `no_fixture_opinions` | 去除输入标注意见 | 0.9615 | 1.00 | 0.00 | 3 |
| `no_deduplication` | 关闭去重合并 | 0.8846 | 0.00 | 1.00 | 4 |
| `no_exclusion_clauses` | 去除排除条款 | 0.8077 | 1.00 | 1.00 | 5 |
| `no_time_range` | 去除时间范围 | 0.9231 | 1.00 | 1.00 | 3 |
| `title_only_stress` | 去除全部摘要（压力测试） | 0.7692 | 1.00 | 1.00 | 3 |

该表只说明各能力在自造样例上各自影响了哪类指标，不是官方评测结果。

新增文档与资源：[标注与复核指南](references/annotation_guide.md)（标签/去向表、规则码速查、边界判定、标注意见裁决协议、工作表流程、gold 构建与指标定义、复核清单与合成演算示例）、[版本记录与维护](references/changelog.md)（版本标识、修订历史、调参与扩展位置、维护流程、许可）、`assets/review_template.csv`（21 列复核工作表模板，与 `worksheet` 输出列一致）。

阈值（如主题覆盖 0.24 / 0.58）与词项规则是启发式，仅在自造样例上校准；样例中的“标注”只是输入 fixture，不是官方答案。真实论文的科学质量、受控词表同义关系和最终取舍仍需人工判断；词法匹配不做语义同义词扩展，中文不做分词而依赖连续汉字二元组，全部候选缺摘要时启用标题模式并压低置信度。没有使用官方固定案例或预写正式答案，也没有据此推断相对平台基础 Agent 的收益。`criteria_conflict` 只是纳入条款与排除条款的词项重叠提示，是否真的矛盾以及工作表里的人工结论仍需复核；`ablation.json` 与全部指标仅基于自造样例。

作品按 MIT 许可公开。制作与自测均使用随附虚构记录和离线工具，不包含私人会话、真实论文数据或凭据；公开路径使用占位符。
