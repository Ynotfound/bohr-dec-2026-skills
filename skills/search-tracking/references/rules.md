# search-tracking 规则参考

本文件是实现所用的具体规则，与 `scripts/track_core.py`、`scripts/track_run.py` 保持一致。

## 1. 记录抽取

输入容器可为列表、对象或轮次列表；下列包装会被识别并解包：

- Crossref：`{"message": {...}}` 或 `message.items`（来源提示记为 crossref）。
- EuropePMC：`{"resultList": {"result": [...]}}`（来源提示记为 europepmc）。
- 通用包装键：`records`、`papers`、`items`、`entries`、`results`、`works`、`documents`、`candidates`、`articles`、`publications`、`hits`、`corpus`、`data`、`body`、`content`、`result`、`payload`、`article`、`record`、`collection`、`feed`、`response`。
- 原始响应载荷容器：`message`（Crossref）、`resultList`（EuropePMC）、`payload`/`data`/`result`/`response` 等，也识别轮次 `sources`/`source` 下按来源命名的字典或列表（如 `sources.crossref.message.items`、`sources.europepmc.resultList.result`、`sources.publisher`）。
- 来源名容器（键名含 crossref / europepmc / arxiv / pubmed / pmc / biorxiv / medrxiv / chemrxiv / ssrn / publisher 等）作为来源提示，并排除 `records`/`sources`/`items` 等纯容器名被误当来源。
- 看起来像记录的字典（含 title / doi / arxiv / pmid / pmcid / identifier 等键）直接作为记录，避免把来源分桶误当单条记录；案例容器/快照/来源状态/契约/查询日志等容器不会被误判为单条记录。
- 保守下钻：上述包装未抽出记录且容器值仍未匹配时，对非元数据/快照/状态/契约/查询/引用图/工作流类键的子对象逐层尝试（例如 publisher 专有包装 `full-text-retrieval-response.coredata`），不无限递归非对象值。
- 每轮记录抽取顺序：先查记录包装键，再查来源载荷容器，其余非跳过的字典/列表字段按来源容器处理。
- 同目录标记文件：`.xml` 按 JATS 解析 `article-meta`（标题、作者、`article-id` DOI/PMID/PMCID/arXiv、`pub-date`、期刊、文章类型）与 `<ref-list>` 参考条目；`.html`/`.htm` 解析 citation meta 标签与 JSON-LD 文章对象；解析失败或无记录时返回空并保留原字符串。
- 每条原始记录按读入顺序获得引用号 `R0001`、`R0002`…（跨窗口连续编号），台账、提醒与证据全部引用该编号。

## 2. 归一化

| 字段 | 规则 |
|---|---|
| DOI | 去空白与解析器前缀（`https://doi.org/`、`doi:` 等），抽 URL/ID 中的 `10.xxxx/...`，转小写 |
| arXiv | 识别 `arXiv:xxxx.xxxxx[vN]`、`xxxx.xxxxx[vN]`、旧式 `xx/xxxxxxx`、`10.48550/arXiv.xxxx.xxxxx`；拆成基号与小写版本号（缺省 0）；来源为 arxiv 且 `id` 可解析为 arXiv 号时采用 |
| PMID / PMCID | PMID 取 1–9 位数字；PMCID 大写去空格并补 `PMC` 前缀 |
| 来源 | 优先使用容器的来源提示（容器键为来源名时），否则读 `source`/`database`/`provider` 等字段并映射到规范名（crossref、europepmc、pubmed、pmc、arxiv、biorxiv、medrxiv、chemrxiv、ssrn、openalex、semanticscholar、dblp、scopus、wos、publisher）；EuropePMC 的 `MED`/`PPR`/`AGR` 等前缀归为 europepmc，出版商/供应商名（publisher、mdpi、elsevier、springer、wiley、nature、frontiers、plos、acs、rsc 等）归为 publisher；HTML/XML 标记解析出的记录来源分别记为 `publisher_html`/`publisher_xml`（界面显示为 publisher）；未识别时取首词 |
| 标题 | 去 HTML 标签与实体；标题键 = NFKC + 去变音符 + 小写后按非字母数字切分的词元用单空格连接 |
| 作者 | 解析 `author`（family/given、`display_name`/`displayName` 或 name、嵌套 `author` 对象）、`authors`（字符串或对象）、`authorString`（如 `Tanaka H, Sato M.`）、`authorships` 等；每项保留 family、given、key（去变音符小写字母数字）；第一作者取首位 |
| 期刊 | 读 `container-title`、`journal`、`journalTitle`，回退 `primary_location.source.display_name`/`name` 与 `host_venue.display_name`/`name`；期刊键同标题键算法 |
| 关键词 | `keywords`、`keyword`、`keywordList`、`subject`、`mesh_terms`、`meshHeadingList`、`concepts`、`tags` 等，既可为字符串也可为对象 |
| 摘要 | `abstract`/`abstractText`/`abstract_text`/`summary`/`description`，去标签后最多保留 6000 字符 |
| 引用条目 | 从 `reference`/`references`/`referenceList`/`reference_list` 及 `ref-list`/`ref` 等结构提取 `references[]`（`key`/`doi`/`arxiv`/`pmid`/`pmcid`/`title`/`year`，按标识去重，最多 80 条）并记录 `reference_count`；从 `url`/`link`/`unstructured`/`citation` 中抽 DOI/arXiv/PMID/PMCID，`year` 取 4 位年份 |

## 3. 日期

- 支持：ISO 时间/日期、`YYYY/MM/DD`、`YYYY-MM`、`YYYY`、RFC/文本日期（如 `11 April 2025`、`2025 Apr`、`Apr 2025`）、`{"date-parts": [[y, m, d]]}`、`{"date-time": ...}`、对象内的 `date`/`literal`/`date_time`/`datetime`/`utc`/`raw`，以及 `timestamp` epoch 字段与 10–13 位数字时间字符串（按秒或毫秒自动换算，超出范围的数值/日期不抛错而是视为不可解析并记 `unparsed_date`）。
- 解析结果含 `utc`（带时区的关键时刻）、`day`（该时区下的本地日期，用于日粒度比较）、`precision`（day / month / year）。
- 无时区的字面时间按订阅时区解释为当日零点。时区支持 `UTC`、`±HH:MM`、`UTC+8`、`Etc/GMT-8`（与常见符号相反）与 IANA 名称；无法识别时回退 UTC 并记录 `timezone_fallback`。
- 字段组：posted（`posted`、`submitted` 等）、published（`published`、`issued`、`publicationDate`、`epubDate`、`firstPublicationDate`、`electronicPublicationDate`、`dateOfPublication`、`pubYear` 等）、updated（`updated`、`modified`、`dateOfRevision`、`lastUpdateDate` 等）、indexed（`imported_at`、`import_time`、`ingested_at`、`added_at`、`first_seen`、`first_seen_at`、`firstIndexDate`、`firstIndexedDate`、`dateOfCreation`、`created`、`deposited`、`indexed`、`indexed_date`、`first_indexed`、`indexedDate`、`entryDate`、`retrieved_at`、`fetched_at`、`date`、`timestamp` 等）。纯年份字段（`year`/`pubYear`）只在更精确的出版字段缺失时使用；posted/published/updated 由 `_earliest_temporal` 按组内最早时间取值，indexed 由 `_first_temporal` 按上述优先顺序取首个可解析值（纯年份键让位于更精确日期）。
- arXiv 记录的 `published` 实为首次公布时间：当来源为 arxiv 且无 posted 时，将 `published` 改记为 `posted`。
- 入库时间（indexed）：按优先顺序取首个可解析的 indexed 字段（本地导入时间 `imported_at`/`import_time` 等优先，其后为 `firstIndexDate`/`created`/`deposited`/`indexed` 等）；缺失时依次回退 updated → published → posted，并记问题 `date_fallback`（`indexed_from` 标出回退来源）。三者均缺记 `undated`。
- 冲突与异常：updated 早于 published、indexed 早于 published 记 `date_conflict`；无法解析的日期字面量记 `unparsed_date`。

## 4. 状态与版本标签

- 通知类型由类型词与 `update-to` / `updated-by` / `commentCorrectionList` / `retracts` 等关系字段得出：retraction、correction、concern。关系项可为字符串 DOI 或对象（带 `DOI`/`doi`、`id`、`source`、`type`），也支持嵌套包装（如 EuropePMC 的 `commentCorrectionList.commentCorrection` 列表）；规范化后成为目标键（`doi:<归一化 DOI>`、`arxiv:<基号>`、`pmid:<PMID>` 或 `pmcid:<PMCID>`，`id` 为数字且 `source: MED` 视为 PMID，`source: PMC` 或 `PMC` 前缀视为 PMCID）。type 含 ` of`/` for` 视为指向目标的更正/撤稿通知，含 ` in` 视为对当前记录的状态标记。
- 记录状态标记：retracted / corrected / concern / active；作品状态取各记录最严重者：`active < corrected < concern < retracted`。
- 版本标签：`notice`（撤稿/更正/关注通知）、`published`（非预印本来源且非纯预印本类型）、`preprint`（预印本来源或预印本类型且版本 ≤ 1）、`revision`（预印本版本 ≥ 2）、`unknown`。
- 标签优先级用于选主记录：`published(0) < revision(1) < preprint(2) < unknown(3) < notice(4)`；同标签按来源优先序（crossref、europepmc、pubmed、pmc、publisher、openalex、semanticscholar、arxiv…）再按引用号。

## 5. 去重键与聚类

每条非通知记录的键：

| 键 | 条件 |
|---|---|
| `doi:<doi>` | 有 DOI |
| `arxiv:<基号>` | 有 arXiv 号（不含版本） |
| `pmid:<pmid>` | 有 PMID |
| `pmcid:<pmcid>` | 有 PMCID |
| `ta:<标题键>|a:<第一作者键>` | 标题键字母数字数 ≥ 25 且有第一作者 |
| `ty:<标题键>|y:<年份>` | 不满足 `ta`，标题键字母数字数 ≥ 40 且有年份 |
| `tt:<标题键>` | 标题键字母数字数 ≥ 40 且无年份 |

通知记录的键：自有 DOI/arXiv 键；都没有时用标题键与日期拼接哈希 `nt:...`。通知与其目标键（DOI/arXiv/PMID/PMCID 任一）并簇。

同一窗口内所有新记录与快照 `key_index` 中的历史键用并查集合并成簇；簇内若有多个快照作品，优先保留已发表且最早出现的作品号，其余记入 `absorbed_snapshot_works`。新作品号 `W-` + 稳定键（强标识键优先）哈希前 10 位，跨运行稳定。被吸收的作品号从 `works[]` 移除，但其历史提醒与引用边仍可经 `ledger[]` 与已投递记录追溯，不变量校验不会误报。

引用边：对簇内每条记录提取的 `references`，按 DOI → arXiv → PMID → PMCID → 标题键的顺序确定目标键；同一 `(from_work, target_key)` 去重，最多保留 600 条，输出 `reference_graph.edges`（最多 400 条，按来源作品与目标键排序）。输入若直接提供引用图对象/列表，原样保留在 `reference_graph.input`（过大时只保留摘要），并在 `input_summary` 记录键名、类型与规模；不联网补全引用。

## 6. 版本指纹与变更类型

版本指纹 `V-<12 位哈希>` 由以下字段按序拼接：标签、版本号、主标识（doi → arxiv → pmid → pmcid → 标题键）、日期日（published → posted → updated → indexed）、标题键、期刊键、第一作者键、状态标记、通知类型。

变更类型（`change_kinds`）：

| 类型 | 触发条件 |
|---|---|
| `new_work` | 快照无此作品且无通知降级 |
| `published_version` | 新指纹标签为 `published`，此前主标签为 `preprint` |
| `revision` | 新指纹标签为 `revision`（预印本第 2 版及以后） |
| `retraction` / `correction` / `concern` | 通知类型对应，目标作品状态随之更新 |
| `metadata_update` | 出现新指纹但全部主标签未变（仅期刊、作者、日期等元数据变化） |
| `preprint_linked` | 新指纹标签为 `preprint`，作品此前已发表 |
| `already_retracted` | 目标作品此前已撤稿，再次收到撤稿类通知 |
| `notice_external` | 通知目标不在快照也不在本批记录中 |

## 7. 优先级与提醒决策

优先级：`retraction 100 > concern 85 > correction 80 > published_version 60 > revision 55 > new_work 50 > preprint_linked 20 > metadata_update 10 > already_retracted 5 > notice_external 0`。

按以下顺序判定（命中即停）：

0. 订阅暂停（`paused` 为真，或 `enabled`/`active` 为假，或 `status` 为 `"paused"`）→ 不投递任何提醒，原因 `subscription_paused`，处置 `suppressed_subscription_paused`；`status_notes` 记 `subscription_paused`，`has_new` 为假。暂停窗口的记录仍进台账与快照水位（计入已见指纹），恢复后不补发暂停期间条目，只处理恢复后新入库的记录。
1. 变更类型为空 → 不提醒，原因 `duplicate`。
2. 仅 `notice_external` → 不提醒，原因 `notice_target_missing`。
3. 仅 `metadata_update`：`notify_metadata` 为真时提醒（主类型 metadata_update，处置 `notified_metadata_update`），否则原因 `metadata_only`。
4. 变更类型全在 `{metadata_update, preprint_linked, already_retracted}` 内 → 不提醒，原因依次为 `metadata_only`、`preprint_of_known_published`、`already_retracted`。
5. 相关性命中排除词 → 原因 `excluded_term`。
6. `require_topic_match` 为真且配置了主题词且标题/关键词/摘要得分 ≤ 0 → 原因 `low_relevance`。
7. 主类型为 `new_work`、作品主标签为 `preprint` 且 `notify_preprints` 为假 → 原因 `preprint_notify_disabled`。
8. 主类型为 `retraction` 且 `notify_retraction` 为假 → 原因 `retraction_notify_disabled`；主类型为 `correction`/`concern` 且 `notify_corrections` 为假 → `correction_notify_disabled`；主类型为 `published_version`/`revision` 且 `notify_version_updates` 为假 → `version_notify_disabled`。
9. 否则提醒，主类型取优先级最高者（同优先级按键名字典序），原因 `priority:<主类型>`。

投递键 `D-<16 位哈希>` 由作品号、排序后的变更类型集合、最新版本指纹生成；已投递键集合保存在快照中，重复轮次命中即改为原因 `already_delivered`（处置 `suppressed_already_delivered`）。

相关性打分：标题命中每个主题词 +3，关键词命中 +2，摘要命中 +1；词项按“前一字符不是字母数字”做前缀匹配（`electrolyte` 命中 `electrolytes`）；排除词只检查标题与关键词。

## 8. 窗口判定与状态

- 半开区间 `[start, end)`，全部转为 UTC 后比较；记录归属以入库时间（indexed 或回退值）为准，输出同时保留本地日与 UTC 时刻。
- 相邻窗口不连续时照常处理：间隙或重叠记入 `status_notes`（`window_gap`/`window_overlap`）与对应窗口 `notes`；重叠区间内的记录归入先出现的窗口。
- 轮次容器可为列表或字典：顶层/嵌套 `rounds`、`imports`、`import_states`、`incremental_import_states`、`incremental_imports`、`iterations`、`iteration_states`、`import_snapshots`、`states`、`cycles`；字典值可为轮次对象或记录列表，若字典内再包一层 `states`/`imports`/`rounds`/`items`/`history`/`snapshots`/`iterations` 列表则展开该列表；轮次内的 `import_state`/`iteration_state`/`round_state`/`state_data`/`snapshot_state`/`run` 等包装会与轮次顶层合并（内层优先）。
- 窗口声明除 `window` 外支持 `time_window`/`timeWindow`/`period`/`range`/`interval`/`time_range`/`date_range`/`coverage`/`bounds`/`window_spec`，起止键支持 `start/start_utc/from/since/from_date/start_date/begin/lower` 与 `end/end_utc/to/until/to_date/end_date/finish/upper`，窗口号支持 `window_id/id/name/label/window_name/hours`。
- 输入用顶层 `windows` 直接声明多个窗口（非 `rounds`）时，全部记录只归一化一次，按入库时间（无日期或回退值时按轮次导入时间）归入唯一窗口；不会逐窗口重复处理同一条记录。
- 来源不在订阅 `sources` 内（且订阅非空）→ 处置 `excluded_unsubscribed`（`strict_sources` 为真时视为未订阅来源直接排除）。
- 入库时间缺失且轮次无导入时间 → `needs_review`，不参与聚类与提醒，写入快照待人工复核；结果状态 `partial`。
- 轮次给出导入时间（`imported_at`/`import_time`/`fetched_at`/`retrieved_at`/`captured_at`/`snapshot_at` 等）时：入库时间缺失的记录改用导入时间（`indexed_from: round_import`，记 `round_import_time`）；仅有出版日回退且锚点在窗外、但导入时间落在本窗口 `[start, end)` 内的记录改用导入时间（记 `round_import_window`）。两者都计入 `uncertainty.round_import_anchor` 与状态说明 `round_import_anchor`。
- 入库时间 < 窗口起点 → `out_of_window_past`；其中作品不在快照中且此前从未在台账出现过时标记 `unseen_backlog`，计入 `uncertainty.out_of_window_past_unseen`。
- 入库时间 ≥ 窗口终点 → `out_of_window_future`。
- 出版/公布日（仅日精度）早于窗口本地起始日 → 标 `late_indexed` 并计算 `lag_days`。
- 来源状态非 ok 的窗口为 `partial`，失败来源记入 `pending_sources`，记录自该窗口起点起的待补抓区间；之后某窗口该来源恢复为 ok 时，凡是入库时间落在待补抓区间内且未在快照中的记录被接收并标 `recovered`（`recovered_from` 给出区间起点）。来源状态可为字符串/对象/数组；`sources` 下若直接是原始响应载荷（含记录对象）按 ok 处理，不被误判为失败来源。

## 9. 摘要上限与顺延

- 候选按 `(优先级降序, 顺延优先, 相关性分数降序, 日期升序, 工作号升序)` 排序，空日期排前。
- 每个窗口投递前 `max_items`（默认 20）条；其余记录处置 `deferred_digest_cap` 并存入 `state.deferred`（带 `since_window`）。
- 下一窗口候选 = 上轮顺延项 + 本轮新候选；顺延项以 `carried_over: true` 投递，投递窗口取实际投递窗口。
- 空窗口仍生成摘要条目、`notes` 含 `empty_digest`，不改变水位以外的状态。

## 10. 快照结构与幂等

`state` 字段：`works`（作品档案，含 `versions` 指纹表）、`key_index`（去重键 → 作品号）、`watermarks`（各窗口起止、默认水位与按来源水位）、`delivered`（投递键 → 投递信息）、`deferred`、`pending_sources`、`needs_review`、`revision`（修订号：快照带入的基数 `revision_base` 加本次已处理窗口数，`counts.revision_base` 回显基数）。

把 `state` 作为下一份输入快照再次运行，已投递、已见指纹与已处理窗口不会二次提醒；`replay` 用最终状态重放最后一轮，要求零投递、作品完全一致、已投递台账完全一致。

## 11. 不确定性字段

`uncertainty` 包含：`missing_identifiers`、`undated_records`、`date_conflicts`、`unparsed_dates`、`date_fallbacks`、`field_conflicts`（期刊/标题冲突及保留值与备选值）、`late_indexed`（引用号与滞后天数）、`recovered`、`out_of_window_past_unseen`、`round_import_anchor`、`partial_windows`、`pending_sources`、`timezone_fallback`、`relevance_unscored`、`snapshot_mode`、`identity_confidence`（high / medium / low 计数）。身份置信度：存在 DOI/arXiv/PMID/PMCID 等强标识为 high；仅靠标题/作者桥接或记录字段有冲突为 medium；仅有标题且无作者为 low。


## 12. 交付字段派生（candidates / evidence / omissions / limitations）

- `candidates[]`：对本次窗口内触达的每个作品聚合其记录与提醒，给出 `rank`（投递优先在前，其次按窗口、工作号）、`decision`（`notified:<原因>`、`deferred_digest_cap`、`suppressed:<原因>`、`screened_out`）、题名与标识、作者（`authors` 为最多 5 个姓氏的列表、`author_count`）、期刊、出版日 `published_day`、预印本日 `posted_day`、`version_label`、`work_status`、`identity_confidence`、`relevance`（权重计数，不含 `terms` 词项明细）、`sources`、`refs`、`disposition_counts`、`notified`；投递/顺延项另带 `delivery_key`，被投递/顺延/抑制的项可另带 `priority`、`change_kinds`。
- `evidence`（紧凑索引，避免与 `ledger`、`reminders` 重复而占满输出预算）：
  - `records`：引用号 `ref` → `source`、`window_id`、`indexed_utc`、`indexed_from`、`published_day`、`posted_day`、`disposition`、`reason`、`work_id`；完整题名、标识与去重键见 `ledger[]` 同一 `ref`。
  - `reminders`：投递键 → `work_id`、`window_id`、`refs`；完整指纹、目标与原始日期见 `reminders[].evidence`。
  - `rules`：窗口区间、定锚规则、去重键、时区、`query_log` 与 `reference_scope`（声明查询与引用仅来自输入元数据），以及 `record_detail`/`reminder_detail` 两条指向完整数据的说明。
- `omissions`：`out_of_window_past`、`out_of_window_future`（未入窗引用号）、`needs_review`、`excluded_unsubscribed`、`suppressed_counts`、`deferred_digest_cap`、`pending_sources`、`not_covered`（未覆盖输入或能力边界；未识别出任何记录时写明并提供排查建议）。
- `limitations`：固定的限制声明列表（离线环境、启发式聚类、时间精度、提醒抑制、引用与查询仅来自输入元数据、未声明契约字段需自行补齐）。

## 13. 查询、来源覆盖与质量自查

- `queries[]`：从 `queries`/`search_queries`/`query_log`/`query_plan`/`queries_used`、订阅配置中的查询、轮次内查询字段及嵌套 `workflow`/`workflows`/`iteration_log`/`search_log`/`steps`/`query_workflow` 等结构收集（限制深度 5），每项给 `query`/`terms`/`scope`（config/round/workflow 等）及可选 `round_id`/`window_id`/`source`。检索式会去除 `[标签]`、字段前缀（如 `title:`、`AND`/`OR`）与停用词后得到词项；无显式查询时回退一条以主题词构造的查询。
- `source_coverage`：按规范化来源名汇总 `records`、`notified`、`suppressed`、`out_of_window`、`needs_review`、`windows_failed`、`recovered`、`watermark`，并包含窗口计划中失败过的来源；仅反映输入给出的来源状态，不代表在线覆盖。
- `quality`：`invariants_ok`、`invariant_failures`（最多 20 条）、`checks`（`windows_contiguous`、`ledger_refs_unique`、`delivery_keys_unique`、`records_accounted`、`works_traceable`、`reference_edges_traceable`）、`dedup_keys` 计数与说明；与 `verify` 使用同一套不变量。
- 预印本提醒默认关闭：新预印本被抑制为 `preprint_notify_disabled` 时状态说明加入 `preprint_notify_disabled`；`inspect` 在存在预印本记录且 `notify_preprints` 为假时给出警告。
- 输出契约自动补齐：解析声明的字段名时接受字符串、带 `name`/`field`/`key`/`id`/`path` 的对象、嵌套规格组与跳过项；先精确别名匹配，再对规范化键名（去标点/小写）做保守模糊匹配（如 `search_log`→`queries`、`citation_graph`→`reference_graph`、`source_summary`→`source_coverage`、`self_check`→`quality`），仍无法匹配的才留作 `unfilled_fields`。
- 没有任何记录被识别时：`status` 不会仍是 `complete`，而是降为 `partial`，状态说明加入 `no_records_extracted`，且不伪造新作品或提醒。
