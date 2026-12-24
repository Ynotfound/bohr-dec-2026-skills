# writing-glossary 输入输出契约（references/contract.md）

## 1. 输入 case.json

| 字段 | 别名 / 回退 | 说明 |
| --- | --- | --- |
| `case_id` | `caseId`、`case-id`、`case_key`、`case_name` | 案例标识，写入 `result.case_id` |
| `mode` | `caseType`、`taskType`、`case`、`stage`、`scene`、`case_name`；别名 `c01/c02/c03`、`maintenance`/`update`、审查/建设/维护等 | `audit` / `build` / `maintain`；缺失或无法识别时按输入推断 |
| `title`、`fictional`、`note` | — | 透传到 `result.json` |
| `brief` / `task_brief` / `taskBrief` | 字符串路径（相对 case 文件）、`{path/file/...}` 引用对象或内联对象，回退 `brief.json` | `domain`、`subfield`、`scope`、`target_count`、`concepts`、`language`；接受别名（field/discipline、direction/focus、targetCount/quantity、topics/keywords、中文键）以及 case 顶层或嵌套对象同名键 |
| `sources` | `source_index`、`sourceIndex`、`source_cards`、`source-list`；内联列表、文件名/目录引用、`{id: 条目}` 字典或 `{items/entries/sources: [...]}` | 每条：`id`、`title`、`authors`、`year`、`language`、`kind`/`type`、`doi`、`url`、`provenance`、`access`、`text`/`sections`/`abstract`；可用 `card`/`path`/`file` 引用来源卡，缺省扫描 `source-cards/`、`cards/` 下的 .json/.md/.txt 卡片；`same_as`/`duplicate_of`/`canonical_source_id`/`work_key` 参与同论文合并 |
| `existing_library` | `existing-library`、`existingLibrary`、`library`、`old_table`、`oldTable`、`existing_terms`；文件名 `existing-library.json`、`old-table.json` 等 | 旧术语表：`terms` 行含 `id`、`zh`、`en`、`subfield`、`definition`、`boundary`、`evidence_ids`、`status`、`provenance`（接受 camelCase/中文别名；缺 zh/en 时从 label 对照写法解析；status 支持中文）；可内嵌 `evidence` |
| `existing_evidence` | `existing-evidence`、`existingEvidence`、`old_evidence`、`oldEvidence`；文件名 `existing-evidence.json` 等 | 旧证据：`id`、`source_id`、`locator`、`quote`、`read_scope`（支持 全文/摘要 等中文值并归一化）、`term_ids`（可含 `academic`、`kind`）；字段接受 camelCase/中文别名 |
| `change_requests` | `change-requests`、`changeRequests`、`requests`、`request_list`、`maintenance_requests`；文件名 `change-requests.json`、`requests.json` 等 | 请求列表、`{requests/items/list: [...]}` 或单条对象：`id`/`requestId`、`type`/`request_type`/`requestType`、`text`/`request_text`/`requestText`，可选 `pairs`（字符串/对象/二元组）、`zh`/`en`、`term` |

所有顶层键（brief、sources、existing_library、existing_evidence、change_requests）同时查找 `inputs`、`input`、`materials`、`files`、`paths`、`documents`、`attachments`、`resources`、`data`、`case` 等嵌套对象；引用值可为字符串、`{path: ...}`/`{file: ...}` 引用对象或内联对象/列表。来源卡可为 `.json` 对象/列表或 Markdown（`---` frontmatter 与 `# 标题`，正文进入 `text`）；卡片缺 `id` 时用文件名。`access` 缺失按内容推断（有正文→full_text，仅摘要→abstract_only，否则 metadata_only，`access_inferred=true`）；声明 full_text 但无正文时降级为 abstract_only（有摘要）或 unread，并写入诊断；声明 abstract_only 但无摘要时降级为 metadata_only；非 full_text/abstract_only 的来源不保留可读 sections。`title` 缺失时记为 `未命名来源 <id>`。`kind` 先按枚举，再按类型/来源字符串中的提示词（笔记/博客/网页/讲义 等归为非学术，期刊/论文/综述/会议 等归为学术），含 DOI/期刊字段视为学术。

相对文件路径一律相对 case 文件所在目录解析；引用文件缺失记入 `uncertainty.diagnostics`，不中断。无法解析的 JSON 或缺文件以 `error[case_json]` / `error[case_missing]` 退出码 2 报错。

## 2. 输出产物（8 个文件）

| 文件 | 类型 | 内容 |
| --- | --- | --- |
| `terms.json` | 列表 | collected 术语 |
| `pending.json` | 列表 | 待补证项 |
| `sources.json` | 列表 | 去重后的来源卡 |
| `evidence.json` | 列表 | 证据记录（含旧表引文与新抽取引文） |
| `changes.json` | 列表 | 变更记录 |
| `run-log.json` | 对象 | 运行日志与计数 |
| `summary.md` | 文本 | 人工可读摘要（术语表、待补证表、来源卡、变更记录） |
| `result.json` | 对象 | 完整结果（原始 case 字段 + 技能字段 + `verification`） |

### terms 条目

`id`、`zh`、`en`、`subfield`、`definition`、`definition_basis`（`explicit_definition` / `inherited`）、`definition_source`、`definition_inherited`、`definition_evidence_id`、`boundary`、`boundary_source`（`quote` / `none`）、`boundary_unspecified`、`boundary_evidence_id`、`aliases`、`acronyms`、`evidence_ids`、`status`（`collected`）、`review_status`、`origin`（`new` / `existing` / `request`）、`original_id`、`audit_issues`、`source_note`。

### pending 条目

`id`、`zh`、`en`、`subfield`、`aliases`、`reason`、`reason_detail`、`suggested_action`、`evidence_ids`、`source_refs`（`[{id, access}]`）、`status`（`pending`）、`review_status`、`original_id`、`audit_issues`、`source_note`。

### sources 条目

`id`、`work_key`、`title`、`authors`、`year`、`language`、`kind`、`academic`、`doi`、`url`、`provenance`、`access`、`access_inferred`、`section_locators`、`readable_text_chars`、`routes`（非主入口 `[{id, access, url}]`）、`raw_ids`。

### evidence 条目

`id`、`source_id`、`locator`、`quote`、`read_scope`（`full_text` / `abstract`）、`academic`、`kind`、`language`、`match_type`（`gloss` / `definition` / `usage` / `existing_record`）、`is_gloss`、`definition_cue`、`boundary_cue`、`quote_status`（`verified` / `not_found` / `source_missing` / `unverified_no_text`）、`origin`（`existing` / `extracted`）、`original_source_id`、`term_ids`、`pending_ids`。

### changes 条目

`id`、`request_id`、`action`、`target_type`（`term` / `pending` / `sources`）、`target_id`、`merged_ids`、`before`、`after`、`reason`、`result`、`issue_code`、`evidence_ids`。action/result 取值见 `references/rules.md`。

### run-log 对象

`skill`、`version`、`case_id`、`mode`、`mode_source`、`deterministic`、`offline`、`third_party`、`python`、`inputs`（`task_file`、`brief`、`existing_library`、`existing_evidence`、`change_requests`、`sources_raw`、`sources_merged`）、`steps`（7 步：`read_inputs`、`extract_glosses`、… 每步 `step`/`action`/`detail`）、`counts`（`terms`、`pending`、`sources`、`evidence`、`changes`、`audit_issues`、`gloss_pairs`、`target_count`、`target_met`）、`tools_used`、`unfinished`。不得含时间戳键。

### result.json

- 保留 case 全部原始字段；若原始字段与技能输出同名但值不同（例如原始 `sources` 列表），原值整体保存在 `contract_preserved` 下，`result.json` 同时保留 `case_id`。
- 技能字段：`skill`（`{name, version, language}`）、`case_id`、`mode`、`status`（`ok` / `partial`）、`domain`、`scope`、`terms`、`pending`、`sources`、`evidence`、`changes`、`audit_issues`、`run_log`、`summary_md`、`baseline`（`naive`、`skill`、`old_rows_total`、`pending_total`、`note`）、`uncertainty`（`unfinished`、`human_review`、`diagnostics`、`notes`、`suspended_requests`、`scope`、`target_count`）、`verification`（自检报告）。
- 文件均为 UTF-8 无 BOM、换行 `\n`，列表稳定排序。

## 3. 自检 V01–V15（scripts/tg_verify.py）

| 检查 | 名称 | 内容 |
| --- | --- | --- |
| V01 | case_fields_preserved | 原始 case 每个字段在 result 中保留（或原值在 `contract_preserved`） |
| V02 | case_id_present | result.case_id 存在且与原始一致 |
| V03 | required_sections | `terms`、`pending`、`sources`、`evidence`、`changes` 等必需列表存在 |
| V04 | unique_ids | 各列表内 ID 唯一 |
| V05 | term_fields_and_evidence | 术语必填字段齐全；`definition_evidence_id` 在 `evidence_ids` 中；引用的证据存在 |
| V06 | evidence_records | 证据字段合法；`source_id` 存在；有原文时 `verified` 引文逐字命中；`term_ids`/`pending_ids` 可解析 |
| V07 | citations_are_grounded | collected 术语的定义/边界证据必须 `quote_status=verified`、`read_scope=full_text`、`academic=true` |
| V08 | pending_records | `reason` 属于 `PENDING_REASONS`；`status=pending`；`source_refs` 指向真实来源且访问级别一致；受阻类原因必须有非空 `source_refs` |
| V09 | terms_pending_disjoint | 术语表与待补证表按归一化中英文互斥 |
| V10 | changes_well_formed | 变更字段合法；action/result 组合有效；`request_id` 与目标 ID 可解析；合并行已处理 |
| V11 | old_rows_accounted | 每条旧表行都能在术语表、待补证 `original_id` 或变更 `merged_ids` 中找到归宿 |
| V12 | sources_and_routes | 来源卡字段与 `access` 枚举合法；`routes` 为非主入口；证据/术语不引用已合并入口 |
| V13 | run_log_and_counts | 无时间戳键；`counts` 与各列表长度一致；`mode` 与 `mode_source` 合法 |
| V14 | summary_baseline_uncertainty | `summary_md` 含 `## 术语表`、`## 待补证表`、`## 来源卡`、`## 变更记录`、case_id 及每条术语/待补证行；`baseline` 与 `uncertainty` 结构完整 |
| V15 | side_files_match_result | 各分文件与 `summary.md` 内容与 `result.json` 对应部分一致 |

自检报告结构：`{ok, skill, checks_run, passed, failed, errors:[{check, path, message}], warnings:[...], checks:[{id, name, status, errors, note}]}`。

## 4. 命令行输出与退出码

- `run`：等价于 `build`，默认 `--case /input/case.json`、存在时的 `--task /input/task.md`、`--out /app/output`；未写子命令但带 `--case`/`--out` 时按 `build` 处理。
- `build`：stdout 输出 `{ok, case_id, out_dir, counts, verification:{ok, checks_run, passed, failed}, result_sha256, files}`；未给 `--out` 时输出包含完整 `result`。退出码 0（自检通过）或 1（自检失败或内部异常兜底）。非输入类内部异常时写出 `status=partial` 的空结果（所有列表为空、`mode=build`、`baseline` 为零、`verification.ok=false`、错误写入 `uncertainty.unfinished`），stdout 输出 `{ok:false, status:"partial", error:{type, message}}`。
- `demo`：stdout 输出 `{ok, case_id, out_dir, counts, baseline, verification:{..., errors[:10]}, terms:[{id,zh,en}], pending:[{id,zh,en,reason}]}`。
- `audit` / `inspect`：输出 `{case_id, mode, mode_source, domain, fields_present, brief_file, existing_library_rows, existing_library_file, existing_evidence_records, existing_evidence_file, change_requests, change_requests_file, sources_raw, sources_unique, source_ids, diagnostics}`。
- `verify`：必须带 `--out`；退出码 0/1/2（2 表示缺少输出或 `result.json` 不可读）。
- 错误统一写 stderr：`error[code]: message`，code 取 `usage`、`case_missing`、`case_json`、`verify_input`、`unexpected`；`unexpected` 消息中的本机绝对路径会被替换为 `<path>`。
