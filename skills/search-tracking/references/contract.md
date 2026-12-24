# search-tracking 输入输出契约与适配指南

## 1. 运行环境与安装

- 脚本目录：`/skills/weekly-skill/scripts/`（随 Skill 一起安装）。
- 解释器：Python 3.10+，只用标准库（json、re、hashlib、datetime、zoneinfo、argparse 等），无需安装第三方包，不联网。
- 确定性：不读系统时间与随机源，所有输出按键排序、UTF-8 无 BOM、以换行结尾；同一输入重复运行逐字节一致。
- 建议调用时加 `-B` 避免在 Skill 目录生成字节码缓存。

## 2. 输入适配

`/input/case.json` 的实际形态可能因案例而异。程序按下表识别，识别不到时用 `--config` 覆盖层补充，不改题面输入文件。

| 语义 | 识别位置（按尝试顺序） |
|---|---|
| 订阅配置 | `subscription`、`config`、`tracking`、`subscription_config`、`plan`；也接受顶层同名字段 |
| 主题词 | `topic`、`query`、`title`、`keywords`、`terms`、`include_terms`；缺失时从 `queries`/`search_queries`/`query_log`/`query_plan`/`queries_used` 中的检索式抽取词项推导（去字段前缀/标签/停用词） |
| 排除词 | `exclude_terms`、`exclude` |
| 来源清单 | `sources`、`source_list`（字符串或对象数组） |
| 时区 | `timezone`、`tz`、`time_zone` |
| 窗口调度 | `schedule.start/end/step_hours/step_days/step_minutes`，或 `anchor`、`window_start`、`window_end`、`step_hours`、`step_days`、`window_hours` |
| 显式窗口/轮次 | `rounds`、`imports`、`import_states`、`incremental_import_states`、`incremental_imports`、`iterations`、`iteration_states`、`import_snapshots`、`states`、`cycles`、`windows`（列表或字典；字典内层 `states`/`imports`/`rounds`/`items`/`history`/`snapshots`/`iterations` 列表会展开）；每轮可有 `window`/`time_window`/`timeWindow`/`period`/`range`/`interval`/`time_range`/`date_range`/`coverage`/`bounds`/`window_spec` 或 `window_start`/`window_end`、`window_id`、`round_id`；起止键支持 `start/start_utc/from/since/from_date/start_date/begin/lower` 与 `end/end_utc/to/until/to_date/end_date/finish/upper`；轮次内 `import_state`/`iteration_state`/`round_state`/`state_data`/`snapshot_state`/`run`/`snapshot_state` 包装会与轮次合并 |
| 每轮记录 | 轮次里的 `records`、`papers`、`items`、`entries`、`results`、`works`、`documents`、`candidates`、`articles`、`publications`、`corpus`、`hits`、`data`、`imported_records`、`new_records`、`added_records`、`snapshot_records`、`source_records`、`fetched_records`；来源原始响应载荷（Crossref `message`、EuropePMC `resultList`、`sources`/`source` 下按来源命名的载荷）；没有这些键时把轮次中其余列表/对象字段当作来源容器 |
| 每轮来源状态 | `source_status`、`source_statuses`、`source_health`、`sources_status`、`sources`（对象或数组；数组里的纯字符串条目只视为来源名，不计失败）、`failed_sources`、`errors`、`source_errors`；状态值若为原始响应载荷/记录对象按 ok 处理 |
| 轮次导入时间 | `imported_at`、`import_time`、`fetched_at`、`retrieved_at`、`captured_at`、`snapshot_at`、`import_timestamp`、`as_of`（轮次顶层、`import_state`/`state_meta`/`meta`/`query`、`window`/`period` 内） |
| 文件引用 | `case.json` 中指向同目录 JSON/JSONL/XML/HTML 的相对路径字符串自动读入展开（≤32MB、非符号链接、不越出输入目录）；`.xml` 抽 JATS `article-meta` 与 `ref-list`，`.html`/`.htm` 抽 citation meta 与 JSON-LD；解析失败保持原字符串 |
| 初始快照 | `snapshot`、`previous_snapshot`、`previous_state`、`last_snapshot`、`initial_state`、`state`、`prior_state`、`last_state`；形态可为程序生成的 `state`、`{作品号: 档案}` 映射或历史记录列表 |
| 引用图 | 记录内 `reference`/`references`/`referenceList` 元数据；顶层 `reference_graph`/`references`/`citations` 等输入引用图对象或列表（原样保留在 `reference_graph.input`） |
| 输入标识 | `case_id`、`id`、`caseId`、`task_id`，缺失时用 `case-unknown` 并在状态说明中注明 |
| 提醒策略 | 顶层或 `notify`/`policy` 对象下的 `max_items`、`retraction`、`corrections`、`version_updates`、`preprints`、`metadata`、`require_topic_match` |

如果没有显式窗口：有 `schedule` 锚点与步长时按时区切窗；只有记录时按记录入库时间推断窗口或单窗口运行。运行前建议先 `inspect` 确认记录数、来源与字段名。

### 覆盖配置示例（`/app/work/overlay.json`，虚构示例）

```json
{
  "topic": "solid electrolyte interphase lithium metal anode",
  "exclude_terms": ["potassium"],
  "sources": ["crossref", "europepmc", "arxiv"],
  "timezone": "+08:00",
  "max_items": 5,
  "notify_preprints": true,
  "notify_metadata": false
}
```

覆盖层与 `case.json` 中识别到的原始配置合并后生效（覆盖层优先）。

## 3. 命令行

| 命令 | 作用 | 退出码 |
|---|---|---|
| `tracking.py inspect <case>` | 只读查看识别到的配置、来源、轮次、字段名样例、`queries_detected`、`reference_input_keys` 与警告（含预印本通知关闭、未识别查询） | 0 / 2 |
| `tracking.py run <case> <outdir> [--config F] [--result F] [--force]` | 运行追踪并写输出目录；`--result` 另存主结果（紧凑单行 JSON，如 `/app/output/result.json`，节省输出预算）；`--force` 才覆盖非空目录 | 0 / 2 |
| `tracking.py verify <case> <outdir> [--config F] [--strict]` | 从输入复算全部输出并逐字节比对，检查不变量；`--strict` 下状态为 partial 时返回 3 | 0 / 2 / 3 |
| `tracking.py replay <case> [--config F]` | 用最终状态重放最后一轮，要求零投递且状态不变；输入模式无法回放时输出 `replayed: false` 与原因并返回 0 | 0 / 1 / 2 |
| `tracking.py baseline <case> <out>` | 输出朴素基线投递记录与计数 | 0 / 2 |
| `tracking.py evaluate <case> <outdir> <truth> [--config F] [--out F]` | 先 `verify`，再对自造真值评估本方法与基线 | 0 / 2 |
| `tracking.py demo <outdir>` | 用虚构演示数据端到端运行并写入 `evidence/` | 0 / 2 |

所有错误以 `search-tracking: <原因>` 写到标准错误，不产生部分写入的 JSON。

## 4. 输出文件

| 文件 | 内容 |
|---|---|
| `result.json` | 主结果（见下节），保留题目要求的输入标识 `case_id` 与全部结果字段 |
| `state.json` | 最终快照，可直接作为下一份输入的 `snapshot` |
| `ledger.json` | 逐记录处置台账（与 `result.ledger` 相同） |
| `reminders.json` | 提醒列表（与 `result.reminders` 相同） |
| `digests.json` | 每窗口摘要汇总（投递、顺延、抑制计数、状态） |
| `summary.json` | 简洁摘要（状态、计数、窗口、说明、不确定性概览、`quality`） |
| `files.json` | 上述六个文件的文件名 → SHA-256 |

### 4.1 `result.json` 字段

- `case_id`：输入标识；`skill`：`{name, version}`。
- `status`：`complete` 或 `partial`；`status_notes`：说明列表（`no_previous_snapshot`、`timezone_applied`、`partial_windows`、`undated_needs_review`、`metadata_conflicts`、`empty_windows`、`recovered_sources`、`late_indexed`、`timezone_fallback`、`round_import_anchor`、`subscription_paused`、`no_records_extracted` 等）。
- `has_new`：本批是否产生新提醒。
- `subscription`：生效配置回显（topic、include_terms、exclude_terms、require_topic_match、sources、strict_sources、paused、timezone、schedule、max_items、notify_* 等）；`paused` 为真时不投递任何提醒（处置 `suppressed_subscription_paused`）。
- `input`：`mode`（rounds / windows / assigned / single）、`snapshot_mode`（empty / state / works-map / record-list）、`rounds` 轮次数、`inherited_work_ids`（从快照带入的既有作品号，本轮的追溯检查对它们豁免）、`queries_detected`、`reference_edges_detected`。
- `windows[]`：`window_id`、`round_id`、`start`/`end`（UTC）、`local_start`/`local_end`、`declared`、`status`、`sources_ok`、`sources_failed`、`sources_recovered`、`pending_sources`、`notes`。
- `digests[]`：`window_id`、`round_id`、`start`/`end`、`status`、`delivered`（工作号列表）、`deferred`（列表）、`needs_review`、`suppressed` 与 `suppressed_counts`、`counts`、`notes`（空窗口 `empty_digest`、顺延提示等）。
- `reminders[]`：`delivery_key`、`delivery_revision`、`window_id`、`work_id`、`change_kinds`、`primary_kind`、`priority`、`reason`、`title`、`doi`、`arxiv`、`pmid`、`pmcid`、`venue`、`posted_day`、`published_day`、`version_label`、`work_status`、`identity_confidence`、`relevance`、`sources`、`refs`、`flags`（`late_indexed`、`late_lag_days`、`recovered`、`recovered_from`、`source_failed_now`）、`evidence`（记录摘要、版本指纹、窗口、快照归属与吸收情况）；顺延项另有 `carried_over: true` 与 `since_window`。
- `ledger[]`：`ref`、`window_id`、`source`、`title`、`doi`、`arxiv`、`pmid`、`pmcid`、`posted_day`、`published_day`、`indexed_utc`、`indexed_from`、`label`、`version`、`notice_kind`、`anchor`、`issues`、`keys`、`disposition`、`reason`、`work_id`、`role`、`late_indexed`、`recovered`/`recovered_from`、`delivery_key`（已投递时）；积压记录 `out_of_window_past` 另有 `unseen_backlog`。
- `works[]`：`work_id`、`doi`、`arxiv`、`pmid`、`pmcid`、`title`、`title_key`、`authors`、`author_count`、`venue`、`posted_day`/`published_day`/`updated_day`、`version_label`、`version`、`versions`（指纹与版本条目）、`work_status`、`keys`、`sources`、`first_seen_window`、`notified`、`notice_refs`、`relevance`、`conflicts`、`identity_confidence`、`latest_indexed_utc`。
- `state`：下一次运行的快照（见 rules.md 第 10 节）。
- `queries[]`：识别到的查询（`query`、`terms`、`scope` 及可选 `round_id`/`window_id`/`source`）；无显式查询时为以主题词构造的回退条目。
- `reference_graph`：`edge_count`、`edges`（`from_work`、`from_ref`、`target`，按来源作品与目标键排序、最多 400 条）、`input_summary`（输入引用图的键名/类型/规模）、`input`（保留的输入引用图，过大时仅摘要）、`note`。
- `source_coverage`：按规范化来源名汇总 `records`、`notified`、`suppressed`、`out_of_window`、`needs_review`、`windows_failed`、`recovered`、`watermark`；包含窗口计划中失败的来源；仅反映输入给出的来源，不声称在线覆盖。
- `quality`：`invariants_ok`、`invariant_failures`（最多 20 条）、`checks`（`windows_contiguous`、`ledger_refs_unique`、`delivery_keys_unique`、`records_accounted`、`works_traceable`、`reference_edges_traceable`；被吸收的快照作品号经 `ledger[]` 与已投递记录追溯）、`dedup_keys` 计数与说明。
- `candidates[]`：本次触达作品的候选清单（`rank`、`work_id`、`decision`、`window_id`、题名/DOI/arXiv/PMID/PMCID/作者/期刊/日期/版本标签/状态/置信度、`relevance` 权重计数（不含 `terms` 明细）、`authors` 最多 5 个姓氏与 `author_count`、`reference_count`（有时）、`sources`、`refs`、`disposition_counts`、`notified`；投递/顺延项另带 `delivery_key`，投递/顺延/抑制项另带 `priority`、`change_kinds`）。
- `evidence`：紧凑索引。`records`（引用号 → `source`、`window_id`、`indexed_utc`、`indexed_from`、`published_day`、`posted_day`、`disposition`、`reason`、`work_id`；完整题名/标识/去重键见 `ledger[]` 同一 `ref`）、`reminders`（投递键 → `work_id`、`window_id`、`refs`；完整证据见 `reminders[].evidence`）、`rules`（窗口区间/定锚/去重键/时区、`query_log` 与 `reference_scope` 仅输入元数据声明及 `record_detail`、`reminder_detail` 指向说明）。
- `omissions`：`out_of_window_past`、`out_of_window_future`、`needs_review`、`excluded_unsubscribed`、`suppressed_counts`、`deferred_digest_cap`、`pending_sources`、`not_covered`。
- `limitations`：限制声明列表（含离线来源覆盖、查询与引用仅来自输入元数据、标记抽取启发式、预印本默认关闭、相关性词面打分等说明）；`contract`（仅当输入声明输出契约时）：`declared_fields`、`present_fields`、`auto_filled_aliases`、`unfilled_fields`（`optional`/`optional_fields`/`extras`/`bonus` 下的可选字段不要求补齐；嵌套规格对象跳过 `type`/`description`/`spec` 等说明键，精确别名未命中时做保守模糊匹配）。
- `uncertainty`：见 rules.md 第 11 节；`counts`：`rounds_processed`、`raw_records`、`works_total`、`delivered_reminders`、`suppressed_works`、`deferred`、`needs_review`、`revision_base`（快照带入的修订基数）、`status_counts`、`per_window`；`history[]`：每窗口的轮次、窗口、记录数、投递数、状态、快照修订号。

### 4.2 逐记录处置取值

`notified_new_work`、`notified_published_version`、`notified_revision`、`notified_retraction`、`notified_correction`、`notified_concern`、`notified_metadata_update`、`merged_duplicate`、`deferred_digest_cap`、`needs_review`、`out_of_window_past`、`out_of_window_future`、`excluded_unsubscribed`、`suppressed_duplicate`、`suppressed_metadata_only`、`suppressed_preprint_of_known_published`、`suppressed_already_retracted`、`suppressed_notice_target_missing`、`suppressed_excluded_term`、`suppressed_low_relevance`、`suppressed_already_delivered`、`suppressed_preprint_notify_disabled`、`suppressed_retraction_notify_disabled`、`suppressed_correction_notify_disabled`、`suppressed_version_notify_disabled`、`suppressed_digest_only`、`suppressed_subscription_paused`、`suppressed_unknown`。

## 5. 最小虚构示例（输入与示意输出）

输入 `mini_case.json`（虚构）：

```json
{
  "case_id": "fictional-mini-001",
  "subscription": {"topic": "lithium interphase", "timezone": "+08:00"},
  "rounds": [
    {"round_id": "R1", "window_id": "W1",
     "window": {"start": "2025-04-01T00:00:00+08:00", "end": "2025-04-08T00:00:00+08:00"},
     "records": [
       {"DOI": "10.5555/fict.0001", "title": ["Fictional lithium interphase study"],
        "author": [{"family": "Doe", "given": "A"}], "container-title": ["Fictional Journal"],
        "published": "2025-04-02", "created": "2025-04-03T09:00:00+08:00", "type": "journal-article"}
     ]}
  ]
}
```

调用：

```bash
python3 -B /skills/weekly-skill/scripts/tracking.py run mini_case.json /tmp/mini-out --result /tmp/mini-out/result.json
```

示意输出（示例，非正式结果；节选）：

```json
{
  "case_id": "fictional-mini-001",
  "status": "complete",
  "has_new": true,
  "counts": {"delivered_reminders": 1, "raw_records": 1, "rounds_processed": 1},
  "reminders": [{"window_id": "W1", "change_kinds": ["new_work"], "doi": "10.5555/fict.0001",
                 "title": "Fictional lithium interphase study", "refs": ["R0001"]}],
  "ledger": [{"ref": "R0001", "disposition": "notified_new_work", "doi": "10.5555/fict.0001"}],
  "uncertainty": {"identity_confidence": {"high": 1}}
}
```

## 6. 输出契约补全

若 `/input/case.json` 或 `task.md` 的 `output_contract` 还要求额外键（例如 `candidates`、`evidence`、`limitations`、`status_notes` 之外的题面专用字段）：

1. 先用 `run ... --result /app/output/result.json` 生成主结果（紧凑单行 JSON），保留上述所有字段与 `case_id`；若输入声明了 `output_contract`/`required_fields`/`output_fields`，程序已自动补齐同名字段与常见别名（`new_items`/`new_papers`/`new_publications`/`changed_items`/`updated_items`→`candidates`；`query_log`/`search_queries`/`query_plan`/`queries_used`/`search_log`→`queries`；`references`/`citation_graph`/`reference_edges`/`reference_records`/`citations`/`reference_metadata`→`reference_graph`；`source_summary`/`sources_summary`/`source_status`/`sources`/`source_snapshots`→`source_coverage`；`quality_checks`/`quality_report`/`checks`/`validation`/`self_check`→`quality`；`optional`/`optional_fields`/`extras`/`bonus` 下的可选字段除外），嵌套规格中跳过 `type`/`description`/`spec` 等说明键并接受 `name`/`field`/`key`/`id`/`path` 描述；无法精确匹配时按规范化键名做保守模糊匹配，并在 `result.contract` 中列出 `unfilled_fields`。
2. 只需把 `contract.unfilled_fields` 里仍缺的题面字段追加进同一个 `result.json`：候选/新增清单取 `reminders` 与 `works`（附 `ledger` 中的处置与引用号作为证据）；筛选与排序依据取 `relevance`、`priority`、`change_kinds` 与 `evidence`；遗漏与未完成取 `uncertainty`、`ledger` 中的 `out_of_window_*`、`needs_review`、`suppressed_*` 与 `status_notes`；来源定位取 `ledger[].source`、`ref` 与 `evidence.records`。
3. 追加内容只允许来自实际运行输出与原输入记录，不得编写未出现的文献、数字或状态；字段名以题面为准。
4. 修改后重新核对 JSON 合法性；`verify` 以程序原始输出为准，追加字段前应先确认 `verify` 通过（可先把程序原始输出留在 `/app/work/tracking/`）。

## 7. 失败处理速查

- `search-tracking: missing input file: <path>` 或 `cannot read ...`：输入路径不存在或不可读；检查材料挂载位置。
- `search-tracking: invalid JSON in <path> at line ...` / `... must be a JSON object`：文件不可解析或顶层不是对象；修文件或提供合法 JSON。
- `search-tracking: window ...`：窗口起止缺失、无法解析、倒序或 `start >= end`；窗口间有间隙或重叠不报错，仅在 `status_notes` 记 `window_gap`/`window_overlap`。
- `search-tracking: output directory is not empty...` / `output directory not found`：输出目录非空时换空目录或确认后加 `--force`；`verify` 时目录不存在会直接报错。
- `search-tracking: outputs differ: [...]`：输出被修改或输入变化，重新运行生成到新目录再核对。
- 结果 `status: partial`：查看 `status_notes` 与 `uncertainty`（来源失败、无日期记录、缺失标识等），在交付文本中说明已完成与未完成部分；`quality.invariant_failures` 可定位不变式问题。
- 同目录 `.xml`/`.html`/`.htm` 引用损坏或不含可识别记录：不报错，保留原字符串；`inspect` 的 `warnings` 会提示未识别记录、未识别查询或预印本通知关闭。
