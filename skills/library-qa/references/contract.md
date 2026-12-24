# library-qa 输出契约与接口

## 1. 输入识别（case.json）

- 库路径键：`library_root`、`library_dir`、`library_path`、`library`、`materials_dir`、`materials_root`、`materials`、`corpus_dir`、`corpus`、`files_dir`、`documents_dir`、`docs_dir`、`input_dir`、`root_dir`、`root`、`workspace`。值可为目录字符串、清单文件路径、条目列表或 `{root, files, metadata, aliases, permissions, questions}` 对象。
- 条目键：`files`、`documents`、`docs`、`entries`、`records`、`library_files`、`items`（元素可为路径字符串或含 `path`/`file`/`filename`/`relpath` 与 `metadata` 的对象）。
- 元数据键：`metadata`、`meta`、`file_metadata`、`catalog`、`catalog_metadata`（路径→元数据映射）。
- 别名键：`aliases`、`alias_map`、`duplicate_aliases`。权限键：`permissions`、`access`、`restrictions`、`restricted`、`denied`、`blocked`、`unreadable`、`inaccessible`、`restricted_files`。
- 问题键：`questions`、`queries`、`qa`、`qa_pairs`、`asks`、`prompts`；也支持 case 同目录 `questions.json`/`questions.jsonl`/`questions.csv` 或单问题字段。每题可带 `id`、`question`、`scope`、`top_k`；文字为空的对象条目会被跳过。
- 检索请求键：`searches`、`search_requests`、`retrieval_requests`、`search_tasks`、`retrieval_tasks`；顶层 case 的 `searches` 同时按问题作答并作为检索请求用于回填 `search_results`。
- 版本说明键：`version_notes`、`admin_version_notes`、`version_relations` 等（路径+文字/新旧版本，或自由文本），参与版本权威判定并记录在 `library.admin_version_notes`。
- 操作请求键：`operations`、`operation_requests`、`requested_operations`、`ops`，元素可含 `id`/`action`/`target`/`params`。
- 契约键：`output_contract`、`contract`、`output`；支持字段列表、`{required_fields: [...]}`、`{fields: {...}}` 或直接以字段名为键的对象（`notes`/`description`/`rules`/`example`/`format`/`version` 等说明键会被忽略）。
- 资料库根未指定时自动探测 `library`/`files`/`materials`/`docs`/`documents`/`corpus`/`data`，或 case 同目录下含文档的子目录。
- 侧车清单：库根下 `metadata.json`、`manifest.json`、`index.json`、`library.json`、`inventory.json`。

## 2. result.json 结构

- 顶层（顺序固定）：`schema_version`、`skill`、`case_id`、`status`（complete | partial | blocked）、`library`、`questions`、`citations`、`operations`、`operation_requests`、`failures_and_recovery`、`uncertainty`、`contract_coverage`、`contract_fields`、`run_log`、`limitations`，以及与契约字段对应的别名/回填/占位键。
- `operation_requests[]`：`id`、`requested_action`、`target`、`params`、`source`、`mapped_step`、`status`（performed | performed_staged | planned_staged | unsupported）、`detail`、`input_untouched`、`staged_root`、`changes[]`（含路径与前后 SHA-256）、`staged_copy`、`artifact`。
- `library`：`root`（`.`）、`directories`、`files[]`、`duplicates[]`、`aliases[]`、`version_groups[]`、`admin_version_notes[]`、`metadata_sources[]`、`file_types`、`metadata_fields`、`provenance`、`gaps[]`、`counts{}`、`warnings[]`。
  - `files[]` 记录：`id`、`path`、`dir`、`name`、`ext`、`kind`、`role`、`size`、`mode`、`sha256`、`hash_status`（computed | skipped_permission | missing | failed）、`readable`、`permission`（allowed | restricted | unknown）、`text_status`（ok | empty | unreadable | unsupported | no_text_layer | encrypted | parse_error | missing）、`extractor`、`encoding`、`paragraph_count`、`title`、`metadata`、`doc_group`、`version_label`、`version_key`、`version_state`、`authority`、`is_active`、`searchable`、`duplicate_of`、`alias_of`、`superseded_by`、`authority_reason`、`listed`、`warnings`。
  - `gaps[]` 记录：`path`、`code`、`text_status`、`permission`、`message`。
- `questions[]`：`id`、`question`、`status`（answered | partial | insufficient | conflict）、`answer`、`short_answer`、`claims[]`、`citations[]`（引用 id 列表）、`confidence`、`coverage`、`matched_terms`、`missing_terms`、`historical`、`uncertainties[]`、`search_log{}`。
  - `claims[]`：`claim_id`、`text`（等于其引用的 quote）、`basis`（extract | overlay）、`file`、`paragraph`、`citations[]`、可选 `stance`（conflicting）。
- `citations[]`：`id`（c001…）、`question_id`、`claim_id`、`file`、`sha256`、`version`、`version_state`、`doc_group`、`historical`、`locator{paragraph, line_start, line_end, page, pointer, row, sheet}`、`quote`、`char_start`、`char_end`、`match`（exact_substring）、`score`。
- `operations[]`：`step`、`action`、`target`、`result`、`detail`（确定性，无时间戳）；要求的操作追加 `action=requested_operation` 步骤。
- `failures_and_recovery`：`failures[]`、`recoveries[]`、`gaps[]`、`skipped[]`、`conflicts[]`、`insufficient[]`。
- `uncertainty`：`overall_level`（none | low | medium | high）、`items[]`、`questions_with_uncertainty[]`。
- `contract_coverage`：每个契约字段 → `present` | `aliased_from:<字段>` | `derived_from:<区块>` | `unfilled_placeholder`；`contract_fields` 为契约字段顺序列表。
- `run_log`：`tool`、`schema_version`、`mode`（auto | auto+overlay | overlay）、`case_file`、`question_count`、`library_counts`、`warnings`、`unfilled_contract_fields`、`requested_operations`（id/requested_action/status 摘要）、`limitations`、`verify{ok, errors, warnings, checks}`；诚实回退结果另有 `stage`/`error`，叠加后另有 `overlay_questions`。
- `limitations[]`：本技能已知限制。

## 3. 契约字段处理

- `output_contract` 要求的每个字段都会出现在 `result.json` 顶层：同名直接满足；常见别名（`answers`/`answer`/`qa`→`questions`，`sources`/`source`→`citations`，`inventory`/`files`→`library`，`uncertainties`/`uncertainty_items`→`uncertainty`，`errors`/`recovery`/`failures`→`failures_and_recovery`，`changes`/`logs`/`log`/`operations_log`→`operations`）会复制对应内容；之后按字段名关键词解析（版本说明/版本族/重复/别名/来源/目录/缺口/文件类型等映射到 `library` 对应子字段；`metadata`、`permissions`、`index`、`search_results`、`recovery`、`summary` 按需派生，`contract_coverage` 记 `derived_from:<区块>`），若契约给出 `template`（list/dict 样例）会适配容器形态；仍无法满足的字段写入 `null`，`status` 置 `partial`，`uncertainty` 追加 `contract_field_unfilled`，绝不伪造。
- 无 `output_contract` 时仍输出上述全部顶层字段。

## 4. 命令行与退出码

| 命令 | 作用 | 退出码 |
|---|---|---|
| `inspect CASE [--library DIR]` | 打印 case 自动识别摘要 | 0；输入错误 2 |
| `scan CASE [--library DIR] [--out F]` | 打印资料库清单摘要 | 0；输入错误 2 |
| `run [CASE] [--out DIR] [--library DIR] [--answers F]` | 生成 result.json、report.md 与辅助清单并自查；省略参数时按沙箱默认 /input/case.json → /app/output | 结束后 0（自查失败降级为 partial 并在 run_log.verify 记录）；输入错误 2（仍写诚实 partial）；内部错误写诚实 partial 后 0 |
| `overlay CASE --result R --answers A [--library DIR] [--out DIR]` | 叠加人工答案，校验并自查后写回 | 成功 0；校验/自查失败 2（不写回） |
| `verify CASE --result R [--library DIR]` | 打印自查报告 JSON | 通过 0，发现错误 1，输入错误 2 |
| `bench CASE [--library DIR] [--expected F] [--out F]` | 朴素基线 vs 本技能 指标表 | 0；输入错误 2 |
| `demo --out DIR [--sample DIR]` | 运行自带虚构样例并输出基线对照 | 0；输入错误 2 |

- 通用错误：`library-qa error: ...` 写到 stderr，退出码 2（如文件缺失、JSON 语法错误、字段缺失）。
- 零参数 `lq.py` 等价于 `lq.py run`；`--out` 缺省为 `/app/output`（POSIX）或相对 `output`。
- 输出目录附加文件：`inventory.json`、`catalog.json`、`index.json`、`answers.json`、`recovery_plan.json`；修改类操作请求的演练副本位于 `<out>/recovered_library/`（受限文件不复制，输入资料库只读），`_recovery/alias_map.json` 与 `_recovery/pending_edits.json` 记录别名映射与待处理编辑。
- `verify` 报告：`{ok, errors[], warnings[], checks[{name, ok, errors}], stats{files_checked, citations_checked, questions_checked, errors, warnings}}`。

## 5. answers.json（overlay）

```json
{
  "answers": [
    {
      "id": "q2",
      "status": "conflict",
      "answer": "Two authoritative sources disagree about soil pH (5.4 vs 5.1).",
      "short_answer": null,
      "confidence": 0.25,
      "claims": [
        {"text": "Soil pH averaged 5.4 across the 12 plots.", "citations": [{"file": "active/aldergrove-report-v2.md", "quote": "Soil pH averaged 5.4 across the 12 plots."}]},
        {"text": "Soil pH was 5.1 as recorded by the portable meter.", "citations": [{"citation_id": "c004"}]}
      ],
      "uncertainties": [{"code": "evidence_conflict", "level": "high", "message": "acid-base readings differ between documents"}]
    }
  ]
}
```

- `citation_id` 只能引用同一问题已有引用，且可选 `quote` 必须与之一致。
- 新引用必须给出 `file` 与 `quote`：`quote` 须是该文件某段落文本的逐字子串（可按 `locator.paragraph` 指定段落，其它定位符如给出必须与段落一致）；受限文件、副本、别名及不可检索文件一律拒绝。重复出现于多个段落时取段落序号最小者并在 `run_log.warnings` 记录 `overlay_quote_multiple_matches`。
- `claim.text` 若给出必须是其某条引用 quote 之一，否则拒绝；未给出时默认取 quote 拼接。
- `uncertainties` 每项须含 `code`、`level`（low|medium|high）、`message`；未给出时沿用原问题的；`confidence` 未给出时沿用原值（状态变化则用状态默认值）。
- 顶层 `citations` 会被重建为仅包含被问题引用的引用（原 id 保留，新引用从现有最大编号续编），`operations`、`uncertainty`、`failures_and_recovery.conflicts/insufficient` 同步刷新。

## 6. 自造样例说明

`assets/sample/` 全部为虚构内容（Aldergrove 苔藓微气候研究），仅用于自测与演示，不代表官方评分；`expected.json` 是作者自写的自测标签。
