# 输出契约与字段映射

`result.json` 由 `scripts/synth.py run [<case.json> <out.json>]` 生成（默认 `/input/case.json` → `/app/output/result.json`，可用 `RS_CASE`/`RS_OUT` 覆盖），UTF-8 无 BOM，换行 `\n`，键顺序固定，脚本版本 `research-synthesis/1.1`。

## 顶层字段

| 字段 | 含义 |
| --- | --- |
| `case_id` | 原样保留输入标识；正常路径缺此字段时为 `unknown` 并在 changes 记录；兜底模式下取输入对象里的 `case_id/caseId/id/challenge_id/slug/record_id`，仍取不到则用输入文件名去扩展名 |
| `status` | `complete`（全部子问题有证据、无失败来源、无冲突且无空白）/`partial`（有结果但有冲突或空白或失败来源）/`insufficient`（无任何可用证据，或兜底结果） |
| `research_question` | 输入问题原文与抽取出的范围槽位 |
| `output_contract` | 原 `output_contract` 的深拷贝；额外在顶层按字段名平铺保留（见下） |
| `decomposition` | `sub_questions[]`、`slots`、`assumptions[]` |
| `search_plan` | `queries[]`、`waves[]`、`stop_conditions[]`、`budget`（默认 `max_candidates=120`） |
| `tool_ledger` | `steps[]`（step_id/tool/inputs/outputs/status/retry_of）与 `ingested_log`；含 `case.load`、`source.dedup`、`source.fetch`、`source.screen` 等步骤 |
| `evidence_matrix` | `evidence[]`（EV-001…）、`excluded[]`（规则排除 EXC/INC 与重复记录 `DUP`） |
| `conflicts` | `conflict_id`、`kind`、`metric_family`、`evidence_ids`、`supporting[]`、`contradicting[]`、`scope_factors`、`handling` |
| `synthesis` | `claims[]`、`summary`、`epistemic_breakdown`、`facet_coverage`、`boundary_notes` |
| `gaps` | `gap_id`、`sub_question_id`、`type`、`basis`、`counts` |
| `uncertainty` | `cannot_determine[]`、`limitations[]`、`failed_sources[]`、`assumptions[]`、`missing_contract_fields[]`、`conflict_ids[]`、`duplicate_records[]` |
| `verification` | `verify` 摘要：`ok`、检查计数与失败项 |
| `changes` | 读取、缺省、覆盖、去重、降级等变更记录 |
| `error` | 仅兜底结果出现：`{type, message}`（正常结果不含该键） |

## 原契约字段保留规则

1. 若 `output_contract` 是对象：逐键保留原值（标量/列表/嵌套对象不改写）；这些键同时平铺到顶层，若与保留字段同名则以 `contract_` 前缀另存，原对象仍在 `output_contract` 中。
2. 若对象中存在 `required` / `required_fields` / `fields` 的字符串数组，把其中尚未出现的名字补为 `null` 并在 `uncertainty.missing_contract_fields` 登记。
3. 若 `output_contract` 是字符串或数组，原样保存在 `output_contract`，数组中的字段名同样补为 `null`。
4. 输入 `case.json` 的 `case_id`（或 `id/caseId/challenge_id`）永远写入顶层 `case_id`。
5. 兜底结果同样执行以上 1–4（`output_contract` 缺失/非对象时为空对象 `{}`），契约字段不因运行失败而丢失。

## 重复记录（`duplicate_records` 与 `DUP`）

去重在 `case.load` 之后、筛选之前进行，键为：DOI（忽略 `https://doi.org/`、`doi:` 前缀与大小写）、PMID、PMCID、arXiv、规范化「标题+年份」（去标点/空白、≥12 字符）、归一化全文 SHA-256（≥120 字符；NFKC、小写、空白折叠）。首次出现者保留；后续记录：

- `evidence_matrix.excluded[]` 增加 `{source_id, orig_id, title, year, reasons: [{rule_id: "DUP", field: "duplicate_record", op: "same_as", value: <首次出现的 source_id>, reason: "duplicate of S1 (matched_on=doi)"}]}`；
- `uncertainty.duplicate_records[]` 增加 `{source_id, orig_id, title, year, duplicate_of, duplicate_of_orig_id, matched_on, segment_ids}`；
- `tool_ledger.steps[]` 增加一步 `tool: "source.dedup"`；`uncertainty.limitations[]` 增加 `type: "duplicate_records_removed"`；`changes[]` 与 `synthesis.summary` 注明；
- 不产生任何证据行，也不被结论/冲突引用；`compare` 以 `duplicate_records_excluded` 单独计数（规则排除只计 `out_of_scope_sources_excluded`）。

## ID 命名

- 来源：`S1..Sn`（保留原始 `id` 于 `orig_id`）；段落：`S1P2`（或原 `segment_id`，`locator` 保留 page/section/para）。
- 子问题 `SQ1..`；检索式 `Q1..`；工具步骤 `T01..`；证据 `EV-001..`；冲突 `CF-001..`；结论 `CL-001..`；空白 `GAP-001..`。
- 排序：证据按来源顺序、段内字符偏移升序；结论按子问题编号；冲突按最小证据序号。

## 兜底结果（fallback）

当 `run` 在写出正常结果前遇到任何异常（坏 JSON、非对象、缺 question、文件不存在、非 UTF-8 或未预期错误），仍写出完整骨架并**退出码 0**：

- `status: "insufficient"`，`error: {type, message}`（message 已遮蔽本机路径），`verification: {ok: false, errors: ["run failed: …"], checks: 0, …}`；
- `research_question.text` 为空串；`decomposition.sub_questions` 为空；`evidence_matrix.evidence` 与 `conflicts` 为空；`synthesis.claims` 为空、`summary` 说明运行早期失败；
- `tool_ledger.steps` 仅一条失败的 `case.load` 步骤，`handling` 注明 `honest_fallback_result_written; no evidence or conclusion fabricated`；
- `uncertainty.cannot_determine[]` 含 `type: "processing_error"`，`limitations[]` 含 `type: "fallback_result"`；`changes[]` 末条含 `fallback=True`；
- stdout 摘要行以 ` fallback=True` 结尾，stderr 输出 `error: …` 与 `honest fallback result written; no evidence or conclusion fabricated`。

## verify 检查项

`verify <result.json> --case <case.json>` 独立读取两份文件并核对：

1. `case_id` 与输入一致；`output_contract` 原键全部存在且值未变，平铺键存在。
2. 每条证据的 `quote` 在对应段落文本的 `[char_start, char_end)` 处逐字一致。
3. 每条证据的 `sub_question_ids` 均存在；每条结论的 `evidence_ids` 非空且存在（`insufficient_evidence` 除外）。
4. 每个冲突组至少两条证据、方向或数值确实不相容；冲突证据全部在矩阵中。
5. 每个空白有 `counts` 与 `basis`；`status` 与规则一致。
6. 六类要点 `facet_coverage` 全为真才可 `complete`。
7. 结果不得含 `error` 键（`result records a run error`）；兜底结果同时会因契约字段缺失/不一致而报错。
8. 证据不得引用已排除来源（`evidence cites excluded source …`）或重复记录（`cites duplicate record …`，按 `DUP` 排除项与 `uncertainty.duplicate_records` 判定）。

失败项写入 `verification.errors`，退出码 1；用法错误退出码 2。
