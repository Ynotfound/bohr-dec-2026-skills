# library-qa 输出契约与接口

## 1. 输入识别（case.json）

- 库路径键（按优先级依次尝试，先到先得，大小写不敏感）：`library_root`、`library_dir`、`library_path`、`library`、`materials_dir`、`materials_root`、`materials`、`materials_path`、`corpus_dir`、`corpus`、`files_dir`、`files_root`、`documents_dir`、`docs_dir`、`data_dir`、`input_dir`、`root_dir`、`root`、`workspace`。值可为目录字符串、清单文件路径、条目列表或 `{root, files, metadata, aliases, permissions, questions}` 对象。指向文件系统根或 case 目录严格祖先的目录会被拒绝并记 `library_key_skipped_not_library_root`；根目录即 case 目录时自动跳过 `case.json`、`task.md`、`expected.json`、`answers.json`、`schema.json`。
- 条目键：`files`、`documents`、`docs`、`entries`、`records`、`library_files`、`items`（元素可为路径字符串或含 `path`/`file`/`filename`/`relpath` 与 `metadata` 的对象）。
- 元数据键：`metadata`、`meta`、`file_metadata`、`catalog`、`catalog_metadata`（路径→元数据映射）。
- 别名键：`aliases`、`alias_map`、`duplicate_aliases`。权限键：`permissions`、`access`、`restrictions`、`restricted`、`denied`、`blocked`、`unreadable`、`inaccessible`、`restricted_files`。
- 问题键：`questions`、`queries`、`qa`、`qa_pairs`、`asks`、`prompts`；也支持 case 同目录 `questions.json`/`questions.jsonl`/`questions.csv` 或单问题字段。每题可带 `id`、`question`、`scope`、`top_k`。带 `id` 的空问题会保留为 `question: ""`，按空问题规则确定性拒答；无 `id` 的空问题条目忽略。
- 检索请求键：`searches`、`search_requests`、`retrieval_requests`、`search_tasks`、`retrieval_tasks`（元素可为字符串或 `{id, query/question, scope, top_k}`）；仅给出检索请求而无问题时，按检索请求派生问题。
- 版本备注键：`version_notes`、`administrative_notes`、`admin_notes`、`admin_version_notes`、`version_history`、`revision_notes`、`version_relations`；值可为字符串、路径→备注映射、`[newer, older]` 二元组、备注字符串列表或 `{newer/older/supersedes/superseded_by/file/note/text...}` 结构对象（标量或列表）。
- 操作请求键：`operations`、`operation_requests`、`requested_operations`、`index_operations`、`recovery_operations`（元素 `{id, action/operation/task/type, target/path/files, params}`）。
- 契约键：`output_contract`、`contract`、`output`；支持字段列表、`{required_fields: [...]}`、`{fields: {...}}` 或直接以字段名为键的对象（`notes`/`description`/`rules`/`example`/`format`/`version` 等说明键会被忽略）。
- 资料库根未指定时自动探测 `library`/`files`/`materials`/`docs`/`documents`/`corpus`/`data`，或 case 同目录下含文档的子目录。
- 侧车清单：库根下 `metadata.json`、`manifest.json`、`index.json`、`library.json`、`inventory.json`。

## 2. result.json 结构

- 顶层（按「先答案后清单」顺序写出）：`schema_version`、`skill`、`case_id`、`status`（complete | partial | blocked）、`summary{}`、`contract_coverage{}`、`contract_fields[]`、`questions[]`、`citations[]`、`uncertainty{}`、`operations[]`、`operation_requests[]`、`failures_and_recovery{}`、`recovery{}`、`search_results{}`、`index{}`、`metadata{}`、`permissions{}`、`library{}`、`run_log{}`、`limitations[]`，以及与契约字段对应的别名/占位键（追加在末尾）。
- 顶层派生章节结构见 rules.md §9；全部由本次输入推导，`verify` 会重算核对。
- 同目录侧文件：`report.md`（可读摘要：答案表、操作请求表、引用、缺口）、`inventory.json`、`catalog.json`、`index.json`、`answers.json`、`recovery_plan.json`；变更类请求的暂存演练副本在 `recovered_library/`（仅含非受限可读文件，含 `_recovery/alias_map.json`、`_recovery/pending_edits.json` 等）。
- `library`：`root`（`.`）、`directories`、`files[]`、`duplicates[]`、`aliases[]`、`version_groups[]`、`admin_version_notes[]`、`metadata_sources[]`、`file_types`、`metadata_fields`、`provenance`、`gaps[]`、`counts{}`、`warnings[]`。
  - `files[]` 记录：`id`、`path`、`dir`、`name`、`ext`、`kind`、`role`、`size`、`mode`、`sha256`、`hash_status`（computed | skipped_permission | missing | failed）、`readable`、`permission`（allowed | restricted | unknown）、`text_status`（ok | empty | unreadable | unsupported | no_text_layer | encrypted | parse_error | missing）、`extractor`、`encoding`、`paragraph_count`、`title`、`metadata`、`doc_group`、`version_label`、`version_key`、`version_state`、`authority`、`is_active`、`searchable`、`duplicate_of`、`alias_of`、`superseded_by`、`authority_reason`、`listed`、`warnings`。
  - `gaps[]` 记录：`path`、`code`、`text_status`、`permission`、`message`。
- `questions[]`：`id`、`question`、`status`（answered | partial | insufficient | conflict）、`answer`（证据句后附内联 `[cNNN]` 引用标记）、`short_answer`、`claims[]`、`citations[]`（引用 id 列表）、`confidence`、`coverage`、`matched_terms`、`missing_terms`、`historical`、`evidence_summary[]`（按文件汇总版本/版本状态/文档组/历史标记/段落/引用编号）、`missing_evidence`（`insufficient` 时为对象，否则 null）、`uncertainties[]`、`search_log{}`。
  - `claims[]`：`claim_id`、`text`（等于其引用的 quote）、`basis`（extract | overlay）、`file`、`paragraph`、`citations[]`、可选 `stance`（conflicting）。
- `citations[]`：`id`（c001…）、`question_id`、`claim_id`、`file`、`sha256`、`version`、`version_state`、`doc_group`、`historical`、`locator{paragraph, line_start, line_end, page, pointer, row, sheet}`、`quote`、`char_start`、`char_end`、`match`（exact_substring）、`score`。
- `operations[]`：`step`（从 1 连续递增）、`action`（load_case、scan_library、relate_versions_and_duplicates、build_index、answer_question、requested_operation、apply_authored_answer）、`target`、`result`、`detail`（确定性，无时间戳）。
- `failures_and_recovery`：`failures[]`、`recoveries[]`、`gaps[]`、`skipped[]`、`conflicts[]`、`insufficient[]`。
- `uncertainty`：`overall_level`（none | low | medium | high）、`items[]`、`questions_with_uncertainty[]`。
- `contract_coverage`：每个契约字段 → `present` | `aliased_from:<字段>` | `derived_from:<路径>` | `unfilled_placeholder`；`contract_fields` 为契约字段顺序列表。`verify` 校验 state 与顶层值是否一致（`contract_coverage_mismatch`）。若契约给出模板对象（`{fields: {name: example}}` 或直接以字段名为键的对象），别名/派生值会按模板容器类型改形：模板为列表而值为对象时取主体列表（`entries`/`items`/`actions`/`files`/`citations`/`questions`/`notes`/`groups`/`members`/`unresolved` 中首个列表），模板为对象而值为列表时包为 `{"items": [...]}`。
- `run_log`：`tool`、`schema_version`、`mode`（auto | auto+overlay | overlay）、`case_file`、`question_count`、`library_counts`、`warnings`、`unfilled_contract_fields`、`limitations`、`verify{ok, errors, warnings, checks}`，叠加后另有 `overlay_questions`；诚实兜底（占位或错误降级）另有 `stage`（in_progress | input_error | internal_error | unhandled_error）与 `error`（错误摘要或 null）。
- `limitations[]`：本技能已知限制。
- `operation_requests[]`：每个请求的 `id`、`requested_action`、`target`、`params`、`source`、`mapped_step`、`status`（performed | performed_staged | planned_staged | unsupported）、`detail`；`performed` 的输出类请求附 `artifact`；`performed_staged` 附 `input_untouched=true`、`staged_root`、`staged_copy{files,total_bytes,skipped_count,skipped}`、`changes[]`（每项含 `change`、`path`/`from`/`to` 与 `sha256`）。
- 输出侧文件：`inventory.json`（`case_id`+`library`）、`catalog.json`（`metadata`+`permissions`）、`index.json`（`index`）、`answers.json`（`status`+`questions`+`citations`+`uncertainty`+`search_results`）、`recovery_plan.json`（`input_library_modified=false`、`recovery`、`operation_requests`、`staged_copy`、请求步 `operations`）。

## 3. 契约字段处理

- `output_contract` 要求的每个字段都会出现在 `result.json` 顶层，解析顺序：同名（`present`）→ 别名映射（`aliased_from:`：`answers`/`answer`/`qa`→`questions`，`sources`/`source`→`citations`，`inventory`/`files`→`library`，`uncertainties`/`uncertainty_items`→`uncertainty`，`errors`/`recovery`/`failures`→`failures_and_recovery`，`changes`/`logs`/`log`/`operations_log`→`operations`）→ 关键词模式映射（`derived_from:`：如 `version_notes*`/`admin_notes*`→`library.admin_version_notes`，`search_results*`/`retrieval*`→`search_results`，`permission*`/`access*`→`permissions`，`recover*`/`remediation*`→`recovery`，`summary*`/`stats*`/`overview`→`summary`，`metadata*`/`catalog`→`metadata`，`index*`→`index`，`duplicate*`→`library.duplicates`，`alias*`→`library.aliases`，`version_group*`/`version_diff*`→`library.version_groups`，`provenance*`→`library.provenance`，`gap*`/`missing*`→`library.gaps`，`file_type*`/`formats`→`library.file_types`，`director*`/`tree`/`layout`→`library.directories`，`citation*`/`evidence*`/`quote*`/`reference*`→`citations`，`question*`/`answer*`→`questions`，`operation*`/`log*`/`steps*`→`operations`，`failure*`/`conflict*`/`issue*`/`error*`→`failures_and_recovery`，`uncertaint*`/`limitation*`/`caveat*`→`uncertainty`，`inventory*`/`manifest*`/`file_list`/`documents`→`library.files`，`case_id`→`case_id`，`status`→`status`，`library*`→`library`）→ 无法满足时写 `null` 占位（`unfilled_placeholder`）。任何占位都会使 `status=partial` 并向 `uncertainty` 追加 `contract_field_unfilled`，绝不伪造。
- 无 `output_contract` 时仍输出上述全部顶层字段。

## 4. 命令行与退出码

| 命令 | 作用 | 退出码 |
|---|---|---|
| `lq.py`（无参数） | 等价于 `run`：读默认 case、写默认输出（Harness 零参数默认命令） | 同 `run` |
| `inspect CASE [--library DIR]` | 打印 case 自动识别摘要 | 0；输入错误 2 |
| `scan CASE [--library DIR] [--out F]` | 打印资料库清单摘要 | 0；输入错误 2 |
| `run [CASE] [--out DIR] [--library DIR] [--answers F]` | 生成 result.json、report.md 与 5 个侧文件（inventory/catalog/index/answers/recovery_plan.json），变更类操作在 `OUT/recovered_library/` 演练，并自查。`CASE` 缺省按 `/input/case.json`、`input/case.json`、`/app/input/case.json`、`case.json`、`work/case.json`、`/app/work/case.json` 取首个存在者（POSIX 才使用 `/...` 绝对路径）；`--out` 缺省为 `/app/output`（无 `/app` 时为 `./output`） | 写出 result.json 即 0（含内部错误降级）；输入错误写诚实兜底并返回 2；参数错误 2 |
| `overlay CASE --result R --answers A [--library DIR] [--out DIR]` | 叠加人工答案，校验并自查后写回 | 成功 0；校验/自查失败 2（不写回） |
| `verify CASE --result R [--library DIR]` | 打印自查报告 JSON | 通过 0，发现错误 1，输入错误 2 |
| `bench CASE [--library DIR] [--expected F] [--out F]` | 朴素基线 vs 本技能 指标表 | 0；输入错误 2 |
| `demo --out DIR [--sample DIR]` | 运行自带虚构样例并输出基线对照 | 0；输入错误 2 |

- 通用错误：`library-qa error: ...` 写到 stderr，退出码 2（如文件缺失、JSON 语法错误、字段缺失）。`run` 遇输入错误时仍写出诚实兜底 `result.json`（`blocked` 或 `partial`，不确定项 `input_error`，契约字段 null 占位）并提示；遇未预期异常写 `partial` 兜底（`skill_internal_error`），兜底写出成功时返回 0，stderr 打印异常类型与消息。
- `verify` 报告：`{ok, errors[], warnings[], checks[{name, ok, errors}], stats{files_checked, citations_checked, questions_checked, errors, warnings}}`；`checks` 名称依次为 `case_id`、`contract_fields`、`contract_coverage`、`library_inventory`、`citations`、`questions`、`structure`、`derived_sections`。`verify` 自身异常被包装为 `{ok: false, errors: ["verify_internal_error: ..."]}` 而不崩溃；`run` 的自查若为此类内部错误，保留原状态并追加 `verify_unavailable`，若是真实自查错误，状态降为 `partial` 并追加 `self_verify_failed`（同步更新 `summary.status`）。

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
- 顶层 `citations` 会被重建为仅包含被问题引用的引用（原 id 保留，新引用从现有最大编号续编），`operations`、`uncertainty`、`failures_and_recovery.conflicts/insufficient` 以及派生章节（`summary`、`index`、`metadata`、`permissions`、`recovery`、`search_results`）与每题 `evidence_summary`/`missing_evidence` 同步刷新；未给出 `answer` 时按 `claim.text` 拼接并附内联 `[cNNN]` 标记。

## 6. 自造样例说明

`assets/sample/` 全部为虚构内容（Aldergrove 苔藓微气候研究），仅用于自测与演示，不代表官方评分；`expected.json` 是作者自写的自测标签。
