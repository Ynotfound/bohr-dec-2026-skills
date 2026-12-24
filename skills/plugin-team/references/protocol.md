# plugin-team 交接协议（plugin-team/handoff-v1）

本文件是 plugin-team 的文件级交接约定：工作区里有哪些文件、各字段含义、命令与选项、核对项与修订规则。所有 JSON 为 UTF-8、换行 LF、`ensure_ascii=false`、两空格缩进；脚本不写时间戳与随机数，所以相同输入重跑得到逐字节相同的文件。

## 1. 工作区

```
WS/
  batch.json               由 init 写出；之后只允许 revise 改变它
  workshop_log.json        交接日志（每次成功命令追加一行）
  out/01_screened_a.json   A 的筛选交接文件
  out/02_screened_b.json   B 的筛选交接文件
  out/03_disagreements.json
  out/03_disagreements.md
  out/04_final_decisions.json
  out/05_contribution_report.json
  out/06_verify_report.json
```

成员之间只通过这些文件交接；聊天记录不是流程的一部分。`WS` 可以直接放进同步盘或组内 git 仓库。

## 2. batch.json

`init WS --batch 材料.json --by A` 把材料标准化后写入 `WS/batch.json` 并在日志记一行。输入字段：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `batch_id` | 是 | 批次编号（非空字符串） |
| `records` | 是 | 记录列表；每条至少有唯一非空 `id`，可含 `title`、`abstract`、`year`、`venue`、`source` 等字段，缺省补空串/空值 |
| `criteria` | 否 | 纳入/排除标准。可为对象（`include`/`exclude`，字符串或列表）、字符串（视为纳入标准一条）或列表；缺失时为空列表 |
| `topic`、`note` 等 | 否 | 原样保留 |

输出 `batch.json` 字段：`protocol`、`kind="batch"`、`batch_id`、`version`（初始 1）、`topic`、`synthetic`、`note`、`criteria{include[], exclude[]}`、`records[]`、`withdrawn[]`、`revisions[]`。记录标准化后保证 `id`、`title`、`abstract` 为非空/空字符串、`year` 默认 null、`venue`/`type` 默认空串，其余字段原样保留。错误情形：批次文件缺失或非 UTF-8、非 JSON、缺 `batch_id`、`records` 非列表、记录缺 `id`、`id` 重复、工作区已初始化（已存在 `batch.json`）、目标目录非空且未初始化。

## 3. screen 输入

`screen WS --member A|B --input 文件 [--round initial|supplement] [--session 名称]`

- **JSON**：对象 `{"member": 可选, "batch_id": 可选, "decisions": [...]}`，或直接给 `decisions` 列表，或单个决定对象；每个决定含 `id`、`decision`、`reason`（可空，但会警告）、可选 `note`。若文件带 `member` 或 `batch_id`，必须与 `--member`、当前批次一致。
- **CSV**：表头 `id,decision,reason`（列名大小写不敏感、允许前后空白，允许额外列与 BOM，UTF-8）；每行一个决定；`reason` 内的逗号/引号按标准 CSV 解析。
- **决定值**：`include`/`exclude`/`uncertain`；别名 `保留`、`纳入` → include，`排除` → exclude，`待议`、`不确定` → uncertain。其他值报错（注意：`待定`、`暂缓` 是裁定阶段 `final` 的别名，不是筛选决定值）。
- 错误：文件不存在、非 UTF-8、非 JSON、CSV 表头缺少三列之一、未知 `id`、同一文件内 `id` 重复、决定值无效、`member`/`batch_id` 不一致、`--round` 非 `initial`/`supplement`。

### 标准化后的 01/02 文件

字段：`protocol`、`kind="screened"`、`member`、`batch_id`、`batch_sha256`、`batch_version`、`decisions[]`（按材料记录顺序，每条 `id`、`decision`、`reason`、`note`、`round`、`source_file`、`seq`）、`counts{total, screened, include, exclude, uncertain, stale, not_screened}`、`not_screened_ids[]`、`stale[]`、`archived[]`、`history[]`、`rounds[]`、`warnings[]`。

- `rounds[]`：每轮 `{seq, round, source_file, source_sha256, decisions_submitted, imported, replaced, rescreened, kept, warnings}`，只记文件名；`kept` 为内容与在效决定相同而未改动的条数。
- `history[]`：逐条记 `{id, action, previous, current, source_file, source_sha256, seq}`（`previous`/`current` 为 `{decision, reason}`，首次导入时 `previous` 为 null）；`action` 为 `import`（首次导入）、`replace`（同一 id 已有在效决定且决定或理由改变）、`rescreen`（复筛此前被标记失效的条目）。内容未变的条目只计入 `kept`，不写历史。
- 若本次输入与上一轮的 `round`、文件哈希完全相同且所有决定未变，整次调用不写入任何文件、不追加日志，返回 `unchanged: true`。
- 未提交的条目留在 `not_screened_ids` 并在 `warnings` 写 `not_screened:<id>`；缺理由写 `missing_reason:<id>`（决定仍被接受）；修订后尚未复筛写 `awaiting_rescreen:<ids>`。
- 日志：`screen` 每次实际写入追加一行，`inputs` 为提交文件的文件名与哈希，`outputs` 为更新后的 01/02 文件。

## 4. 合并与分歧清单（merge）

`merge WS --by A|B [--session 名称]` 读取 `batch.json` 与两份筛选文件，按 `id` 对齐，写出 `out/03_disagreements.json` 与 `.md`。

### 状态

| 状态 | 含义 |
| --- | --- |
| `agree_include` / `agree_exclude` / `agree_uncertain` | 双方决定相同（consensus） |
| `disagree` | 双方决定不同 |
| `missing_a` / `missing_b` | 仅 B / 仅 A 已提交该条 |
| `missing_both` | 双方都还没筛 |

`agreed = agree_include + agree_exclude`（只有共同保留、共同排除算达成共识）；`needs_discussion = records - agreed`，等于 `disagree + agree_uncertain + missing_a + missing_b + missing_both`。两份记录都标为待议（`agree_uncertain`）虽不算分歧，但仍进入讨论清单，需要成员给出最终去向。`both_screened = agreed + agree_uncertain + disagree`。

### 03_disagreements.json

字段：`protocol`、`kind="disagreements"`、`batch_id`、`batch_sha256`、`batch_version`、`seq`、`criteria`、`screening{a_screened, b_screened, a_stale[], b_stale[]}`、`based_on{a:{file,sha256}, b:{file,sha256}}`、`status_by_id`、`counts{records, agree_include, agree_exclude, agree_uncertain, disagree, missing_a, missing_b, missing_both, agreed, needs_discussion}`、`agreement{both_screened, agreed, raw_rate, cohen_kappa_include_vs_not, definition}`、`items[]`、`agreed_include_ids[]`、`agreed_exclude_ids[]`、`warnings[]`（如有待讨论项写 `needs_discussion:<n>`，有待重筛写 `stale_a:<ids>` / `stale_b:<ids>`）。

- `items[]` 仅包含非共识条目（`disagree`、`agree_uncertain`、`missing_a`、`missing_b`、`missing_both`），按材料顺序：`{id, status, title, year, venue, abstract, a:{decision, reason}|null, b:{decision, reason}|null, missing, stale:{a, b}, prompt}`。`missing` 为 `"A"`、`"B"`、`"A,B"` 或 null；`prompt` 是面向讨论的提示语（例如「A 判保留，B 判排除：请对照摘要、纳排标准与双方理由讨论，由一位成员用 resolve 记录最终决定、依据与裁定人。」）。
- `agreement`：`both_screened` 见上；`raw_rate = agreed / both_screened`（四位小数，分母 0 时为 null）；`cohen_kappa_include_vs_not` 把「保留」记为 1、其余（排除/待议）记为 0，仅用两方均已筛的条目计算，`pe >= 1`（两边全为同一类）时记 null。

### 03_disagreements.md

人读版本，固定结构：标题与批次/版本/哈希、两位成员已筛数与各状态计数、一致率与 kappa、纳入/排除标准、`## 需讨论条目（n）`（逐条 `### n. <id> · <状态中文>`：意见不同 / 两人都标为待议 / A 尚未筛选 / B 尚未筛选 / 两人都尚未筛选；列出标题、年份/来源、**摘要**、A 的决定与理由、B 的决定与理由、讨论提示、裁定记录指向 04 文件）、`---` 之后一行「一致条目（不展开理由）: 共同保留 …；共同排除 …」。一致条目只出现编号，不展开摘要与理由。

## 5. 裁定（resolve）与定稿（finalize）

`resolve WS --member A|B --input 裁定.json [--session 名称]`，输入 `{"resolutions": [{id, final, rationale, evidence?}, ...], "batch_id": 可选, "note": 可选}`（也接受直接给 `resolutions` 列表）。

- 只允许裁定当前状态为 `disagree` 与 `agree_uncertain` 的条目；对 `agree_include`/`agree_exclude` 报错「不能用 resolve 覆盖共识」；对 `missing_a`/`missing_b`/`missing_both` 报错「请先补筛」；若 03 清单绑定的是旧批次或旧筛选文件哈希，报错「分歧清单已过期：请先重新运行 merge 再 resolve」；未知 id、重复 id、`final` 无效、缺少 `rationale`、`batch_id` 不一致均报错。任何一条有错则整次调用不写入。
- `final` 取 `include`/`exclude`/`defer`；别名 `保留`、`纳入` → include，`排除` → exclude，`暂缓`、`待定`、`未决` → defer。
- `outcome_vs_initial`：`defer` 记为 `deferred`；其余直接比较最终去向与双方当时的在效决定——等于双方记为 `matches_both`，仅等于 A 记 `matches_a`，仅等于 B 记 `matches_b`，都不等记 `matches_neither`（某方当时未筛则该方不参与匹配；`agree_uncertain` 的双方原决定为待议，裁定为保留/排除时通常为 `matches_neither`）。
- 同一 id 再次 resolve：替换当前裁定，旧裁定压入该条的 `history[]` 并记 `replaced_at_seq`（新裁定在日志中的序号），历史按时间顺序累计保留。
- 每次 resolve 会先整理既有裁定：若某条的合并状态已不再是 `disagree`/`agree_uncertain`（变为共识、缺一侧或不在批次），其旧裁定移入 `stale_resolutions[]`（带 `stale_reason`，如 `status_now:agree_include`、`not_in_batch`）并在输出 `archived_resolutions` 中报告。
- 每次成功的 `resolve` 追加一行日志（`inputs` 含裁定文件名与哈希、03 清单引用，`outputs` 为 04 文件），并在导入时立即写出更新后的 04。

`finalize WS --by A|B [--session 名称]` 要求 03 清单不过期、已存在 04（由 `resolve` 写出，无分歧时可提交空的 `resolutions`）、且 04 中所有在效裁定对应当前仍为 `disagree` 或 `agree_uncertain`。尚有未裁定或 `defer` 条目时仍可定稿，但状态为 `needs_followup`。写出：

- `out/04_final_decisions.json`：`protocol`、`kind="final_decisions"`、`batch_id`、`batch_sha256`、`batch_version`、`seq`、`members`、`criteria`、`table[]`、`resolved_items[]`、`stale_resolutions[]`、`summary`、`note`。
  - `table[]` 按材料顺序，每条在效记录一行：`{id, title, status, a, b, final, source, pending_reason, adjudicator, rationale, evidence, outcome_vs_initial, resolution_seq}`。`final` 为 `include`/`exclude`/`deferred`/`undecided`；`source` 为 `agreed`（共同保留/共同排除，`outcome_vs_initial=matches_both`）、`adjudicated`、`deferred`、`pending`；`pending` 行的 `pending_reason`：缺一侧或双方未筛时为 `missing_a`/`missing_b`/`missing_both`，已两方筛选但未裁定（或原裁定已被整理失效）时为 `disagree_unresolved` 或 `agree_uncertain_unresolved`。`table` 只含当前在效记录（不包含已撤稿归档条目）。
  - `resolved_items[]`：当前有效裁定，含 `id`、`status_at_resolution`、`final`、`rationale`、`evidence`、`adjudicator`、`initial{a,b}`、`outcome_vs_initial`、`seq`、`history[]`。
  - `stale_resolutions[]`：因批次修订或状态变化失效的旧裁定（含 `id`、`final`、`adjudicator`、`rationale`、`seq`、`stale_reason` 等）。
  - `summary{records, final_include, final_exclude, deferred, pending, final_include_ids, final_exclude_ids, deferred_ids, pending_ids, status}`；`status` 为 `complete`（无 pending、无 deferred）或 `needs_followup`。
- `out/05_contribution_report.json`：`protocol`、`kind="contribution_report"`、`batch_id`、`batch_sha256`、`batch_version`、`seq`、`status`、`counts`（同 04 summary）、`merge_counts`、`agreement`、`members{A, B}`、`outcomes{matches_a, matches_b, matches_both, matches_neither, deferred}`、`resolved_total`、`stale_resolutions[]`、`disagreement_table[]`（每条分歧的 a/b 当前决定、最终决定、裁定人、依据、`outcome_vs_initial`）、`revisions[]`（批次修订摘要）、`handoff_chain[]`、`artifacts{}`、`note`。
  - `members[A|B]`：`decisions_in_force`、`include`、`exclude`、`uncertain`、`reasons_present`、`not_screened`、`stale`、`archived`、`initial_imported`（首轮 `rounds[0].imported`）、`rounds[]`、`history_counts{import, replace, rescreen}`、`adjudications`（当前有效裁定中该成员作为裁定人的条数）、`resolutions_favouring_own_initial`（`outcome_vs_initial` 为 `matches_a`/`matches_both`（A）或 `matches_b`/`matches_both`（B）的条数）、`resolved_includes_matching_own_include`（最终为 include 且该成员初始也判 include 的裁定条数）。
  - `handoff_chain` 等于截至定稿（含 finalize 本身）的交接日志条目序列；`artifacts{}` 给出 6 个产物（`batch.json`、01、02、03 JSON、03 MD、04）的 sha256。
  - 定稿日志行的 `outputs` 留空以避免循环哈希；04 的哈希记在该日志行的 `inputs` 中，05 的哈希记录在 06 与后续日志行中。

## 6. 手工跑通随附样例（材料一）

以下命令把 A、B 两个角色的交接逐步走一遍（用 git bash 或任意 POSIX shell；`S` 为 Skill 目录，`WS` 为空目录）：

```sh
S=skills/plugin-team
A=$S/assets/green_space
python3 -B "$S/scripts/cowork.py" init WS --batch "$A/batch.json" --by A --session 0-setup
python3 -B "$S/scripts/cowork.py" screen WS --member A --input "$A/screen_a.json" --session 1-round1
python3 -B "$S/scripts/cowork.py" screen WS --member B --input "$A/screen_b.json" --session 1-round1
python3 -B "$S/scripts/cowork.py" merge WS --by B --session 1-round1
# 此时 03 清单有 GS-004、GS-008 分歧与 GS-012（B 未筛）；B 补筛后重新合并
python3 -B "$S/scripts/cowork.py" screen WS --member B --input "$A/screen_b_supplement.json" --round supplement --session 2-b-supplement
python3 -B "$S/scripts/cowork.py" merge WS --by B --session 2-after-supplement
python3 -B "$S/scripts/cowork.py" resolve WS --member B --input "$A/resolutions.json" --session 3-discuss
python3 -B "$S/scripts/cowork.py" finalize WS --by A --session 4-confirm
python3 -B "$S/scripts/cowork.py" verify WS
# 材料修订（版本 1 -> 2）：旧决定与旧裁定按字段失效
python3 -B "$S/scripts/cowork.py" revise WS --input "$A/patch_v2.json" --by A --session 5-revise
python3 -B "$S/scripts/cowork.py" screen WS --member A --input "$A/screen_a_rescreen_v2.json" --round supplement --session 6-rescreen
python3 -B "$S/scripts/cowork.py" screen WS --member B --input "$A/screen_b_rescreen_v2.json" --round supplement --session 6-rescreen
python3 -B "$S/scripts/cowork.py" merge WS --by B --session 6-merge
python3 -B "$S/scripts/cowork.py" resolve WS --member B --input "$A/resolutions_v2.json" --session 7-adjudicate
python3 -B "$S/scripts/cowork.py" finalize WS --by A --session 8-confirm
python3 -B "$S/scripts/cowork.py" verify WS
```

换材料样例（材料二，B 用 CSV）：把 `$A` 换为 `$S/assets/other_domain`，输入依次为 `batch.json`、`screen_a.json`、`screen_b.csv`、`resolutions.json`，对应 `init`、`screen A`、`screen B`、`merge`、`resolve --member B`、`finalize`、`verify`。

## 7. revise（材料修订）

`revise WS --input 修订单.json --by A|B [--session 名称]`。修订单字段：

| 字段 | 说明 |
| --- | --- |
| `target_batch_id` | 可选；若给出必须等于当前 `batch_id` |
| `new_batch_id` | 可选；缺省为 `<当前>-r<新版本号>`；不能与当前相同 |
| `note` | 可选，修订说明，写入修订记录 |
| `added[]` | 新增记录（完整字段，`id` 不得与在效或已撤稿记录重复） |
| `updated[]` | `{id, fields{...}}`；`fields` 非空且不得改 `id`；至少一个字段值确实变化 |
| `withdrawn[]` | 撤稿记录 id 列表；不存在或与 `updated` 冲突则报错 |

整次修订必须至少产生一处有效变化，否则报错且不写入。生效后：

- `batch.json` 的 `version` 加 1，`batch_id` 更新，`withdrawn[]` 追加撤回记录（保留完整旧字段、撤稿说明与撤稿版本号），`revisions[]` 追加 `{version, parent_batch_id, parent_sha256, patch_file, patch_sha256, note, seq, added_ids, updated[{id, changed_fields, note}], withdrawn[{id, note}], needs_rescreen_ids}`。
- 对双方筛选文件：被 `updated` 记录的旧决定移入 `stale[]`（带 `changed_fields`、`version` 与 `stale_reason`，如 `batch 修订 v2: abstract 变更`），被 `withdrawn` 记录的旧决定移入 `archived[]`（保留原决定与理由、版本号与 `note: "withdrawn"`）；`history[]` 不追加记录；`decisions`、`counts`、`not_screened_ids`、`warnings`（`awaiting_rescreen:<ids>`、`not_screened:<ids>`）按新批次重算。`needs_rescreen_ids = added_ids + updated_ids`。
- 对 04：revise 总是写出与新批次绑定的 04。仍为 `disagree`/`agree_uncertain` 且条目未被更新/撤稿的裁定保留（`resolved_items`）；涉及被更新条目的旧裁定移入 `stale_resolutions[]`（`stale_reason` 如 `batch 修订 v2: abstract 变更，需复筛后重新裁定`），涉及被撤稿条目的移入 `stale_resolutions[]`（`batch 修订 v2: 已撤稿/移除`），旧裁定带 `version` 与 `stale_seq`；`table` 与 `summary` 按新批次与保留裁定重算，新增/更新/漏筛条目列为 pending。若修订前尚未定稿（无 04），写出的 04 无裁定，仅反映新批次的 pending 状态。
- 03 文件不清空，但绑定的是旧批次与旧筛选哈希；在双方复筛并重新 `merge` 之前，`verify` 会以 `merge_recomputed` 等关键项失败，`workflow_complete` 也会因存在待重筛条目而不通过，提醒必须重走 `merge -> resolve -> finalize -> verify`。
- 修订成功追加一行 `revise` 日志：`inputs` 为补丁文件名与哈希及旧 `batch.json` 引用，`outputs` 列出新 `batch.json`、01、02 与 04。

主要报错：`target_batch_id` 与当前不一致、`new_batch_id` 与当前相同、`added` 编号已存在/重复、`updated` 编号不存在/重复/`fields` 非对象或为空/修改 `id`、`title`/`abstract` 非字符串、`withdrawn` 编号不存在或重复或与 `updated` 冲突、整单无有效变化。错误一次性列出（最多显示 5 条）且不写入。

## 8. verify 的 9 项检查

`verify WS [--no-write]` 重新读取工作区并独立重算，结果写入 `out/06_verify_report.json`（`--no-write` 只打印不落盘）。字段：`protocol`、`kind="verify_report"`、`batch_id`、`batch_sha256`、`batch_version`、`ok`、`workflow_status`、`passed`、`failed`、`checks[{name, ok, critical, detail}]`、`artifacts{}`。

| 检查 | 关键 | 内容 |
| --- | --- | --- |
| `screen_a_integrity` | 是 | `01_screened_a.json` 存在、是合法 screened 对象、`member=A`、`batch_id`/`batch_sha256` 与当前批次一致、决定编号无重复且都在批次内、决定值合法、决定顺序与批次顺序一致、同一编号不同时处于在效与 `stale`、按决定重算的 `counts` 与 `not_screened_ids` 与文件记录一致 |
| `screen_b_integrity` | 是 | 同上，针对 `02_screened_b.json` |
| `merge_recomputed` | 是 | 由批次与两份筛选重算合并，要求与 `03_disagreements.json` 的 `counts`、`agreement`、`status_by_id`、`items`、`agreed_include_ids`/`agreed_exclude_ids` 一致，`batch_id`/`batch_sha256`/`based_on` 为当前批次与当前筛选文件哈希；`03_disagreements.md` 存在且各非共识条目都有 `### ` 小节 |
| `resolutions_valid` | 是 | `04` 存在、批次哈希一致；`resolved_items` 无重复编号且都在批次内、对应当前状态为 `disagree`/`agree_uncertain`、`final` 合法、`rationale` 非空、`adjudicator` 为 A/B、`outcome_vs_initial` 与 `initial` 与当前筛选意见可复算；`stale_resolutions` 每条带非空 `stale_reason` |
| `final_table_recomputed` | 是 | 由批次、合并与裁定重算 `table` 与 `summary`，与 `04` 完全一致 |
| `contributions_recomputed` | 是 | 由各产物重算 `05_contribution_report.json` 的 `counts`、`merge_counts`、`agreement`、`members`、`outcomes`、`resolved_total`、`stale_resolutions`、`disagreement_table`、`batch` 链、`handoff_chain`（等于当前日志导出）与 `artifacts` 哈希（6 个文件），与文件一致 |
| `artifact_hashes` | 是 | 取 `workshop_log.json` 中每个文件最后一次记录的 sha256，核对 6 个产物（`batch.json`、01、02、03 JSON、03 MD、04）的当前字节 |
| `ledger_integrity` | 是 | `workshop_log.json` 非空、首条动作是 `init`、`seq` 从 1 连续、`actor` 为 A/B/shared、每条 `inputs`/`outputs` 为列表且 `summary` 为对象 |
| `workflow_complete` | 否 | 04 存在、`summary.status == "complete"`（无 pending、无 deferred）且双方筛选文件均无待重筛条目 |

`ok` 仅由 8 项关键检查决定；`passed`/`failed` 为关键检查的通过/失败数；`workflow_status` 为 `complete` 或 `needs_followup`。`06_verify_report.json` 的 `artifacts{}` 给出 7 个产物（上述 6 个加 05）的 sha256，不存在时为 null。退出码：`ok=true` 为 0，`ok=false` 为 1，输入/流程错误为 2。

## 9. 日志与 honesty

`workshop_log.json`：`{protocol, kind="workshop_log", entries[]}`，每条 `{seq, action, actor, session, inputs[{file, sha256}], outputs[{file, sha256}], summary}`。`action` 取 `init`、`screen`、`merge`、`resolve`、`finalize`、`revise`；`actor` 为 `A`、`B` 或 `shared`（`merge` 的 `--by`）。脚本不校验 `session` 的真实含义，它只是成员标注的会话名，用于事后阅读交接过程。

随附的 `assets/workshop/workshop_log_v1.json` 与 `workshop_log_v2.json` 是作者按 A/B 两角色在自造样例上自测产生的日志，不是真实合作者的使用记录。
