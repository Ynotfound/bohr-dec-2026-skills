# 输出契约与字段映射

`result.json` 由 `scripts/synth.py run <case.json> <out.json>` 生成，UTF-8 无 BOM，换行 `\n`，键顺序固定。

## 顶层字段

| 字段 | 含义 |
| --- | --- |
| `case_id` | 原样保留输入标识；输入无此字段时为 `unknown` 并在 changes 记录 |
| `status` | `complete`（全部子问题有证据、无失败来源、无冲突且无空白）/`partial`（有结果但有冲突或空白或失败来源）/`insufficient`（无任何可用证据） |
| `research_question` | 输入问题原文与抽取出的范围槽位 |
| `output_contract` | 原 `output_contract` 的深拷贝；额外在顶层按字段名平铺保留（见下） |
| `decomposition` | `sub_questions[]`、`slots`、`assumptions[]` |
| `search_plan` | `queries[]`、`waves[]`、`stop_conditions[]`、`budget` |
| `tool_ledger` | `steps[]`（step_id/tool/inputs/outputs/status/retry_of）与 `ingested_log` |
| `evidence_matrix` | `evidence[]`（EV-001…）、`excluded[]` |
| `conflicts` | `conflict_id`、`kind`、`evidence_ids`、`scope_factors`、`handling` |
| `synthesis` | `claims[]`、`summary`、`facet_coverage` |
| `gaps` | `gap_id`、`sub_question_id`、`type`、`basis`、`counts` |
| `uncertainty` | `cannot_determine[]`、`limitations[]`、`failed_sources[]`、`assumptions[]` |
| `verification` | `verify` 摘要：`ok`、检查计数与失败项 |
| `changes` | 读取、缺省、覆盖、降级等变更记录 |

## 原契约字段保留规则

1. 若 `output_contract` 是对象：逐键保留原值（标量/列表/嵌套对象不改写）；这些键同时平铺到顶层，若与保留字段同名则以 `contract_` 前缀另存，原对象仍在 `output_contract` 中。
2. 若对象中存在 `required` / `required_fields` / `fields` 的字符串数组，把其中尚未出现的名字补为 `null` 并在 `uncertainty.missing_contract_fields` 登记。
3. 若 `output_contract` 是字符串或数组，原样保存在 `output_contract`，数组中的字段名同样补为 `null`。
4. 输入 `case.json` 的 `case_id`（或 `id/caseId/challenge_id`）永远写入顶层 `case_id`。

## ID 命名

- 来源：`S1..Sn`（保留原始 `id` 于 `orig_id`）；段落：`S1P2`（或原 `segment_id`，`locator` 保留 page/section/para）。
- 子问题 `SQ1..`；检索式 `Q1..`；工具步骤 `T01..`；证据 `EV-001..`；冲突 `CF-001..`；结论 `CL-001..`；空白 `GAP-001..`。
- 排序：证据按来源顺序、段内字符偏移升序；结论按子问题编号；冲突按最小证据序号。

## verify 检查项

`verify <result.json> --case <case.json>` 独立读取两份文件并核对：

1. `case_id` 与输入一致；`output_contract` 原键全部存在且值未变，平铺键存在。
2. 每条证据的 `quote` 在对应段落文本的 `[char_start, char_end)` 处逐字一致。
3. 每条证据的 `sub_question_ids` 均存在；每条结论的 `evidence_ids` 非空且存在（`insufficient_evidence` 除外）。
4. 每个冲突组至少两条证据、方向或数值确实不相容；冲突证据全部在矩阵中。
5. 每个空白有 `counts` 与 `basis`；`status` 与规则一致。
6. 六类要点 `facet_coverage` 全为真才可 `complete`。

失败项写入 `verification.errors`，退出码 1。
