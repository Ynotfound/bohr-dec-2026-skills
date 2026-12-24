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
| context_span | object\|null | 继承时的上下文 `{snippet, paragraph_id, char_start, char_end}` |
| confidence | object | `{level: high|medium|low, basis: [token...]}`（见 §5.2） |
| checks | array | 该 claim 的检查项 `{code, severity, message}` |
| extraction_method | string | `heuristic-rules 3.5.0`（规则抽取）、`agent-curated 3.5.0`（策展绑定）、`auto-fill 3.5.0`（--include-auto 补入） |
| curation | object（仅策展 claim） | `{quote, matched: exact\|normalized, paragraph_repaired: bool, relation_source: provided\|alias\|auto\|auto_fallback, text_mode: verbatim\|composed\|restated, rationale: str\|null}`，记录原文绑定与关系来源 |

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
- claims：`claims, assertions, claim_list, 断言, statement, statements, findings, results`
- nanopublications：`nanopublications, nanopubs, 纳米出版物, nanopublication`
- evidence_index：`evidence, evidence_index, evidence_spans, 证据`
- sources：`sources, provenance, 来源, source_metadata`
- uncertainties：`uncertainties, limitations, uncertainty, gaps, 不确定性`
- paper：`metadata`
- status：`status, 状态`；summary：`summary, 摘要`；checks：`checks, 检查`；paragraphs：`paragraphs, 段落`；run：`run`；task：`task`；case_id：`case_id`；duplicate_groups：`duplicates`；ingestion：`ingestion`
- JSON Schema 输入：按 `properties` 的键名逐个映射并回填顶层；未识别键置 null 且 `present=false`。

## 16. verify 问题代码（problems[].code）
结构与契约：`NOT_AN_OBJECT`、`SCHEMA_MISSING_FIELD`、`SCHEMA_TYPE`、`BAD_STATUS`、`CASE_ID_MISMATCH`、`CONTRACT_FIELDS_MISSING`、`DUPLICATE_ID`、`COUNT_MISMATCH`、`SUMMARY_MISMATCH`、`PARAGRAPH_DRIFT`、`RECOMPUTE_DRIFT`、`INPUT_ERROR`。
证据：`EVIDENCE_ROUNDTRIP_FAILED`、`EVIDENCE_OFFSETS_OUT_OF_RANGE`、`EVIDENCE_PARAGRAPH_UNKNOWN`、`EMPTY_EVIDENCE`、`EVIDENCE_INDEX_ROUNDTRIP_FAILED`、`QUALIFIER_OFFSETS_INVALID`。
策展模式（`run.mode` 以 `curated` 开头）：`CURATION_QUOTE_MISMATCH`（curation.quote 规范化后与 snippet 不一致或 matched 非法）、`CURATION_FLAG_MISSING`（curated 模式但 run.curated≠true）、`NANOPUB_ID_MISMATCH`（claim 内容与 nanopub_id 哈希不一致）；此时以完整性/一致性检查替代规则重算 `RECOMPUTE_DRIFT`。
Claim：`RELATION_NOT_IN_VOCAB`、`RELATION_GROUP_MISMATCH`、`CONFIDENCE_BASIS_MISSING`。
Nanopublication：`NANOPUB_MISSING_FIELD`、`NANOPUB_LINK_MISMATCH`、`NANOPUB_ASSERTION_MISMATCH`、`NANOPUB_PROVENANCE_MISMATCH`、`NANOPUB_SOURCE_MISSING`。
说明：verify 报告 `{ok: bool, problems:[{code, detail}], stats:{claims, paragraphs, problems, status}}`；最多列 80 条 problems；`ok=false` 仍退出 0。
