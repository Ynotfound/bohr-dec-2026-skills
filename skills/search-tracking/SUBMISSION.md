# search-tracking 提交说明

- slug：`search-tracking`
- challenge id：`challenge-1e85736f`
- 题目：最新文献发现与追踪
- 代码仓库：<https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/search-tracking>
- 许可：MIT（见 `LICENSE.txt`）

## 好任务

这道题要求把“按订阅主题持续追踪最新文献”做成可执行、可复核的增量流程：多来源记录先规范化去重（DOI、arXiv、PMID/PMCID、标题+首作者等桥接键），再按半开时间窗与订阅时区判断归属；同一作品的预印本、正式版、修订版要合并成版本链，撤稿/更正/关注通知要回指原作品并给出正确优先级；重复、仅元数据变化、命中排除词、超过去重上限等情况要抑制或顺延而不是静默丢弃。题面还给出明确的输出契约（`result.json` 保留全部字段与 `case_id`）、来源失败与补回、快照续跑、预算约束（64 次请求 / 900 秒 / 16384 tokens），以及“不编造、不声称实时覆盖”的诚实性要求。任务边界清晰、结果可确定性复算，既考领域规则理解，也考工程可靠性与可解释性。

## 好作品

本目录给出一个纯 Python 3.10+ 标准库、离线确定性、无第三方依赖的 Skill：

- `SKILL.md`：适用条件、阅读材料、命令步骤、处理流程、输出契约、自查与基线对照、异常处置表、限制。
- `references/rules.md`：抽取（含轮次来源载荷容器、HTML/JATS XML 标记记录与保守下钻）、规范化（含 Crossref/EuropePMC/出版商来源映射、引用条目提取）、日期与时区（含 Crossref `date-time`/`timestamp` epoch）、版本标签、去重键、版本指纹与变更类型、提醒优先级与抑制原因（含订阅暂停）、窗口边界与轮次导入时间定锚（含顶层 `windows` 多窗口单次归属、嵌套 `import_state`/`period`）、摘要上限与顺延、状态结构与不确定项、交付字段派生、查询/引用图/来源覆盖/质量自查规则与契约模糊匹配。
- `references/contract.md`：输入适配表（含轮次/增量导入状态字典、嵌套包装、载荷容器、标记文件与相对 JSON/JSONL/XML/HTML 文件引用）、`--config` 覆盖层（含 `paused`）、CLI 表（含 `--result` 紧凑 JSON 与 `inspect` 警告）、输出文件与字段清单（含 `queries`/`reference_graph`/`source_coverage`/`quality`、交付字段与 `contract` 补齐报告）、处置枚举（含 `suppressed_subscription_paused`）、最小虚构示例、错误信息速查。
- `scripts/track_io.py`（解析、规范化、时区、日期/epoch（秒/毫秒/微秒）、作者、HTML/JATS XML 标记提取、序列化）、`scripts/track_core.py`（记录抽取、来源载荷容器与引用条目提取、规范化、聚类、版本链合并）、`scripts/track_run.py`（窗口、嵌套导入状态与轮次配置、查询收集、决策、摘要、台账、候选/证据/遗漏/限制、引用图、来源覆盖、质量自查与契约补齐、快照状态、不变式自查、重放）、`scripts/track_naive.py`（朴素基线 + 基于事件的评测）、`scripts/tracking.py`（`inspect`/`run`/`verify`/`replay`/`baseline`/`evaluate`/`demo`）。
- `assets/demo_case.json` 与 `assets/demo_truth.json`：完全自造的虚构样例（DOI 前缀 `10.5555/fict.*`、占位 PMID、虚构期刊名），文件内明确标注虚构，仅用于自测与演示。
- 工程保障：`run` 输出 `result.json`、`state.json`、`ledger.json`、`reminders.json`、`digests.json`、`summary.json` 与 `files.json`（sha256 清单），`--result` 写出的 `/app/output/result.json` 为紧凑单行 JSON（不改变输出目录内文件）；`verify` 从输入重算并逐字节比对；`replay` 用最终快照重放最后一轮要求零投递并带 `captured_at`；坏输入给出可读诊断并以退出码 2 结束，`verify --strict` 在 `partial` 时返回 3；支持把上一轮 `state` 或历史快照作为下轮输入续跑；输入声明的 `output_contract`/`required_fields`/`output_fields` 会自动补齐同名字段与常见别名（`new_items` 等→`candidates`，`search_log` 等→`queries`，`citation_graph` 等→`reference_graph`，`source_summary` 等→`source_coverage`，`self_check` 等→`quality`；嵌套规格跳过 `type`/`description`/`spec` 并支持模糊匹配；`optional`/`extras` 等可选字段除外），并在 `result.contract` 列出 `unfilled_fields`；同目录相对 JSON/JSONL/XML/HTML 文件引用自动展开（≤32MB、非符号链接、不越出输入目录；XML 抽 JATS `article-meta`/`ref-list`，HTML 抽 citation meta/JSON-LD；损坏文件保持原字符串）；支持轮次/增量导入状态字典、嵌套 `import_state` 包装、`period`/`range` 窗口、来源 `sources` 原始响应载荷与未知包装保守下钻；支持 Crossref `date-time`/`timestamp`（秒/毫秒/微秒）epoch 与 EuropePMC `firstIndexDate`/`abstractText`/`meshHeadingList` 等字段；`sources` 数组中的纯字符串条目只视为来源名、不计失败；被吸收的快照作品号虽离开 `works[]`，仍可经 `ledger[]` 与历史投递追溯，`verify` 与 `quality` 不变量不误报；输出含 `queries`、`reference_graph`、`source_coverage`、`quality` 以及紧凑的 `candidates`、`evidence`、`omissions`、`limitations`（`authors` 最多 5 人、`relevance` 不含词项明细、`evidence` 只存索引并指向 `ledger[]` 与 `reminders[].evidence`）；顶层 `windows` 多窗口输入只汇集记录一次、每条记录只归一个窗口；订阅暂停（`paused: true`、`enabled: false` 或 `status: "paused"`）时不投递并记 `suppressed_subscription_paused`；无任何记录可识别时 `status` 降为 `partial` 并记 `no_records_extracted`；`inspect` 输出 `queries_detected`、`reference_input_keys` 并对预印本通知关闭、未识别查询给出警告；不编造未提供的远程覆盖、全局新颖性、全文或引用状态。

## 好效果

以下数字全部来自本仓库自造合成样例的实际自测（**自造样例，不代表官方评分**）：

- 演示样例（`assets/demo_case.json`，5 轮、31 条原始记录、时区 +08:00、摘要上限 5）：得到 16 个作品、18 条提醒、0 条顺延、1 条无日期待复核；窗口状态依次为 `complete / partial / complete / complete / complete`（第 2 轮 Europe PMC 限流，第 3 轮补回），整体 `partial`；`verify` 逐字节一致，`replay` 重放零投递且作品与投递台账完全一致。
- 对照自造真值（`assets/demo_truth.json`，18 个应提醒事件 + 3 个应抑制事件）：本引擎命中 18/18，Precision 1.0、Recall 1.0、F1 1.0、类型准确率 1.0，重复投递 0、错窗 0、多余投递 0；31 条记录的处置与真值 31/31 一致。
- 朴素基线（原始 DOI 精确匹配、原始日期串前缀比较、不合并/不抑制/不重试）：投递 22 条，命中 12，Precision 0.5455、Recall 0.6667、F1 0.6、类型准确率 0.8333，重复投递 3、错窗 3、多余投递 4；另有无 DOI 记录 5 条、无可用原始日期 6 条无法处理。
- 覆盖层对照：同一演示样例加 `{"max_items": 2}` 后投递 10 条、顺延 8 条，交付集合与顺延集合不相交，状态与不变式仍通过。
- 预算与降级对照（自测）：演示样例 `run ... --result result.json` 的紧凑主结果 172108 字节，比输出目录内缩进版 278050 字节小约 38.1%；同一演示样例加 `{"paused": true}` 时投递 0 条、`has_new` 为假、31 条记录仍全部入台账（处置 `suppressed_subscription_paused`），`status_notes` 含 `subscription_paused`，不变式检查为空；两轮显式 `windows` 输入的 2 条记录只产生 2 行台账（W1、W2 各 1 条）、引用号不重复，其中无日期记录按轮次导入时间归入 W2。
- 交付字段（演示样例实测）：`candidates` 16 项按投递优先排序（投递项均带 `delivery_key`，`authors` 最多 5 个姓氏、`relevance` 不含词项明细，序列化 11948 字节约 12KB）；`evidence.records` 覆盖全部 31 条记录、`evidence.reminders` 覆盖 18 条投递（紧凑索引 9850 字节约 10KB，原为 23KB），完整信息指向 `ledger[]` 与 `reminders[].evidence`；`omissions` 列出窗外过去 1 条（R0007）、窗外未来 1 条（R0003）、待复核 1 条（R0005）、抑制计数 5 项；`limitations` 7 条；`quality` 检查全部为真（`invariants_ok: true`，6 项 checks），`source_coverage` 覆盖 arxiv/crossref/europepmc 3 个来源，`queries` 1 条回退主题查询，`reference_graph.edge_count` 0（演示样例未含 references），`uncertainty.round_import_anchor` 为空（样例未给轮次导入时间）。
- 单元测试：`tests/test_search_tracking_skill.py` 共 39 个用例（打包与契约、解析与时区、演示流水线与真值对照、基线对照、去重、预印本链、撤稿生命周期、更正与相关性门控、通知开关、摘要上限与顺延、时区边界、晚入库与积压、来源失败与补回、无日期与缺失元数据、快照往返与重放、封装抽取、确定性字节一致、CLI 运行/校验/严格模式、CLI 错误处理、覆盖层行为、EuropePMC `firstIndexDate` 与 `commentCorrection` 嵌套通知及 PMID 目标、轮次导入时间定锚、同目录文件引用与指定重放、零记录诚实状态与契约补齐、演示交付字段核对、显式多窗口记录单次归属、多窗口导入时间定锚、订阅暂停阻断投递与恢复、紧凑交付字段与契约别名、`--result` 紧凑 JSON 校验、Crossref `date-time`/epoch 解析、轮次来源载荷与来源状态、增量导入状态与嵌套契约及引用图、HTML/JATS XML 标记文件引用与 XML 引用、`inspect` 警告与嵌套工作流查询、来源状态载荷安全与模糊契约别名、来源状态字符串清单不计失败、吸收快照作品与引用边追溯、微秒 epoch 解析），实际运行 39/39 通过。
- 确定性：同一输入重复运行，7 个输出文件逐字节一致，均为 UTF-8 无 BOM 且以换行结尾；`files.json` 中 6 个 sha256 与实际字节一致。

演示命令（在题面环境的 Skill 安装目录下）：

```bash
python3 -B /skills/weekly-skill/scripts/tracking.py demo /tmp/st-demo
```

正式作答时按 `SKILL.md` 读取 `/input/case.json` 与 `task.md`，把最终结果写到 `/app/output/result.json`。

## 已知限制

- 仅离线处理输入材料，不发起任何在线检索，不声称实时覆盖数据库。
- 相关性为词面匹配（标题×3、关键词×2、摘要×1，排除词只看标题与关键词），不做语义或同义词扩展。
- 窗口缺口或重叠只记入 `status_notes` 提示，不报错；记录归属到第一个命中的窗口。
- 作者字符串解析为启发式规则（支持 `Family Given`、`Family, Given`、`Family Initials, Family Initials.` 等常见形态），极端姓名格式可能只得到保守结果并体现在 `issues` 或身份置信度中。
- 日期支持常见 ISO、`YYYY-MM-DD`、英文月份文本（含 `2025 Apr`、`Apr 2025`）、`date-parts`、Crossref `date-time` 与秒/毫秒/微秒 epoch；无法解析或越界的日期不会被猜测，进入 `needs_review` 或 `unparsed_date`。
- 轮次未给导入时间、记录又只有出版日时，只能以出版日回退定锚并标注 `date_fallback`，无法推断真实入库滞后。
- 文件引用仅自动展开输入目录内、非符号链接、≤32MB 的相对 JSON/JSONL/XML/HTML；HTML/JATS 元数据与引用抽取为启发式规则（meta/JSON-LD/JATS `article-meta`/`ref-list`），不渲染页面、不解析脚本生成内容，损坏文件保持原字符串不报错；压缩包与在线抓取不在离线处理范围内。
- `queries`、`reference_graph` 与 `source_coverage` 仅来自输入给出的查询日志、引用元数据与来源状态；不联网补全引用或查询，不声称实时/全库覆盖、全局新颖性或最新发表状态，也不声称全文或引用完整性。
- 预印本默认 `notify_preprints=false`，新预印本会被抑制为 `preprint_notify_disabled`；若题面要求提醒预印本，需在覆盖层显式开启（`inspect` 会给出预印本通知关闭警告）。
- 交付字段为控制作答输出预算做了有损精简（`candidates.authors` 最多 5 个姓氏、`relevance` 不含词项明细、`evidence` 仅存索引），完整题名、标识、去重键与通知指纹需查 `works[]`、`ledger[]`、`reminders[].evidence`。
- 订阅暂停仅在本次运行内阻断投递：暂停窗口的记录仍进入台账并写入快照水位，恢复后不补发暂停期间条目，只投递恢复后新入库的记录。
