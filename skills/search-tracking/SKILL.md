---
name: search-tracking
description: 最新文献发现与追踪：围绕科研主题订阅，在固定时间窗内对 Crossref、EuropePMC、arXiv 等多来源的增量导入快照做归一化去重、版本链合并、撤稿/更正识别、相关性筛选与提醒抑制，产出可独立复算、可回放的 result.json 及状态、去重台账与摘要文件。
keywords: [literature-tracking, incremental-search, deduplication, preprint-merge, version-chain, retraction-alert, digest-suppression, reproducible]
---

# search-tracking：最新文献发现与追踪

把“一次主题检索”升级为“跨时间窗的订阅追踪”：每个窗口只判断相对上一次快照真正新增、真正变化的内容，压住重复与噪声，并保留每条判定的输入位置，供他人复算和回放。

## 适用条件

- 题目属于主题订阅、定期检索、增量识别、去重、版本更新判定、撤稿/更正提醒一类任务。
- 输入里有（或可整理成）按时间排列的导入状态、轮次或窗口，每个窗口带有来源记录（Crossref `message`、EuropePMC `resultList.result`、publisher HTML/JATS XML 或 arXiv 风格记录及通用字段）与可选的来源状态；也支持组织方本地增量导入状态字典/嵌套 `import_state`、轮次 `sources` 下的原始响应载荷，以及同目录 `.xml`/`.html`/`.htm` 文件引用。
- 题目给的是静态离线材料：本 Skill 不联网抓取、不读全文、不把提醒当科学结论。

## 读材料

1. 通读 `/input/case.json` 与同目录的 `task.md`（题面是唯一权威要求），记下输入标识、订阅配置、时间窗/轮次、来源状态、输出契约字段与预算限制。
2. 先跑 `inspect` 看程序识别到了什么，再决定是否需要写覆盖配置：

```bash
python3 -B /skills/weekly-skill/scripts/tracking.py inspect /input/case.json
```

`inspect` 只读不改，输出识别到的订阅词、来源清单、快照形态、每个轮次的记录数、字段名样例、声明的窗口、`queries_detected` 与 `reference_input_keys`，以及订阅回显中的 `paused`/`notify_preprints`，便于发现题面字段与默认键名不一致的情况。它还会列出输入目录可用文件（`available_input_files`）、识别到的 `output_contract` 字段（`contract_fields`）与 `warnings`（如 `no_records_recognized`、`windows_not_declared`、`no_queries_detected`、`preprint_records_present_but_notify_preprints_disabled`）。若 `case.json` 中记录值是同目录 JSON/JSONL/XML/HTML 文件的相对路径字符串，程序会自动读取并展开（不越出输入目录、不跟随符号链接），无需手工复制内容；格式损坏的文件引用保持原字符串不报错。

## 运行步骤

```bash
mkdir -p /app/work/tracking /app/output
# 1) 运行追踪，同时把主结果写到题目要求的位置
python3 -B /skills/weekly-skill/scripts/tracking.py run /input/case.json /app/work/tracking \
  --result /app/output/result.json
# 2) 字节级自查（重新计算并与输出逐文件比对，同时检查不变量）
python3 -B /skills/weekly-skill/scripts/tracking.py verify /input/case.json /app/work/tracking
# 3) 回放自查：用最终状态重放最后一轮，应零投递且状态不变
python3 -B /skills/weekly-skill/scripts/tracking.py replay /input/case.json
```

- `--config <文件>` 可选，仅在文件确实存在时才附加；它是覆盖层 JSON，会合并在 `case.json` 的订阅配置之上（例如 `timezone`、`max_items`、`exclude_terms`、`sources`、`notify_*`、`paused`）。不要传入不存在的路径。题面要求暂停订阅时可直接用 `{"paused": true}`，或把订阅配置的 `status` 写为 `"paused"` / `enabled: false` / `active: false`。
- `run` 输出目录需为空目录或不存在；已有内容时加 `--force`。
- `--result` 写出的主结果是紧凑 JSON（单行、无缩进），比缩进版小约三分之一，节省作答输出预算；回给用户的文字只按题面摘取必要字段，不要把整个 `result.json` 贴进回复。
- `verify --strict` 在结果状态为 `partial` 时以退出码 3 结束，便于上层判断“已完成但仍有缺口”。
- 每次运行都只依赖输入文件，同一输入重复运行得到逐字节相同的输出。

## 处理流程（算法核心）

1. **订阅与时间窗**：读取 `subscription`/`config` 中的主题词、排除词、来源清单、时区、调度（`schedule.start/end/step_hours` 或 `step_days`）、`max_items`、`notify_*` 开关与暂停标记（`paused`、`enabled`、`active`、`status: "paused"`）。若配置只给出检索式（`queries`/`search_queries`/`query_log`/`query_plan`/`queries_used` 或轮次、嵌套 workflow 中的查询日志），会抽取检索式（去字段前缀/标签/停用词）作为主题词来源并在结果 `queries` 中保留；主题词缺失时由首条检索式推导，`include` 缺失时由主题词与检索式合并补齐。窗口按半开区间 `[start, end)` 在 UTC 下比较，本地时间按订阅时区换算；也接受显式 `windows`、轮次里的 `window`/`time_window`/`period`/`range` 或锚点推断；轮次容器可为列表或字典（含 `rounds`、`imports`、`import_states`、`incremental_import_states`、`iterations` 及嵌套 `states` 列表），也支持单轮内嵌 `import_state` 包装。
2. **记录归一化**：从任意嵌套包装中抽取记录（含 Crossref `message`、EuropePMC `resultList`、轮次 `sources`/`source` 下按来源命名的原始响应载荷，以及未知包装包装层的保守下钻），统一得到 DOI（小写、去解析器前缀、抽 URL 内 DOI）、arXiv 基号与版本、PMID/PMCID、标题键（NFKC、去变音符、字母数字词元）、作者（含 `display_name`/嵌套 `author`）、期刊（含 `primary_location`/`host_venue`）、日期、关键词与摘要（含 `abstractText`、`meshHeadingList`）。日期分 posted/published/updated/indexed 并带精度（day/month/year），支持 Crossref `date-time`/`timestamp`（秒/毫秒/微秒 epoch 自动识别）与字面数字时间；indexed 按 `imported_at`/`import_time`/`ingested_at`/`added_at`/`first_seen`/`firstIndexDate`/`firstIndexedDate`/`dateOfCreation`/`created`/`deposited`/`indexed` 的优先顺序取首个可解析值（纯年份键让位于更精确日期），再回退 updated→published→posted 并记 `date_fallback` 问题；完全没有日期记 `undated`。来源映射含 EuropePMC 的 `MED`/`PPR` 等前缀与 publisher/vendor 名称；同时从 Crossref/EuropePMC/JATS `<ref-list>` 的参考条目提取结构化 `references`（DOI/arXiv/PMID/PMCID/标题/年份，最多 80 条）与 `reference_count`。
3. **窗口判定**：以“首次可见入库时间”（indexed，回退值）归属窗口；记录带本地导入时间（`imported_at`/`import_time`/`ingested_at`/`added_at`/`first_seen`）时优先采用，否则按 `firstIndexDate`/`firstIndexedDate`/`dateOfCreation`（EuropePMC）或 `created`/`deposited`/`indexed`（Crossref）的优先顺序取首个可解析值，并支持 `date-time`/epoch。早于窗口起点记 `out_of_window_past`（未见过的积压另标 `unseen_backlog`）；不早于终点记 `out_of_window_future`；无日期且轮次也未给导入时间时不猜、进 `needs_review` 并使状态为 `partial`。若轮次显式给出导入时间（`imported_at`/`import_time`/`fetched_at`/`retrieved_at`/`captured_at`/`snapshot_at` 等，含嵌套 `import_state`/`period`），无日期记录用该时间定锚并记 `round_import_time`；仅有出版日回退且落在窗外、但导入时间落在窗内的记录改用导入时间并记 `round_import_window`（引用号汇总到 `uncertainty.round_import_anchor` 与状态说明 `round_import_anchor`）。索引晚于出版日（日精度）标 `late_indexed` 与滞后天数。若输入直接用顶层 `windows` 声明多个窗口（而非 `rounds`），全部记录只汇集一次并按入库时间（无日期则导入时间）各归入唯一窗口，不会在每个窗口重复处理。
4. **去重聚类**：按键做并查集聚类：`doi:`、`arxiv:`（基号，跨版本）、`pmid:`、`pmcid:`、`ta:<标题键>|a:<第一作者>`（标题键字母数字 ≥25）、`ty:`/`tt:` 标题键回退，通知按键 `nt:`；撤稿/更正通知通过 `update-to`/`updated-by`/`commentCorrectionList`（含 EuropePMC 的 `commentCorrectionList.commentCorrection` 嵌套结构与 PMID/PMCID 目标）等指向目标记录的键并簇。记录元数据中的 references 按 DOI/arXiv/PMID/PMCID/标题映射到簇内作品号，生成去重后的 `reference_graph` 边（保留输入自带的引用图并在 `reference_graph.input` 中回显，不联网补全）。
5. **版本指纹与变更类型**：每条记录生成版本指纹（标签、版本号、标识、日期、标题键、期刊键、第一作者、状态标记、通知类型）。与快照已有指纹、已有标签和状态比较，得到 `new_work`、`published_version`（预印本→正式版）、`revision`（新版本）、`retraction`、`correction`、`concern`、`metadata_update`、`preprint_linked`（已发表后又见预印本）、`already_retracted`、`notice_external`（目标不在订阅范围）。
6. **提醒决策**：固定优先级 `retraction → concern → correction → published_version → revision → new_work → preprint_linked → metadata_update → already_retracted → notice_external`。订阅暂停（`paused` 为真、`enabled`/`active` 为假或 `status` 为 `"paused"`）时一律不投递，原因 `subscription_paused`、处置 `suppressed_subscription_paused`，`status_notes` 记 `subscription_paused`，`has_new` 为假，暂停窗口仍写入快照水位且恢复后不补发暂停期间条目；重复、仅元数据变化、已发表后再见预印本、目标缺失的外部通知、已提醒过的指纹、命中排除词、低于相关性阈值、通知对象被开关关闭等情况一律抑制，并写入台账原因。
7. **摘要上限与顺延**：每个窗口按（优先级、是否顺延、相关性分数、日期、工作号）稳定排序，取前 `max_items` 条投递；溢出项标记 `deferred_digest_cap` 存入状态，下一窗口优先投递并标 `carried_over` 与 `since_window`。
8. **失败与补抓**：来源状态非 ok（如 `rate_limited`、`timeout`、`error`、`forbidden`）时该窗口记 `partial` 并登记 `pending_sources`；来源状态值若是原始响应载荷（含记录对象）按 ok 处理而不误判失败；来源恢复后，把恢复时间点（上一窗口起点）以来入库、尚未处理的记录补回并标 `recovered`。
9. **状态与输出**：快照保存作品键索引、各来源水位、已投递指纹、顺延队列、待复核项与窗口修订号；输出文件全部为排序键固定、UTF-8 无 BOM、以换行结尾的 JSON。结果另含 `queries`（识别到的查询及来源作用域）、`reference_graph`（边、输入摘要与保留的输入引用图）、`source_coverage`（按来源汇总记录/投递/抑制/窗外/待复核/失败窗口/补回/水位）与 `quality`（不变量结果与确定性自查项）。

字段级规则、全部去重键与抑制原因见 `references/rules.md`；输入适配、输出结构与异常处理见 `references/contract.md`。

## 输出契约

`run` 在输出目录写入：`result.json`（主结果）、`state.json`（新快照，可直接作为下一轮输入快照）、`ledger.json`、`reminders.json`、`digests.json`、`summary.json`、`files.json`（各输出文件 SHA-256）。主结果 `result.json` 始终包含：

- `case_id` 输入标识；`skill` 名称与版本；`status`（`complete`/`partial`）与 `status_notes`（空窗口、时区回退、缺日期、冲突、部分窗口等说明）。
- `subscription` 生效配置回显；`input` 识别到的输入模式、快照形态、轮次信息，以及 `queries_detected`、`reference_edges_detected`。
- `windows` 窗口起止（UTC 与本地）、来源状态、水位、缺口；`digests` 每窗口投递与顺延计数。
- `reminders` 新增与变化提醒（工作号、变更类型、优先级、DOI/arXiv/PMID、标题、作者、期刊、日期、版本链、相关性命中与排除、字段冲突、身份置信度、去重键、投递键、证据记录与原始记录引用、flags）。
- `ledger` 每条原始记录的处置（`notified_*`、`merged_duplicate`、`deferred_digest_cap`、`needs_review`、`out_of_window_*`、`excluded_unsubscribed`、`suppressed_*`）与原因、去重键、窗口与工作号。
- `works` 归并后的作品档案（标识、版本链、状态、通知引用、冲突、相关性、是否已提醒）；`state` 下一轮快照。
- `queries` 查询记录（`query`/`terms`/`scope`/`round_id`/`window_id`/`source` 等）；`reference_graph`（`edge_count`、`edges` 去重引用边、`input_summary` 与保留的输入引用图 `input`、`note`）；`source_coverage`（按来源的 `records`/`notified`/`suppressed`/`out_of_window`/`needs_review`/`windows_failed`/`recovered`/`watermark`）；`quality`（`invariants_ok`、`invariant_failures`、`checks`：窗口连续性、台账引用唯一、投递键唯一、记录/作品/引用边可追溯、去重键计数、说明）。
- `candidates`（按判定排序的候选清单：作品号、决策 `notified:*`/`suppressed:*`/`deferred_digest_cap`/`screened_out`、窗口、元数据、相关性计数（不含词项明细）、`authors` 最多 5 个姓氏与 `author_count`、来源、引用号与排序序号；投递项另带 `delivery_key`；元数据带 `reference_count`）、`evidence`（紧凑证据索引：`records` 每条只列来源、窗口、入库时间与来源、日期、处置、原因与作品号；`reminders` 只列作品号、窗口与引用号；`rules` 说明完整字段分别见 `ledger[]` 与 `reminders[].evidence`，并声明查询日志与引用范围仅为输入元数据）、`omissions`（窗外、待复核、未订阅、抑制计数、顺延、待补抓来源与未覆盖声明）、`limitations`（限制清单）。
- 若 `case.json` 声明了 `output_contract`/`output_fields`/`required_fields`，`result.json` 会自动用同名顶层字段或常见别名补齐，并在 `contract` 中报告 `declared_fields`、`present_fields`、`auto_filled_aliases`、`unfilled_fields`（`optional`/`optional_fields`/`extras`/`bonus` 下的字段是可选项，不要求补齐）。契约解析会跳过 `type`/`description`/`spec` 等说明键与嵌套规格组，接受 `name`/`field`/`key`/`id`/`path` 描述的对象项；别名覆盖 `new_items`/`new_papers`/`new_publications`/`changed_items`/`updated_items`→`candidates`，`query_log`/`queries`/`search_queries`/`query_plan`/`queries_used`/`search_log`→`queries`，`references`/`reference_graph`/`citation_graph`/`reference_edges`/`reference_records`/`citations`/`reference_metadata`→`reference_graph`，`source_coverage`/`source_summary`/`sources_summary`/`source_status`/`sources`/`source_snapshots`→`source_coverage`，`quality`/`quality_checks`/`quality_report`/`checks`/`validation`/`self_check`→`quality`，以及 `status_notes`、`history`、`limitations` 等；无法精确匹配时按规范化键名做保守模糊匹配。仍未覆盖的字段再由调用方按题面补全。
- `uncertainty`（缺标识、无日期、日期冲突、回退、晚入库、补回、积压、轮次导入定锚、未评分、身份置信度分布等）与 `counts`、`history`。

**如果题面的 `output_contract` 还要求额外字段**：以题面为准，在 `run --result /app/output/result.json` 之后保留上面的全部字段，再按题面字段名追加；能从结果直接映射的内容（候选清单、证据、状态、不确定性、遗漏说明）从 `result.json`、`ledger.json`、`digests.json` 中摘取，不得编造未运行得到的数据。字段对照与补全示例见 `references/contract.md`。

## 自查与基线对照

- `verify`：重新运行并从输入复算全部输出文件，逐字节比对并检查不变量（窗口不重叠且递增、窗口修订号一致、台账条数与原始记录数一致、处置值合法、提醒投递键唯一且在已投递集合中、提醒引用的记录确属同一工作、工作标识与引用边可回溯到输入记录；结果 `quality` 汇总同样检查）。
- `replay`：用最终状态重放最后一轮，期望零投递、作品状态不变、已投递台账一致，并带最后一轮 `captured_at` 元信息；不满足时退出码 1。
- `baseline`：朴素基线（原始 DOI 精确匹配、原始日期字符串前缀、不合并、不抑制、不重试），用于对照。
- `evaluate <case> <outdir> <truth>`：对带标注的自造样例计算两种方法的准确率/召回率/F1、重复投递、错窗、意外投递、变更类型准确率以及逐记录处置准确率（需额外提供基线，输出两份方法结果）。

## 异常处置

| 情况 | 行为 |
|---|---|
| 输入文件缺失、非法 JSON、非对象、超过 32MB 或带 BOM | 打印 `search-tracking: <可读原因>` 到标准错误，退出码 2，不写任何输出 |
| 窗口起止缺失/无法解析、`start >= end` 或倒序 | 退出码 2 并指明窗口；窗口间有间隙或重叠时不报错，照常运行并在 `status_notes` 与 `windows[].notes` 记 `window_gap`/`window_overlap`（重叠区间记录归先出现的窗口） |
| 来源状态非 ok、来源记录缺失 | 窗口记 `partial`，登记 `pending_sources`，恢复后按时间跨度补回并标 `recovered`；不补造文献；来源状态值若直接是原始响应载荷则按 ok 解析，不误判失败 |
| 引用文件损坏或为不支持的标记格式 | `.xml`/`.html`/`.htm` 文件引用解析失败或未抽出记录时保留原字符串，不中断运行；可用 `inspect` 的 `warnings`/字段名样例排查 |
| 预印本记录存在但 `notify_preprints` 为默认假 | 新预印本按 `preprint_notify_disabled` 抑制并写入状态说明；若题面要求提醒预印本，用 `--config` 设 `notify_preprints: true` |
| 订阅暂停（`paused: true`、`enabled: false` 或 `status: "paused"`） | 不投递任何提醒，相关处置为 `suppressed_subscription_paused`，`has_new` 为假，`status_notes` 记 `subscription_paused`；暂停窗口仍写入快照水位，恢复后不补发暂停期间条目，只投递恢复后新入库的记录 |
| 记录无标题、无作者、无标识、日期无法解析 | 记 `issues`（`missing_title`、`missing_authors`、`undated`、`unparsed_date`、`date_conflict`、`date_fallback`）；无日期且轮次无导入时间进 `needs_review`，有导入时间则定锚并标 `round_import_time`，其余照常判定并在提醒证据中保留问题 |
| 输入中未识别到任何记录 | 状态记为 `partial`，`status_notes` 记 `no_records_extracted`，`omissions.not_covered` 说明未覆盖；不补造文献；先用 `inspect` 的 `warnings`/字段名样例检查输入形态或写覆盖配置 |
| 时区名无法识别 | 回退 UTC 并在 `status_notes` 与 `uncertainty.timezone_fallback` 说明 |
| 输出目录非空 | 默认拒绝并退出码 2；确需覆盖用 `--force`；拒绝写符号链接 |
| `verify` 发现文件不一致或多出文件 | 退出码 2 并列出差异文件；`--strict` 下状态为 `partial` 退出码 3 |
| 回放出现二次投递或状态漂移 | `replay` 退出码 1 并给出差异摘要；输入模式无法回放时输出 `replayed: false` 与原因并以 0 退出 |

## 限制

- 只处理离线提供的记录与来源状态，不访问网络、不推断未给出的抓取结果、不阅读全文；`source_coverage` 只汇总输入给出的来源与失败状态，不声称实时或全库覆盖。
- `reference_graph` 只来自输入元数据中的 reference/ref-list；不查询外部引文数据库，不推断缺失引用，也不声称全局引用完整性。
- HTML/JATS XML 元数据与引用抽取是启发式规则（meta/JSON-LD/JATS `article-meta`/`ref-list`），只读输入目录内相对文件；不渲染页面、不解析脚本生成内容。
- 预印本默认 `notify_preprints=false`，新预印本会记 `preprint_notify_disabled`；需要预印本提醒时在覆盖层显式开启。
- 相关性是可解释的词项打分（标题×3、关键词×2、摘要×1；排除词只看标题与关键词），不是语义理解；未配置任何词表时不做相关性过滤（`relevance_unscored`）。
- 日期只精确到日，月/年精度日期不参与晚入库判定；窗口按 UTC 半开区间比较。
- 轮次导入时间只用于无日期记录或出版日回退落在窗外的记录定锚，且会在 `indexed_from` 与 `issues` 中显式标记为 `round_import`。
- 通知目标不在快照或本批记录中时仅登记为 `suppressed_notice_target_missing`，等待目标出现后由后续轮次处理。
- 交付字段为节省作答预算做了有损精简：`candidates.authors` 最多 5 个姓氏、`relevance` 不含词项明细、`evidence` 只存索引；完整元数据、去重键与通知原始证据请查 `works[]`、`ledger[]` 与 `reminders[].evidence`。
- 朴素基线只用于同输入对照，不代表官方评分；`assets/` 里所有样例均为自造虚构数据。

## 目录

- `scripts/track_io.py` 读写与归一化底层函数；`track_core.py` 记录抽取、归一化、聚类与作品合并；`track_run.py` 时间窗、提醒决策、摘要、状态、校验与回放；`track_naive.py` 朴素基线与真值评估；`tracking.py` 命令行入口。
- `references/rules.md` 去重键、变更类型、抑制规则与优先级；`references/contract.md` 输入适配、输出字段、示例与失败处理。
- `assets/demo_case.json`、`assets/demo_truth.json` 自造虚构演示样例。

## 虚构演示

```bash
python3 -B /skills/weekly-skill/scripts/tracking.py demo /tmp/st-demo
```

演示数据全部虚构（虚构 DOI 前缀、虚构作者与期刊、标注为 SYNTHETIC FICTIONAL DEMO），端到端执行运行、自查、回放、朴素基线与真值评估，输出目录下另有 `evidence/evaluation.json` 与 `evidence/baseline.json`。该演示只用于说明接口与自测，不代表官方案例或官方评分。
