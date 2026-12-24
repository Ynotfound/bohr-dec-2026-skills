# 字段字典（schema / field dictionary）

所有偏移为半开区间 `[char_start, char_end)`，相对 `paragraphs[].text`（空白折叠后的段落文本）；UTF-8 无 BOM、LF、`ensure_ascii=False`。

## 1. 顶层结果字段（result.json）
| 字段 | 类型 | 说明 |
|---|---|---|
| case_id | string | 来自输入的 case_id/caseId/id；缺失时 `unknown-<hash>`；fallback 保留可用值 |
| status | enum | `success` / `partial` / `cannot_determine` / `failed`（判定见 rules.md §5） |
| task | any | 输入任务描述（task/task_description/instruction），原样保留 |
| output_contract | any | 输入契约（dict/数组/字符串/JSON Schema），原样保留 |
| output_contract_fields | object | `{name: {mapped_to, present, note}}`，记录契约字段到 canonical 的映射 |
| change_log | array | 确定性步骤记录 `{change_id: CH001..., stage, action, detail}`（见 §17） |
| paper | object | 规范化来源元数据（见 §2） |
| paragraphs | array | `{id, page, section, text}`（见 §3） |
| claims | array | 原子 claim 列表（见 §4） |
| nanopublications | array | 每 claim 一个 nanopublication（见 §6） |
| evidence_index | array | 每条 claim 对应一条证据索引（见 §7） |
| sources | array | 来源记录（见 §8） |
| duplicate_groups | array | 重复组（见 §9） |
| uncertainties | array | 不确定/降级记录（见 §10） |
| checks | array | 所有 claim 检查扁平列表（见 §11） |
| summary | object | 汇总计数（见 §12） |
| ingestion | object | 接入统计与跳过项（见 §13） |
| run | object | 运行元数据（见 §14） |
| （输入自定义字段） | any | 不属于已识别 schema 的顶层键原样保留（如 fictional/note/question） |

## 2. paper（规范化来源）
`title`(str|null)、`authors`(list[str]|null)、`year`(int|null)、`doi`、`venue`、`version`、`url`、`identifier`（str|null）、`missing_fields`（缺失的 title/authors/year/doi/venue/version 名称列表）、`source_id`（`urn:nanopub:source:<sha12>`，由可用元数据确定性哈希）。

## 3. paragraphs[]
`id`（p1..pn）、`page`（int，来自 page 字段/分页符）、`section`（str|null）、`text`（规范化段落文本；所有偏移与 snippet 以它为准）。

## 4. claims[]
| 字段 | 类型 | 说明 |
|---|---|---|
| claim_id | string | C001、C002…（按出现顺序） |
| nanopub_id | string | `urn:nanopub:claim:<sha12>`（case_id+段落+偏移+文本） |
| text | string | 原子断言文本：默认等于 evidence.snippet；主语继承时为组合文本；策展（curated）时可为忠实重述（见 curation.text_mode） |
| subject | string\|null | 主语（可能是 of 短语的中心名词等启发式结果） |
| relation | enum(17) | 受控关系（见 §5） |
| relation_group | enum(5) | causal/quantitative/comparative/descriptive/epistemic |
| object | string\|null | 宾语/数值/比较或因果对象，≤120 字符 |
| negation | bool | 是否含否定线索 |
| qualifiers | array | `{type, text, char_start, char_end}`，最多 4 个；跨度满足 `text[start:end].endswith(text)` 且 `len(slice) <= len(text)+30` |
| evidence | object | `{snippet, paragraph_id, page, section, char_start, char_end, sentence_index}`；`paragraph.text[start:end]==snippet` |
| evidence_type | enum | `direct` / `indirect`（推断拆分或模糊/推测线索） |
| hedges | list[str] | 命中的模糊词（may/might/could/likely/可能/推测…） |
| split_kind | enum | root/semicolon/coord/contrast/concessive/inference/causal；策展 claim 固定为 `curated` |
| subject_inherited | bool | 是否从上一从句继承主语 |
| context_span | object\|null | 继承时的上下文 `{snippet, paragraph_id, char_start, char_end, subject?}` |
| confidence | object | `{level: high|medium|low, basis: [token...]}`（见 §5.2） |
| checks | array | 该 claim 的检查项 `{code, severity, message}` |
| extraction_method | string | `heuristic-rules 3.6.0`（规则抽取）、`agent-curated 3.6.0`（策展绑定）、`auto-fill 3.6.0`（--include-auto 补入） |
| curation | object（仅策展 claim） | `{quote, matched: exact\|normalized\|ellipsis, paragraph_repaired: bool, relation_source: provided\|alias\|auto\|auto_fallback, text_mode: verbatim\|composed\|restated, rationale: str\|null}`，记录原文绑定与关系来源 |

## 5. 受控词表
### 5.1 关系与分组（RELATION_GROUPS）
- causal：`causes`、`leads_to`
- quantitative：`increases`、`decreases`、`no_effect`、`enhances`、`inhibits`、`activates`、`has_value`
- comparative：`outperforms`、`equals`、`associated_with`
- descriptive：`contains`、`shows`、`indicates`、`states`
- epistemic：`suggests`

关系线索表见 `references/rules.md` §2。

### 5.2 confidence.basis 记号
`direct_evidence` / `inference_marker`；`verbatim_evidence` / `composed_subject_inheritance` / `restated_evidence`（策展重述） / `non_verbatim_text`；`relation_mapped` / `relation_generic`；`numeric_supported` / `numeric_unsupported` / `no_numeric_values`；`hedge:<词>`；`qualifiers:<数量>`；策展追加 `agent_curated` 与 `curated_quote_exact` / `curated_quote_normalized`。
级别：low（证据外数值，或 indirect 且无映射关系或有 hedge）→ high（direct+非 states+无 hedge+片段≤220 字符）→ 其余 medium；策展 claim 若提供 `confidence` 且无证据外数值，采用该等级。非校准概率。

### 5.3 qualifiers[].type
`temperature`、`ph`、`duration`、`dose_or_concentration`、`sample_size`、`condition`、`context`、`comparison`、`cause`。

## 6. nanopublications[]
| 字段 | 说明 |
|---|---|
| id | 与 claim.nanopub_id 一致 |
| assertion | claim 投影：`claim_id, text, subject, relation, relation_group, object, negation, qualifiers` |
| provenance | `{evidence: {snippet, evidence_type, locator:{paragraph_id,page,section,char_start,char_end,sentence_index}, context_span}, source: {source_id, title, authors, year, venue, doi, version}}` |
| publication_info | `{created: null, ...}`（无时间戳，确定性） |
| confidence | 与 claim.confidence 相同 |
| checks | 与 claim.checks 相同 |

## 7. evidence_index[]
第 i 条对应 claims[i-1]：`{evidence_id: E001..., claim_id, paragraph_id, page, section, char_start, char_end, snippet, length, verbatim: bool, evidence_type}`；`verbatim=true` 当且仅当 `paragraph.text[start:end]==snippet` 且非空。

## 8. sources[]
`{source_id, title, authors, year, venue, doi, version, url, identifier, missing_fields, paragraph_count}`。

## 9. duplicate_groups[]
`{kept: claim_id, normalized: 规范化文本（小写、空白折叠、去首尾标点）, duplicates: [{claim_id: D001..., paragraph_id, page, char_start, char_end}]}`；保留首次出现，重复项不生成 claim。

## 10. uncertainties[]
`{uid: U001..., code, severity: info|warn|error, message, related_claim: claim_id|null}`。代码表见 `references/rules.md` §4。

## 11. checks[]（扁平）
`{claim_id, code, severity, message}`；另见 claim.checks（每 claim 的检查列表）。

## 12. summary
`paragraphs, sentences, raw_clauses, claims, duplicates_removed, direct, indirect, curated（带 curation 的 claim 数）, restated（其中 text≠snippet 且非继承的条数）, confidence{high,medium,low}, relations{relation:count}, check_counts{code:count}, uncertainties{info,warn,error}, evidence_verbatim（verbatim 为 true 的条数）, source_missing_fields[]`。

## 13. ingestion
`norm_rule`（collapse_whitespace）、`blocks_found`、`paragraphs`、`text_chars`（预算内字符数）、`skipped[]`（`{source, reason}`，如 pdf_text_unavailable、needs_text_extraction、unsupported_extension…）、`long_paragraphs_split`、`discovered_files[]`（按目录自动发现的同目录材料）；`curate` 时含 `curation: {provided, accepted, rejected, include_auto, auto_added, rejected_items[]}`（策展失败回退时含 `curation_error`）；fallback 时含 `fallback: true` 与 `reason`。

## 14. run
`skill=reading-nanopubs`、`version`、`command`（run/candidates/curate/demo/benchmark/prepare/verify…）、`input`（相对或输入标签）、`deterministic=true`、`curated`（bool）、`mode`（rule-based-extraction / curated-agent+deterministic-export / curation-fallback-auto / fallback-honest-empty / naive-one-claim-per-paragraph）、`notes[]`。

## 15. output_contract 别名表（契约/文本键）
- claims：`claims, assertions, claim_list, claims_list, claim_items, claim_records, atomic_claims, atomic_claim, extracted_claims, knowledge_claims, knowledge_units, knowledge_triples, triples, assertion_list, 断言, 声明, 声明列表, 原子断言, statement, statements, findings, results`
- nanopublications：`nanopublications, nanopublication, nanopubs, nanopub, nanopub_list, nanopub_records, nanopub_claims, 纳米出版物`
- evidence_index：`evidence, evidence_index, evidence_spans, evidence_list, evidences, evidence_records, evidence_table, quotes, 证据, 证据片段, 证据定位`
- sources：`sources, source, source_list, provenance, provenance_records, source_info, source_metadata, 来源, 来源信息, references, citations, bibliography`
- uncertainties：`uncertainties, limitations, uncertainty, gaps, caveats, unresolved_items, open_questions, limitations_and_uncertainties, 不确定性, 局限`
- paper：`metadata, paper_metadata, article_metadata, source_metadata_info`
- status：`status, run_status, completion_status, 状态, 运行状态`；summary：`summary, stats, statistics, 摘要, 统计`；checks：`checks, check_results, validation, 检查, 自检`；paragraphs：`paragraphs, paragraph_list, text_paragraphs, 段落, 原文段落`；task：`task, task_text, task_description, instruction, instruction_text, user_task, 任务, 任务说明`；run：`run`；case_id：`case_id`；duplicate_groups：`duplicates, duplicate_groups`；ingestion：`ingestion`
- change_log：`change_log, changelog, change_records, change_notes, change_history, revision_log, edit_log, modification_log, audit_log, history, 变更记录, 修改记录, 变更日志`
- 字段名保护：以下划线/结尾为 `_id`/`_ids`/`_count`/`_counts` 的字段不参与子串别名匹配（如 `source_id` 不会误映射为 `sources`）。
- JSON Schema 输入：按 `properties` 的键名逐个映射并回填顶层；仅 `required` 列表或完整字段表时递归解析 `schema/fields/required_fields/output_fields/expected_fields/columns/keys/contract/output_contract/items/required`；Markdown 表格取每行第一列（跳过表头/分隔行）；围栏 JSON 文本先抽 JSON；未识别键置 null 且 `present=false`。

## 16. verify 问题代码（problems[].code）
结构与契约：`NOT_AN_OBJECT`、`SCHEMA_MISSING_FIELD`、`SCHEMA_TYPE`、`BAD_STATUS`、`CASE_ID_MISMATCH`、`CONTRACT_FIELDS_MISSING`、`CHANGE_LOG_INVALID`、`SOURCE_ID_MISMATCH`、`DUPLICATE_ID`、`COUNT_MISMATCH`、`SUMMARY_MISMATCH`、`PARAGRAPH_DRIFT`、`RECOMPUTE_DRIFT`、`INPUT_ERROR`。
证据：`EVIDENCE_ROUNDTRIP_FAILED`、`EVIDENCE_OFFSETS_OUT_OF_RANGE`、`EVIDENCE_PARAGRAPH_UNKNOWN`、`EMPTY_EVIDENCE`、`EVIDENCE_INDEX_ROUNDTRIP_FAILED`、`QUALIFIER_OFFSETS_INVALID`。
策展模式（`run.mode` 以 `curated` 开头）：`CURATION_QUOTE_MISMATCH`（curation.quote 规范化后与 snippet 不一致或 matched 非法；ellipsis 按省略号分段顺序复核）、`CURATION_FLAG_MISSING`（curated 模式但 run.curated≠true）、`NANOPUB_ID_MISMATCH`（claim 内容与 nanopub_id 哈希不一致）；此时以完整性/一致性检查替代规则重算 `RECOMPUTE_DRIFT`。
Claim：`RELATION_NOT_IN_VOCAB`、`RELATION_GROUP_MISMATCH`、`CONFIDENCE_BASIS_MISSING`。
Nanopublication：`NANOPUB_MISSING_FIELD`、`NANOPUB_LINK_MISMATCH`、`NANOPUB_ASSERTION_MISMATCH`、`NANOPUB_PROVENANCE_MISMATCH`、`NANOPUB_SOURCE_MISSING`。
说明：verify 报告 `{ok: bool, problems:[{code, detail}], stats:{claims, paragraphs, problems, status}}`；最多列 80 条 problems；`ok=false` 仍退出 0。必需顶层键（`gs`）为：case_id、status、task、output_contract、paper、paragraphs、claims、nanopublications、evidence_index、sources、duplicate_groups、uncertainties、checks、summary、output_contract_fields、change_log、ingestion、run。

## 17. change_log（变更记录）
确定性处理步骤数组，`change_id` 自 `CH001` 连续编号，每条 `{change_id, stage, action, detail}`（detail ≤300 字符）。固定顺序与可能出现的 action：
- `stage=input`：`parse_input`（case_id、段落数、原始从句数、text_chars、跳过材料数）；`skip_material`（每个跳过材料至多 8 条：来源与原因）；`auto_discover_materials`（自动发现文件列表）。
- `stage=split`：`split_long_paragraphs`（超长段切分数量 >0 时）。
- `stage=extract`：`rule_extraction`（规则版本、原始/保留条款数）。
- `stage=curate`：`bind_curated_claims`（provided/accepted/rejected/include_auto/auto_added）；`reject_curated_item`（前 5 个被拒条目 index 与 reason）；`autofill_remaining_clauses`（--include-auto 补入数）；`curation_fallback`（策展文件不可用回退自动抽取）。
- `stage=dedup`：`group_duplicates`（重复组数与去除数，仅有重复组时）。
- `stage=cap`：`truncate_claims`（超过 400 条或结果 1.2MB 截断时）。
- `stage=check`：`flag_numeric_conflict`（发现跨 claim 数值冲突时，仅标记）。
- `stage=contract`：`backfill_contract_fields`（契约字段总数、present 数、null 回填数；未识别字段在 output_contract_fields 中 present=false 并提示用证据定位诚实补充）。
- `stage=export`：`write_result`（最终 status、mode、claims、nanopublications、evidence_verbatim、deterministic=true）。
- `run-fallback` 路径：`stage=fallback` 的 `input_error`/`internal_error`（或 `curate-fallback` 的 `curation_fallback`）+ `stage=export` 的 `honest_empty_result`（注明 status=cannot_determine、claims 数、无编造内容）。
- 相同输入逐字节一致；无时间戳/随机数。`verify` 校验 change_log 为对象数组且每条含非空 `stage`/`action`，否则报 `CHANGE_LOG_INVALID`。
