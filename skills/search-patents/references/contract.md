# 输入输出契约

## 1. 案件包 `bundle.json`

`bundle.json` 是 Agent 读取 `/input/case.json` 与材料后整理的统一输入。所有路径用正斜杠相对路径；不写账号凭据。最小结构：

```json
{
  "bundle_version": 1,
  "case_id": "实际案例标识",
  "as_of": "YYYY-MM-DD",
  "stale_days": 180,
  "min_score": 1.0,
  "output_contract": {"原样保留自 case.json 的 output_contract": null},
  "sources": [
    {"source_id": "s1", "name": "来源名", "version": "版本", "query_date": "YYYY-MM-DD",
     "license_level": "green|yellow|red", "license": "许可说明",
     "license_boundary": {"permitted_fields": ["title", "abstract"],
                          "retention": "留存期限", "confidentiality": "企业保密要求",
                          "attribution": "署名要求", "redistribution": "再分发要求"},
     "notes": ""}
  ],
  "queries": [
    {"query_id": "q1", "type": "number", "number": "US 2020/0123456 A1"},
    {"query_id": "q2", "type": "topic", "text": "检索主题", "keywords": ["..."],
     "ipc_cpc": ["H01M 10/0562"], "applicants": [], "seed_numbers": [],
     "date_from": null, "date_to": null, "date_field": null, "min_score": null},
    {"query_id": "q3", "type": "family", "family_id": "案件给出的观察族标识"}
  ],
  "records": [
    {"record_id": "r1", "kind": "patent", "source_id": "s1",
     "source_locator": "materials/facsimile-1.txt#p1",
     "numbers": [{"type": "publication", "value": "US 2020/0123456 A1"},
                 {"type": "application", "value": "US 16/000,001"},
                 {"type": "priority", "value": "US 62/000,001"}],
     "fields": {"title": "...", "abstract": "...", "claims_text": "...", "text": "...",
                "keywords": [], "applicants": [], "inventors": [], "ipc_cpc": [],
                "priority_date": "YYYY-MM-DD", "filing_date": null, "publication_date": null,
                "grant_date": null, "citations": [], "language": "en",
                "ocr_boundary": false, "ocr_note": ""},
     "claim_versions": [{"version_id": "cv1", "as_of": "YYYY-MM-DD", "kind": "A1",
                         "source_locator": "materials/facsimile-1.txt#claims", "text": "...",
                         "verbatim": true}],
     "family_links": [{"type": "priority|division|continuation|pct|other", "to": "号码或 record_id",
                       "basis": "依据说明", "locator": "定位"}],
     "family_id_observed": null,
     "legal_status_observations": [{"raw_text": "原文状态", "as_of": "YYYY-MM-DD",
                                    "source_type": "official_register|official_publication|facsimile|aggregator|corpus_record|other",
                                    "is_official_register": false, "source_id": "s1",
                                    "source_locator": "定位", "note": ""}],
     "restrictions": {"license_level": null}},
    {"record_id": "l1", "kind": "literature", "source_id": "s2",
     "source_locator": "papers/paper-a.txt#L1-L30",
     "fields": {"title": "...", "abstract": "...", "text": "...", "keywords": [],
                "authors": [], "year": 2020, "venue": "...", "citations": []}}
  ]
}
```

要点：`numbers` 可写 `{type, value}` 列表、字符串列表或类型映射；`type` 取 `publication/grant/application/priority/pct_application/unknown`。`source_locator` 必填（缺失时工具补 `records[<id>]` 并告警）；`claim_versions` 与法律状态观察各自带定位与日期。`fields.ocr_boundary: true` 表示 OCR 合并或边界不清。来源的 `query_date`/`version` 用于证据标注。可选 `eval` 字段只用于自测 `compare`（`queries[].eval.expected_hits`、`expected_flags`），生产运行忽略。来源可选访问字段（`access_status`/`availability`/`status`/`login_required`/`auth_required`/`rate_limited`/`available`/`accessible`/`authorized`/`http_status`/`error` 等）与查询可选异常字段（`http_status`/`status_code`/`error_status`/`error`/`error_message`/`execution_error`/`access_error`/`failure`/`blocked_reason`/`status`/`execution_status`/`executed`/`completed`/`not_executed`/`skipped`/`error_code`、`source_id`），用于如实记录访问与接口异常（见第 5 节）。来源还可声明许可边界字段（`license_boundary`/`rights`/`compliance`/`license_terms` 容器或顶层 `permitted_fields`/`display_fields`/`field_scope`/`display_scope`、`retention*`、`confidentiality*`、`attribution*`、`redistribution*`）；未声明的留存期限或企业保密要求记 `null` 并列 `declared_missing`，不推断默认许可；`permitted_fields: []` 视为明确禁止展示任何字段。

`auto` 对结构化 `case.json` 做启发式抽取：递归定位 `output_contract`、记录数组、查询数组与许可字段，生成 bundle 并写入 `_auto_generated: true` 与 `_todo`（并保留输入中的 `synthetic` 标记）；同时透传来源访问字段、许可边界字段（`license_boundary` 等）与查询异常字段（号码查询兼容 `number_value`/`value` 别名），并从顶层或 `meta`/`case` 等容器读取 `stale_days`/`min_score`/`synthetic`；未声明许可边界的来源写入 `_todo` 提示补充。`auto` 还只读抽取记录引用的 PDF/文本附件（写入 `fields.text`/`fields.extracted_text`、`source_locator`（若缺失）、`locators` 与 `material_extraction`，无文本层/加密/缺失材料写入 `_todo`）；必须核对补齐后再 `run`。PDF 也可用 `patents.py pdf <file.pdf> [<out.txt>] [--page N]` 单独抽取（输出页级摘要与 `[pN Ln]` 文本）；`inspect` 的 `file_reference_details` 给出被引用本地材料的存在性、类型、字节数与 PDF `pdf_summary`。若 PDF 无文本层或为 OCR/论文文本，由 Agent 用环境工具 OCR/读取后手工填入上述结构，不伪造文本。

手工整理 bundle 时，记录顶层也可直接写平铺字段（`title`/`name`/`patent_title`、`abstract`/`summary`、`claims_text`/`claims`、`text`/`description`、`keywords`、`applicants`、`inventors`、`ipc_cpc`、`citations`、`authors`、`venue`、`language`、四个日期、`year`、`ocr_note`）：`fields` 缺少对应规范键时由 `sp_pipeline._prepare_record` 自动并入；`numbers` 为 `[]` 或 `{}` 时视为未提供，允许从平铺号码字段抽取；`locators` 可为字符串（按单元素数组处理）。`verify` 允许的定位来源为记录的 `source_locator`/`locators`/`status_locator` 及 `claim_versions[]`、`legal_status_observations[]`、`family_links[]` 的 `source_locator`/`locator`/`location`/`source_ref` 别名（字符串经 `as_list` 归一）；列表型 `title`/`abstract`/`claims_text`/`text`/`ocr_note` 按空格连接为标量参与 C5 原文核对。

## 2. `result.json`

`run` 输出到 `<outdir>/result.json`（正式运行时 `<outdir>` 为 `/app/output`）。顶层字段：

| 字段 | 含义 |
| --- | --- |
| `case_id` | 保留输入标识 |
| `status` | `ok` 或 `partial`（有无效查询、未登记来源、案件/来源登记缺失或 bundle 条目问题时为 `partial`；`run` 内部异常时的兜底结果同样为 `partial` 并记 `SP-RUNTIME-ERROR`） |
| `run_status` | `{state, completed, not_completed, reasons}`：如实列出未完成项（官方登记核验、扩展同族、权利要求范围比对等） |
| `query_results` | 按输入顺序的查询结果：`query_id/type/input/normalized/status/hits/hit_count/screened_out/restricted_items/near_misses/scope/rules_applied/flags/uncertainty_codes/notes`；访问/接口异常查询 `status: "error"`、`normalized: null` 并附 `access_error{category,code,label,http_status,matched,field,source_id,message}`（`rules_applied: ["ACCESS-ERROR"]`） |
| `candidates` | 跨查询去重候选：`record_id/kind/title/observed_family_id/source_id/license_level/queries/best_score` |
| `evidence` | 每查询一条证据记录：检索范围、规则、命中依据与定位、筛选出局项、受限项；异常查询透传 `access_error` |
| `sources` | 实际涉及的来源：名称、版本、查询日期、许可级别、展示策略、降级说明与逐来源 `license_boundary`（`field_scope_declared`/`display_scope_effective`/`retention`/`confidentiality`/`attribution`/`redistribution`/`declared_missing`/`status`）；访问受限/不可用来源附 `access_error` |
| `families` | 专利观察族列表与口径（`observed_links_only`、`exhaustive: false`） |
| `legal_status` | 每件专利的法律状态评估（观察值、官方登记是否已核验、冲突、需人工复核）与 `tracking` 时间线：`timeline`、`status_changes`、`change_count`、`latest_observed_status`、`change_detected`、`observations_total/observations_shown/observations_restricted`；仅反映语料观察的变化序列，不代表官方登记历史 |
| `restricted_items` | 红级来源条目（无原文） |
| `uncertainties` | 去重排序的不确定性列表 `{code, scope, message}` |
| `limitations` | 固定与动态限制说明（不构成法律意见、非穷尽同族、未核验官方状态等） |
| `summary` | 计数：查询、命中、候选、同族、受限、警告、许可分布等；含 `queries_error` 与 `sources_blocked` |
| `contract_mapping` | `mapped`/`unmapped`：原 `output_contract` 键到规范字段的映射与未映射键 |
| `output_contract` | 原契约原样回显 |
| `case_brief` | 结构化答复：`five_questions`（`what_is_protected`/`family_relations`/`current_legal_status`/`same_topic_landscape`/`access_and_display_rights`）、`completeness`（含 `error_queries`/`blocked_sources`）、`one_line`、`review_queue_size`、`disclaimer`；主题查询条目在有异常时含 `error_category`，来源条目含 `license_boundary`，有异常时另含 `access_error` |
| `review_queue` | 待人工复核清单：`{scope, code, message, locator, suggested_action, priority}`，`high` 优先、确定性排序；复核码表见 `references/checklists.md` 与 `assets/query_templates.json` |
| `field_mapping` | `{version: "FIELD-MAP-1", rows: [{input_field, bundle_field, result_field, rule}], note}`：输入→bundle→结果字段对应表 |
| `reproduce` | `{pipeline, bundle_sha256, bundle_version, commands, note}`：`bundle_sha256` 为规范化 JSON 的 SHA-256，`commands` 列出可复现的 `run`/`verify` 命令 |
| `change_log` | 确定性变更记录（只用输入日期，不用系统时钟） |
| `verification` | `verified`、`core_sha256`、检查统计与失败项 |

`output_contract` 保留规则：契约中的每个键都出现在 `result.json` 顶层。键名对应规范字段（见 `sp_pipeline.CONTRACT_ALIASES`，如 `search_results→query_results`、`evidence_records→evidence`、`uncertainty→uncertainties`）时填规范值；契约值为嵌套 dict 时递归保留子键；其余未知键填 `null` 并记入 `contract_mapping.unmapped`，不复制示例值、不编造内容。`case_id` 始终使用输入标识。

命中 `hits[]` 字段：`record_id/kind/rank/score/title/abstract/claims_excerpt/claim_versions/numbers_normalized/ipc_cpc/applicants/match_basis/family/legal_status/source/license/locators/flags/uncertainty_codes/ocr_boundary`。绿级展示上限：标题 400、摘要 600、`claims_excerpt` 1200、`claim_versions[].text_excerpt` 1000 字符，超长截断并在 `truncated`（`title`/`abstract`/`claims_excerpt`）或 `claim_versions[].text_truncated: true` 标注；黄级来源仅短引（标题 200、摘要/权利要求/权项版本/法律状态 160）并 `truncated`/`text_truncated`，红级不进入命中。

## 3. `verify` 自查

`patents.py verify <result.json> <bundle.json>` 独立复核并输出 `{ok, verified, core_sha256, checks_passed, checks_total, checks, failures}`，任一失败退出码 1：

1. `C1-CONTRACT-PRESERVED`：原 `output_contract` 键全部出现在结果顶层。
2. `C2-NO-FABRICATION-EVIDENCE`：所有命中与受限项 `record_id` 存在于 bundle；所有定位来自 bundle 记录或其结构定位；每条命中至少 1 个定位、1 条匹配依据、来源已登记。
3. `C3-FAMILY-OBSERVED-ONLY`：族声明 `observed_links_only`、`exhaustive: false`、`claim_scope_equal: "unknown"`；链接依据只允许观察类；命中的族成员与 `families.items` 一致。
4. `C4-LEGAL-STATUS-HONESTY`：无官方新鲜观察时不得声称已核验官方登记，`current_official_status` 必须为 `unknown`；冲突时保留双方并标人工复核；命中透传法律不确定性标记；`tracking` 必须与 `observations` 按 `as_of` 复算的时间线一致（`latest_observed_status`/`status_changes`/`change_count`/`change_detected`），红级受限观察不得出现在 `observations` 或 `timeline` 中。
5. `C5-LICENSE-GATING`：红级记录不进入命中/候选，受限条目不含原文；绿级展示不超过上限（标题 400、摘要 600、`claims_excerpt` 1200、`claim_versions[].text_excerpt` 1000 字符），且原始字段超长时必须在 `truncated` 或 `text_truncated` 标记截断；黄级短引不超过 160 字符（标题 200）并声明 `fields_withheld`；命中许可级别与按来源/记录推算的级别一致；红级记录的法律状态观察必须全部隐去（`observations` 为空、`restricted_observations` 等于 bundle 中该记录观察数），黄级法律状态 `raw_text` 同样受 160 字符限制。
6. `C6-NUMBER-FORMAT`：规范化号码符合 `CC-核心[-校验位][-KIND]`，`base_key` 符合 `CC:核心`（缺国家前缀时 CC 记 `??`）。
7. `C7-ORDER-AND-COUNTS`：`hit_count == len(hits)`，分数降序且同分按 `record_id` 升序，无重复命中；查询编号与顺序同 bundle。
8. `C8-OCR-BOUNDARY`：带 `ocr_boundary` 的记录在命中中透传标记与 `U-OCR-BOUNDARY`，权利要求版本继承标记。
9. `C9-CASE-ID`：`case_id` 与 bundle 一致。
10. `C10-DETERMINISM-REBUILD`：按 bundle 重算的核心结果与 `result.json` 去 `verification` 后逐字节一致；`RESULT-DIGEST` 另外核对 `verification.core_sha256`，手改结果会被发现。

`ledger.json` 为同次运行的审计副本（含各查询证据与规则编号）；`verify.json` 为自查输出；`brief.md` 为 `result.json` 的紧凑确定性摘要（`run`/`demo` 自动写出，`patents.py brief <result.json> [<输出文件>]` 可重建，仅作阅读辅助，字段与证据以 `result.json` 为准）。这些均为中间/辅助材料，正式交付结果写入 `/app/output/result.json`。1.2 起 `brief.md` 含 `## 五问答复（case_brief.five_questions 摘要）` 小节，并在查询/来源行标注 `access_error`；`patents.py pdf` 可离线抽取 PDF 文本层（`sp_pdf.py`），`auto` 自动抽取记录引用的 PDF/文本附件并透传访问异常字段。

## 4. 1.1 版增强字段与兼容规则

- **输入别名与宽松输入**：整理 bundle 时接受字段别名并归一（如 `publication_number`/`pub_number`/`grant_number`/`patent_number`/`application_number`/`priority_number`/`pct_number`/`number` 等扁平号码键，`priority_numbers`/`priorities`/`priority_claims`，来源字段 `license`/`access_level`/`level`/`tier`、`accessed`/`retrieved`/`last_checked`/`date`、`name`/`title`、`version`/`edition` 等）。字符串形式的 `keywords/ipc_cpc/applicants/inventors/authors/citations/locators/references/cited_by` 自动转为单元素数组；`sources` 可用 `source_id` 映射的 dict 代替数组。`records`/`queries` 仍必须是数组，否则报 `SP-BUNDLE-RECORDS`/`SP-BUNDLE-QUERIES`。
- **记录字段推导**：缺 `kind` 时按内容推断（有号码→patent；仅 `authors/year/venue`→literature）；观察未写 `source_id` 时继承记录 `source_id`；`source_locator` 缺失仍补 `records[<id>]` 并告警；OCR 标记可由 `ocr/ocr_boundary/ocr_note` 等别名触发并进入 `review_queue`。
- **查询类型别名**：`number/号码/专利号`、`topic/主题/关键词/keyword`、`family/同族` 等经 `query_type_alias` 归一；号码查询可由 `number/patent_number/query_number/text/query/value` 等键提供号码；主题查询的 `keywords/ipc_cpc/seed_numbers` 可为字符串或数组；字符串查询与别名归类由 `auto` 草稿生成时处理。
- **输出契约别名**：`CONTRACT_ALIASES` 覆盖 `input_id/case_id`、`answer/report/conclusion/findings/key_findings/summary` → `case_brief`，`candidate_patents/ranked_results/documents/bibliography` → `candidates`，`query_log/search_trace/provenance_records/references/citations` → `evidence`，`sources_used/access_rights/licenses/license_levels` → `sources`，`missing_items/gaps/omissions` → `limitations`，`conflicts/risk_flags` → `uncertainties`，`human_review/review_items` → `review_queue`，`family_analysis` → `families`，`legal_status_checks` → `legal_status`，`blocked_items/withheld_items` → `restricted_items`，`reproduce_steps` → `reproduce` 等；未识别键仍填 `null` 并记入 `mapped/unmapped`。
- **`run` 兜底**：内部异常时 `run` 仍写出诚实 `result.json`（`status: "partial"`、`SP-RUNTIME-ERROR`、空查询结果、`summary` 计数为 0、`change_log` 记 `run_failed`、`output_contract` 键齐备且置 `null`）以及 `verify.json`/`ledger.json`，退出码 1；不伪造命中或状态。命令行未知命令、文件读取失败等仍返回退出码 2 并只打印简短错误。
- **紧凑摘要**：`run`/`demo` 额外写出 `brief.md`（一句话结论、未完成项、查询与前三命中、同族、法律状态、复核队列、不确定性代码计数、来源许可与复现信息），`brief` 子命令可对任意 `result.json` 重建；摘要不改变 `core_sha256`。
- **配套材料**：`references/checklists.md` 给出逐项核对清单与复核码说明；`assets/query_templates.json` 提供机器可读检索式模板（`QT-1`）、字段别名、许可关键词、复核码与 11 项自查清单（C1–C10 + `RESULT-DIGEST`）。

## 5. 1.2 版增强字段与兼容规则

- **PDF 文本层抽取**：`sp_pdf.extract_pdf(path, page_limit=..., page_number=...)` 返回 `{ok, path, version, pages_total, encrypted, text_layer, ocr_required, likely_scanned, image_xobjects, total_chars, pages_extracted, page_limit_applied, page_selected, pages[{page, line_count, char_count, first_line, lines}], warnings, note}`；失败时 `{ok: false, error: {code: "SP-PDF-*", message}}`。`page_limit` 限制抽取页数并标 `page_limit_applied`；`page_number` 只抽指定页；`format_text` 生成 `[pN Ln] line` 行；`locate(name, page, line)` 生成 `name#pN-Ln`。加密只识别不破解；无文本层标 `ocr_required: true` 且 `lines: []`。
- **`inspect` 与 `auto` 增强**：`inspect` 增加 `file_reference_details`（`ref/exists/kind/bytes/readable`，PDF 附 `pdf_summary{pages_total, pages_extracted, text_layer, ocr_required, likely_scanned, encrypted, total_chars, page_limit_applied}` 或 `pdf_error`）；`auto` 对记录引用材料（`file`/`pdf`/`pdf_path`/`attachment`/`materials`/`document`/`document_file`/`source_file`/`content_file`/`facsimile`/`facsimile_path`/`facsimile_file`/`original_pdf`/`original_file`/`patent_pdf`/`path` 等键与定位中的 `.pdf`/`.txt`/`.md`）只读抽取，PDF 文本写入 `fields.text`（已存在则 `fields.extracted_text`），增加 `locators`、`source_locator`（缺失时）与 `material_extraction` 详情；无文本层/加密/缺失分别写入 `_todo`。`auto` 透传来源访问字段、许可边界字段与查询异常字段，并从顶层或 `meta`/`case` 读取 `stale_days`/`min_score`/`synthetic`；未声明许可边界的来源写入 `_todo`。
- **访问异常结果字段**：查询异常时 `query_results[].status: "error"`、`hits: []`、`hit_count: 0`、`access_error{category, code, label, http_status, matched, field, source_id, message}`、`flags` 含对应 `U-*` 代码（不含 `U-NO-MATCH`）、`rules_applied: ["ACCESS-ERROR"]`、`notes` 写明未补造、不据此判断无命中；来源异常时 `sources[].access_error` 且该来源的查询同样转为 `error`；`uncertainties` 含分类代码与 `SP-SOURCE-ACCESS-ERROR` 警告；`review_queue` 增加 `R-ACCESS-BLOCKED`（`high`）；`run_status.not_completed`、`completeness.error_queries`/`blocked_sources` 与 `limitations` 如实列出；`summary.queries_error`/`summary.sources_blocked` 计数；`UNC_MESSAGES` 为各代码提供中文说明。分类辅助函数 `classify_access_error(value, context='query', assume_error=False)` 可单独复用；成功词（ok/success/active 等）返回 `None`，HTTP 状态码优先于文字消息。
- **`brief.md` 五问答复**：`brief` 输出在“一句话结论”后增加 `## 五问答复（case_brief.five_questions 摘要）`，用 5 条要点概括保护对象、同族/文献关联、当前法律状态、同主题分布与可展示/引用权利，异常查询/来源标注 `access_error=...`。
- **许可边界与鲁棒对齐（1.2 精修）**：每个来源输出 `license_boundary{field_scope_declared, display_scope_effective{metadata, display_allowed, can_quote, title_limit, abstract_limit, claims_limit, claim_version_limit}, retention, confidentiality, attribution, redistribution, declared_missing, status, note}`；`status` 为 `complete` 或 `partial_not_declared`。未声明的 `permitted_fields`/`retention`/`confidentiality` 记 `null` 并列入 `declared_missing`，产生 `SP-LICENSE-BOUNDARY-MISSING` 与 `R-LICENSE-BOUNDARY-MISSING`（不重复生成 `R-DATA-*`）；`permitted_fields: []` 视为明确声明。`sources[]`、`case_brief.five_questions.access_and_display_rights.sources[]` 与 `brief.md` 来源行同步体现；`field_mapping` 增加 `LICENSE-BOUNDARY` 行。列表型 `title`/`abstract`/`claims_text`/`text`/`ocr_note` 归并为空格连接标量；`claim_versions[]` 支持 `id/version/date/type/claim_text/excerpt/locator/source_locator` 别名，`family_links[]` 支持 `to/target/target_record_id/record_id`、`type/basis` 与 `locator/source_locator` 别名（含 C2 定位白名单）；`numbers[]` 字典缺 `value`/`number` 时按字段名取号码。
- **兼容性**：不含访问异常与 PDF 附件的既有样例（已声明许可边界）输出口径保持不变（golden 自测 9 查询/26 命中/15 复核项/64 不确定性不变）；未声明许可边界的 bundle 会新增 `SP-LICENSE-BOUNDARY-MISSING` 与 `R-LICENSE-BOUNDARY-MISSING`，属 1.2 精修的预期行为。`pipeline` 升为 `search-patents/1.2`，`field_mapping` 增加 `PDF-TEXT`、`ACCESS-ERROR` 与 `LICENSE-BOUNDARY` 三行（每行仍为 4 键）。
