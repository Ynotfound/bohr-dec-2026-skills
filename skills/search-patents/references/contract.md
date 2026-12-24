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
     "license_level": "green|yellow|red", "license": "许可说明", "notes": ""}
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

要点：`numbers` 可写 `{type, value}` 列表、字符串列表或类型映射；`type` 取 `publication/grant/application/priority/pct_application/unknown`。`source_locator` 必填（缺失时工具补 `records[<id>]` 并告警）；`claim_versions` 与法律状态观察各自带定位与日期。`fields.ocr_boundary: true` 表示 OCR 合并或边界不清。来源的 `query_date`/`version` 用于证据标注。可选 `eval` 字段只用于自测 `compare`（`queries[].eval.expected_hits`、`expected_flags`），生产运行忽略。

`auto` 对结构化 `case.json` 做启发式抽取：递归定位 `output_contract`、记录数组、查询数组与许可字段，生成 bundle 并写入 `_auto_generated: true` 与 `_todo`（并保留输入中的 `synthetic` 标记）；必须核对补齐后再 `run`。若材料是 PDF/OCR/论文文本，由 Agent 用环境工具读取后手工填入上述结构。

手工整理 bundle 时，记录顶层也可直接写平铺字段（`title`/`name`/`patent_title`、`abstract`/`summary`、`claims_text`/`claims`、`text`/`description`、`keywords`、`applicants`、`inventors`、`ipc_cpc`、`citations`、`authors`、`venue`、`language`、四个日期、`year`、`ocr_note`）：`fields` 缺少对应规范键时由 `sp_pipeline._prepare_record` 自动并入；`numbers` 为 `[]` 或 `{}` 时视为未提供，允许从平铺号码字段抽取；`locators` 可为字符串（按单元素数组处理）。`verify` 允许的定位来源为记录的 `source_locator`/`locators`/`status_locator`、`claim_versions[].source_locator`、`legal_status_observations[].source_locator` 与 `family_links[].locator`（字符串经 `as_list` 归一）。

## 2. `result.json`

`run` 输出到 `<outdir>/result.json`（正式运行时 `<outdir>` 为 `/app/output`）。顶层字段：

| 字段 | 含义 |
| --- | --- |
| `case_id` | 保留输入标识 |
| `status` | `ok` 或 `partial`（有无效查询、未登记来源、案件/来源登记缺失或 bundle 条目问题时为 `partial`；`run` 内部异常时的兜底结果同样为 `partial` 并记 `SP-RUNTIME-ERROR`） |
| `run_status` | `{state, completed, not_completed, reasons}`：如实列出未完成项（官方登记核验、扩展同族、权利要求范围比对等） |
| `query_results` | 按输入顺序的查询结果：`query_id/type/input/normalized/status/hits/hit_count/screened_out/restricted_items/near_misses/scope/rules_applied/flags/uncertainty_codes/notes` |
| `candidates` | 跨查询去重候选：`record_id/kind/title/observed_family_id/source_id/license_level/queries/best_score` |
| `evidence` | 每查询一条证据记录：检索范围、规则、命中依据与定位、筛选出局项、受限项 |
| `sources` | 实际涉及的来源：名称、版本、查询日期、许可级别、展示策略与降级说明 |
| `families` | 专利观察族列表与口径（`observed_links_only`、`exhaustive: false`） |
| `legal_status` | 每件专利的法律状态评估（观察值、官方登记是否已核验、冲突、需人工复核）与 `tracking` 时间线：`timeline`、`status_changes`、`change_count`、`latest_observed_status`、`change_detected`、`observations_total/observations_shown/observations_restricted`；仅反映语料观察的变化序列，不代表官方登记历史 |
| `restricted_items` | 红级来源条目（无原文） |
| `uncertainties` | 去重排序的不确定性列表 `{code, scope, message}` |
| `limitations` | 固定与动态限制说明（不构成法律意见、非穷尽同族、未核验官方状态等） |
| `summary` | 计数：查询、命中、候选、同族、受限、警告、许可分布等 |
| `contract_mapping` | `mapped`/`unmapped`：原 `output_contract` 键到规范字段的映射与未映射键 |
| `output_contract` | 原契约原样回显 |
| `case_brief` | 结构化答复：`five_questions`（`what_is_protected`/`family_relations`/`current_legal_status`/`same_topic_landscape`/`access_and_display_rights`）、`completeness`、`one_line`、`review_queue_size`、`disclaimer` |
| `review_queue` | 待人工复核清单：`{scope, code, message, locator, suggested_action, priority}`，`high` 优先、确定性排序；复核码表见 `references/checklists.md` 与 `assets/query_templates.json` |
| `field_mapping` | `{version: "FIELD-MAP-1", rows: [{input_field, bundle_field, result_field, rule}], note}`：输入→bundle→结果字段对应表 |
| `reproduce` | `{pipeline, bundle_sha256, bundle_version, commands, note}`：`bundle_sha256` 为规范化 JSON 的 SHA-256，`commands` 列出可复现的 `run`/`verify` 命令 |
| `change_log` | 确定性变更记录（只用输入日期，不用系统时钟） |
| `verification` | `verified`、`core_sha256`、检查统计与失败项 |

`output_contract` 保留规则：契约中的每个键都出现在 `result.json` 顶层。键名对应规范字段（见 `sp_pipeline.CONTRACT_ALIASES`，如 `search_results→query_results`、`evidence_records→evidence`、`uncertainty→uncertainties`）时填规范值；契约值为嵌套 dict 时递归保留子键；其余未知键填 `null` 并记入 `contract_mapping.unmapped`，不复制示例值、不编造内容。`case_id` 始终使用输入标识。

命中 `hits[]` 字段：`record_id/kind/rank/score/title/abstract/claims_excerpt/claim_versions/numbers_normalized/ipc_cpc/applicants/match_basis/family/legal_status/source/license/locators/flags/uncertainty_codes/ocr_boundary`。黄级来源仅短引并 `truncated`，红级不进入命中。

## 3. `verify` 自查

`patents.py verify <result.json> <bundle.json>` 独立复核并输出 `{ok, verified, core_sha256, checks_passed, checks_total, checks, failures}`，任一失败退出码 1：

1. `C1-CONTRACT-PRESERVED`：原 `output_contract` 键全部出现在结果顶层。
2. `C2-NO-FABRICATION-EVIDENCE`：所有命中与受限项 `record_id` 存在于 bundle；所有定位来自 bundle 记录或其结构定位；每条命中至少 1 个定位、1 条匹配依据、来源已登记。
3. `C3-FAMILY-OBSERVED-ONLY`：族声明 `observed_links_only`、`exhaustive: false`、`claim_scope_equal: "unknown"`；链接依据只允许观察类；命中的族成员与 `families.items` 一致。
4. `C4-LEGAL-STATUS-HONESTY`：无官方新鲜观察时不得声称已核验官方登记，`current_official_status` 必须为 `unknown`；冲突时保留双方并标人工复核；命中透传法律不确定性标记；`tracking` 必须与 `observations` 按 `as_of` 复算的时间线一致（`latest_observed_status`/`status_changes`/`change_count`/`change_detected`），红级受限观察不得出现在 `observations` 或 `timeline` 中。
5. `C5-LICENSE-GATING`：红级记录不进入命中/候选，受限条目不含原文；黄级短引不超过 160 字符（标题 200）并声明 `fields_withheld`；命中许可级别与按来源/记录推算的级别一致；红级记录的法律状态观察必须全部隐去（`observations` 为空、`restricted_observations` 等于 bundle 中该记录观察数），黄级法律状态 `raw_text` 同样受 160 字符限制。
6. `C6-NUMBER-FORMAT`：规范化号码符合 `CC-核心[-校验位][-KIND]`，`base_key` 符合 `CC:核心`（缺国家前缀时 CC 记 `??`）。
7. `C7-ORDER-AND-COUNTS`：`hit_count == len(hits)`，分数降序且同分按 `record_id` 升序，无重复命中；查询编号与顺序同 bundle。
8. `C8-OCR-BOUNDARY`：带 `ocr_boundary` 的记录在命中中透传标记与 `U-OCR-BOUNDARY`，权利要求版本继承标记。
9. `C9-CASE-ID`：`case_id` 与 bundle 一致。
10. `C10-DETERMINISM-REBUILD`：按 bundle 重算的核心结果与 `result.json` 去 `verification` 后逐字节一致；`RESULT-DIGEST` 另外核对 `verification.core_sha256`，手改结果会被发现。

`ledger.json` 为同次运行的审计副本（含各查询证据与规则编号）；`verify.json` 为自查输出；`brief.md` 为 `result.json` 的紧凑确定性摘要（`run`/`demo` 自动写出，`patents.py brief <result.json> [<输出文件>]` 可重建，仅作阅读辅助，字段与证据以 `result.json` 为准）。这些均为中间/辅助材料，正式交付结果写入 `/app/output/result.json`。

## 4. 1.1 版增强字段与兼容规则

- **输入别名与宽松输入**：整理 bundle 时接受字段别名并归一（如 `publication_number`/`pub_number`/`grant_number`/`patent_number`/`application_number`/`priority_number`/`pct_number`/`number` 等扁平号码键，`priority_numbers`/`priorities`/`priority_claims`，来源字段 `license`/`access_level`/`level`/`tier`、`accessed`/`retrieved`/`last_checked`/`date`、`name`/`title`、`version`/`edition` 等）。字符串形式的 `keywords/ipc_cpc/applicants/inventors/authors/citations/locators/references/cited_by` 自动转为单元素数组；`sources` 可用 `source_id` 映射的 dict 代替数组。`records`/`queries` 仍必须是数组，否则报 `SP-BUNDLE-RECORDS`/`SP-BUNDLE-QUERIES`。
- **记录字段推导**：缺 `kind` 时按内容推断（有号码→patent；仅 `authors/year/venue`→literature）；观察未写 `source_id` 时继承记录 `source_id`；`source_locator` 缺失仍补 `records[<id>]` 并告警；OCR 标记可由 `ocr/ocr_boundary/ocr_note` 等别名触发并进入 `review_queue`。
- **查询类型别名**：`number/号码/专利号`、`topic/主题/关键词/keyword`、`family/同族` 等经 `query_type_alias` 归一；号码查询可由 `number/patent_number/query_number/text/query/value` 等键提供号码；主题查询的 `keywords/ipc_cpc/seed_numbers` 可为字符串或数组；字符串查询与别名归类由 `auto` 草稿生成时处理。
- **输出契约别名**：`CONTRACT_ALIASES` 覆盖 `input_id/case_id`、`answer/report/conclusion/findings/key_findings/summary` → `case_brief`，`candidate_patents/ranked_results/documents/bibliography` → `candidates`，`query_log/search_trace/provenance_records/references/citations` → `evidence`，`sources_used/access_rights/licenses/license_levels` → `sources`，`missing_items/gaps/omissions` → `limitations`，`conflicts/risk_flags` → `uncertainties`，`human_review/review_items` → `review_queue`，`family_analysis` → `families`，`legal_status_checks` → `legal_status`，`blocked_items/withheld_items` → `restricted_items`，`reproduce_steps` → `reproduce` 等；未识别键仍填 `null` 并记入 `mapped/unmapped`。
- **`run` 兜底**：内部异常时 `run` 仍写出诚实 `result.json`（`status: "partial"`、`SP-RUNTIME-ERROR`、空查询结果、`summary` 计数为 0、`change_log` 记 `run_failed`、`output_contract` 键齐备且置 `null`）以及 `verify.json`/`ledger.json`，退出码 1；不伪造命中或状态。命令行未知命令、文件读取失败等仍返回退出码 2 并只打印简短错误。
- **紧凑摘要**：`run`/`demo` 额外写出 `brief.md`（一句话结论、未完成项、查询与前三命中、同族、法律状态、复核队列、不确定性代码计数、来源许可与复现信息），`brief` 子命令可对任意 `result.json` 重建；摘要不改变 `core_sha256`。
- **配套材料**：`references/checklists.md` 给出逐项核对清单与复核码说明；`assets/query_templates.json` 提供机器可读检索式模板（`QT-1`）、字段别名、许可关键词、复核码与 11 项自查清单（C1–C10 + `RESULT-DIGEST`）。
