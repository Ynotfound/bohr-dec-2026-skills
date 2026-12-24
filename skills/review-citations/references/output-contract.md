# 输出契约与 `result.json` 字段规范

`review-citations` 每次 `run` 都会写出：

| 文件 | 内容 |
|---|---|
| `result.json` | 主结果：结构化 finding、claim、citation link、support table、references、sources、numeric/norm/reference checks、uncertainties、not_checked、method、run_log、change_records 与全部 `output_contract` 字段 |
| `report.md` | 供人阅读的 Markdown 报告：概览、摘要计数、findings 汇总表与详情、support table、数值/规范/参考文献元数据核对/未检查/不确定性 |
| `report.html` | 同上内容的静态 HTML（无脚本、无外链） |
| `verification.json` | `verify` 的结果：`{ok, errors, warnings, checks}` |
| `audit.json` | 轻量审计快照：工具/版本、case_id、status、result_digest、verification_ok/errors、summary（不含时间戳，便于确定性比较） |

所有文件 UTF-8 无 BOM、换行 `\n`、JSON 为 `ensure_ascii=False, indent=2` 的稳定序列化；同一输入两次运行的输出字节级一致。

## 1. 顶层字段

`DEFAULT_FIELDS`（始终存在）：

| 字段 | 类型 | 说明 |
|---|---|---|
| `case_id` | string | 来自输入 `case.json`（别名 `caseId`/`id`/`challenge_id`/`task_id`；缺失时由文件名/标题稳定推导并在 `run_log` 记录）；必须与输入一致 |
| `status` | string | `pass` / `issues_found` / `needs_review` / `partial`（见第 3 节） |
| `summary` | object | 可重算的统计：`total_findings`、`by_severity`、`by_facet`、`by_status`、`by_problem_type`、`by_rule`、`requires_review_total`、`advisory_total`、`claims_total`、`cited_claims`、`citation_links_total`、`verdict_counts`、`references_total`、`references_cited`、`references_uncited`、`sources_total`、`sources_with_text`、`version_groups_total`、`numeric_checks_total`、`numeric_checks_failed`、`tables_checked`、`norm_checks_total`、`norm_checks_missing`、`reference_checks_total`、`reference_checks_mismatched`、`not_checked_total`、`uncertainties_total` |
| `task_title` | string/null | 从 `task.md`/`case.json` 标题推导（非契约必需，便于报告展示） |
| `findings` | array | 问题/建议/待复核清单（`F001` 起连续编号，按严重度、文档顺序、字符位置、规则排序） |
| `claims` | array | 从稿件句子与输入 `claims` 提取的主张（`CL001` 起），含强度特征、数字、引用 ID 与 `support` 汇总 |
| `citation_links` | array | 每条正文引用 ↔ 参考文献 ↔ 来源的核查链接（`L001` 起），含 `verdict`、`rule_ids`、`evidence`、`coverage` |
| `support_table` | array | 每个 claim 一行（或每个被引 claim 一行）的支持度汇总表，`verify` 检查与 `claims[].support.verdict` 一致且每个被引 claim 恰有一行 |
| `references` | array | 解析后的参考文献：`ref_id`、`number`、`authors`、`year`、`title`、`venue`、`doi`、`arxiv`、`pmid`、`url`、`raw`、`origin`、`source_type`、`is_preprint`、`retracted`、`corrected`、`cited`、`cited_by`、`parse_quality`、`locator`，以及解析出的 `volume`、`issue`、`pages`、`year_suffix`、`identifier_issues` |
| `sources` | array | 规范化来源摘要：`source_id`、`title`、`authors`、`year`、`venue`、`doi`、`type`、`retracted`、`corrected`、`text_kind`、`text_chars`、`ref_ids`、`locator_text`，以及元数据 `volume`、`issue`、`pages` |
| `version_groups` | array | 同一作品的多版本分组（预印本/正式版），含 `group_id`、`preprint_ref_ids`、`published_ref_ids` 等；`source_links` 记录来源↔参考文献匹配依据 |
| `numeric_checks` | array | 每条数值/统计一致性检查（`K001` 起）：`rule_id`、`check`、`detail`、`status`（`pass`/`fail`/`review`）、`sentence_id`、`pair`、`quote`、`locator` |
| `norm_checks` | array | 6 项规范声明检查：`id`（`N01`–`N06`）、`item`、`status`（`present`/`missing`/`not_checked`）、`severity`、`locator`、`note` |
| `reference_checks` | array | 参考文献元数据核对行：`ref_id`、`source_id`、`field`（`title`/`year`/`doi`/`volume`/`issue`/`pages`）、`reference_value`、`source_value`、`status`（`match`/`mismatch`/`uncertain`/`not_comparable`）、`locator`（参考文献条目定位）、`note`（如标题 Jaccard 值）；仅比较双方都提供的字段，供逐项复核 |
| `uncertainties` | array[string] | 人类可读的不确定性说明：无法解析的 link、仅元数据判定、仅摘要、低置信度 finding、`requires_review` 列表、摘录输入等 |
| `not_checked` | array[object] | 未检查项：`{facet, item, reason, detail?, hint?}`，如 PDF 文本不可用、缺来源文本、摘录过短导致规范/方法/统计检查未执行等 |
| `method` | object | 方法透明度：`name`、`version`、`mode`、`levels_used`、`alpha`、`alpha_source`、`rules`、`thresholds`、`limitations` |
| `run_log` | object | `mode`、`stages`、`inputs`（documents/encoding、case_id、input_files 哈希、warnings、pdf_attempts）、`notes`、`counts` |
| `change_records` | array | 修订记录（见第 5 节） |
| `result_digest` | string | 除去 `result_digest` 本身后结果的规范化 JSON 的 SHA-256，用于比较两次运行是否等价 |
| `contract_mapping` | array | 每个 `output_contract` 字段如何满足：`{contract_field, source_field, action: already_present|aliased|derived:<kind>}`（`kind` 为 `evidence`/`revisions`/`facets`/`typed_findings`/`severity`/`support`/`claims`/`numeric_checks`/`norm_checks`/`references`/`sources`/`uncertainties`/`not_checked`/`method`/`run_log`/`change_records`/`summary`/`status`/`findings`/`generic`；`derived:generic` 为诚实占位对象） |

已知 `output_contract` 字段别名（`rc_contract.FIELD_ALIASES`，大小写/下划线/连字符归一后匹配）：

- `issues`、`problems`、`problem_list`、`issue_list`、`detected_issues` → `findings`
- `citation_verification`、`citation_verifications`、`citation_analysis`、`citation_verdicts`、`citation_checks`、`citation_support`、`claim_support`、`support_links`、`link_checks` → `citation_links`
- `verdicts`、`citation_table`、`support_verdicts`、`claim_verdicts`、`claim_table` → `support_table`
- 没有专门别名的字段（如 `claim_support_table`、`evidence`、`revision_requirements`、`facet_coverage`、`typed_findings`）会自动派生（见下文），也可用 `set_fields` 覆盖；`verdicts` 已映射到 `support_table`
- `norms`、`norm_audit`、`normative_checks`、`normative_issues`、`academic_norm` → `norm_checks`
- `reference_checks`、`reference_verification`、`reference_metadata_checks`、`bibliographic_checks` → `reference_checks`
- `methodology`、`methods`、`approach` → `method`
- `runlog`/`log`/`execution_log` → `run_log`；`changes`/`revision_history`/`patch_records`/`modification_records`/`change_log` → `change_records`
- `overview`/`statistics`/`stats` → `summary`；`caseId`/`challenge_id`/`task_id` → `case_id`；`title` → `task_title`
- `source_list`/`source_assessments`/`sources_checked`/`evidence_sources` → `sources`；`reference_list`/`references_checked`/`bibliography` → `references`
- `number_checks`/`numeric_consistency`/`numeric_audit` → `numeric_checks`
- `uncertainty`/`caveats` → `uncertainties`；`notchecked`/`skipped`/`unchecked`/`out_of_scope`/`excluded_checks` → `not_checked`
- `version_audit`/`source_versions` → `version_groups`；`claim_checks`/`claim_analysis`/`claim_verifications`/`claims_checked` → `claims`

若契约字段既不在默认字段中也没有已知别名，`fill_contract` 会从已完成的结果自动派生内容（`contract_mapping` 记 `derived:<kind>`，并在 `run_log.notes` 列出），不再留下 `null`：

- `evidence`/`*locator*`/`*quote*` → 证据行列表：每条 finding 的主摘录行（`finding_id`/`rule_id`/`kind: "finding"`/`facet`/`locator`/`quote`/`quote_sha256`/`verified`，仅在摘录非空且定位非合成时为 `true`）加上其 `evidence` 明细行（含 `source_id`/`ref_id`/`note`，`verified` 取原布尔值）；
- `revision*`/`recommend*`/`suggest*`/`remediation`/`rewrite`/`improve`/`advice` → 修改建议行：每条 finding 的 `finding_id`/`rule_id`/`facet`/`problem_type`/`severity`/`status`/`locator`/`requires_review`/`suggestion`；
- `facet*`/`coverage`/`checklist`/`scope` → 六个 facet 的 `by_facet` 计数、`facet_findings`（facet → finding id 列表）、`facets_with_findings`、`facets_checked`；
- `typed_findings*`/`*problemtype*`/`*bytype*` → `by_problem_type` 计数与 `findings_by_type`（`fact_error`/`insufficient_evidence`/`normative_issue`/`suggestion` → finding id 列表）；
- `*severity*` → `by_severity` 与 `findings_by_severity`；`*claim*` → `claims`；`*verdict*`/`*support*` → `{support_table, verdict_counts}`；`*numeric*`/`*statistic*`/`*number*` → `numeric_checks`；`*norm*`/`*ethic*` → `norm_checks`；`*reference*`/`*bibliograph*` → `references`；`*citationlink*`/`*citationverif*` → `citation_links`；`*source*` → `sources`；`*uncertain*`/`*caveat*`/`*limitation*` → `uncertainties`；`*notchecked*`/`*unchecked*`/`*skip*` → `not_checked`；`*method*`/`*approach*` → `method`；`*log*` → `run_log`；`*change*`/`*history*`/`*record*` → `change_records`；`*summary*`/`*overview*` → `summary`；`*status*` → `status`；`*finding*`/`*issue*`/`*problem*` → `findings`；
- 其他未识别名字 → 诚实占位对象 `{note, case_id, status, summary}`（说明该字段非原生输出、完整内容见标准字段）。

`--extra` 的 `set_fields` 在自动派生之前应用，可覆盖任意派生值（此时映射记 `already_present`）；若手工把契约字段改成 `null`，`verify` 仍报 `contract field is null`。

## 2. 核心对象结构

### 2.1 Finding

```json
{
  "id": "F001",
  "rule_id": "S05",
  "facet": "citation_support",
  "facet_label": "引用支持",
  "problem_type": "insufficient_evidence",
  "problem_type_label": "证据不足",
  "severity": "major",
  "severity_label": "重要",
  "status": "issue",
  "requires_review": false,
  "advisory": false,
  "title": "Claim strength exceeds what the cited source shows",
  "claim": "Previous preclinical work proved that ZX-17 eliminates syndrome Q in all patients [1].",
  "quote": "Previous preclinical work proved that ZX-17 eliminates syndrome Q in all patients [1].",
  "quote_sha256": "…",
  "loc": {"doc": "synthetic_paper.md", "section": "Introduction", "section_kind": "introduction", "paragraph": 2, "sentence": 4, "line": 7, "char_start": 860, "char_end": 946, "locator": "synthetic_paper.md §Introduction ¶2 S4 L7 [860-946]"},
  "locator": "synthetic_paper.md §Introduction ¶2 S4 L7 [860-946]",
  "reason": "判断依据（引用具体句子/数值/来源句子）",
  "suggestion": "可操作修改建议",
  "confidence": "medium",
  "judgment": "partially_supported",
  "verdict_label": "部分支持",
  "evidence": [ … ],
  "rule_group": "S05",
  "claim_id": "CL009",
  "ref_id": "1"
}
```

- 必填校验：`id` 匹配 `F\d{3,}` 且唯一、连续（不连续仅警告）；`rule_id`、`facet`、`problem_type`、`severity`、`status`、`title`、`reason`、`locator` 非空；三种 `*_label` 必须与对应枚举的固定中文一致；`requires_review` 为布尔；`quote_sha256` 等于 `sha256(quote)`；`loc` 非合成时 `text[char_start:char_end] == quote`；`locator == loc.locator`；`claim_id` 若给出必须在 `claims` 中；`ref_id`/`ref_ids` 若给出必须在 `references` 中。
- `status`：`issue`（已确认问题或建议）、`needs_review`（需人工复核）、`pass`（检查通过，不在 findings 中占位）、`not_checked`（未检查，主要在 `not_checked`/`norm_checks` 中）。
- `problem_type`：`fact_error`（事实错误/矛盾）、`insufficient_evidence`（证据不足/过度推断）、`normative_issue`（规范问题）、`suggestion`（建议意见）。
- `severity`：`critical`（撤稿来源等致命问题）、`major`（实质问题）、`minor`（次要/规范/边界）、`info`（提示/建议）。
- 枚举中文固定映射：facet → 事实核验/引用支持/方法设计/统计报告/论证链/学术规范；problem_type → 事实错误/证据不足/规范问题/建议意见；severity → 严重/重要/次要/提示；verdict → 完全支持/部分支持/不支持/无法判定。
- `advisory: true` 的建议性 finding（`A07`、`N02` 等）不计入 `status=issues_found` 的实质问题。

### 2.2 Claim

`claims` 中每条：`claim_id`、`sid`、`doc`、`section`、`section_kind`、`locator`、`loc`、`quote`、`quote_sha256`、`claim_type`（如 `abstract_statement`、`result_statement`、`strong_claim`、`cited_claim`、`input_claim` 等）、`strength`（强断言/普遍/因果/hedge/比较/人群/临床前/观察性/trial/疗效/限定范围/归因/共识线索与否定次数）、`numbers`、`statements`（p 值/显著性方向/边界）、`cited_ref_ids`、`citations`、`in_source`、`source`（`manuscript` 或输入 claim）、`input_id`、`input_ref_ids`、`support`：`{verdict, verdict_label, links, links_detail, notes}`。

`verify` 要求：`quote_sha256` 正确；稿件来源的 claim 其 `loc` 必须与稿件 span 完全一致（输入提供且不在稿件中的 claim 允许 `in_source: false`）；`support.verdict` 必须属于四个 verdict 或为 `null`（未引用且未验证的主张可为 `null`，此时 `verdict_label` 也须为 `null`）；`verdict_label` 与 `verdict` 一致。

### 2.3 Citation link

`citation_links` 中每条：`link_id`、`claim_id`、`occurrence_id`、`sid`、`ref_id`、`ref_number`、`marker`、`resolution`（`number`/`author_year`/`author_year_mismatch`/`numeric_not_found`/`unresolved`）、`verdict`、`verdict_label`、`rule_ids`、`evidence`、`notes`、`coverage`、`shared_tokens`、`best_evidence`、`version_group`、`source_id`、`cited_source_ids` 等。`verify` 检查 `claim_id` 存在、`ref_id`（若非空）存在、`verdict` 合法且 `verdict_label` 对应一致、evidence 条目合法且来源证据的 `source_id` 在 `result.sources` 中。

### 2.4 Reference metadata checks（`reference_checks`）

对每条能匹配到来源记录的参考文献，逐字段比较双方均提供的值：`title`（规范化词集合 Jaccard ≥ 0.6 判 `match`，< 0.25 判 `mismatch`，中间为 `uncertain`）、`year`、`doi`（规范化后）、`volume`/`issue`（去空白、数字去前导零）、`pages`（短横线统一）。每行包含 `ref_id`、`source_id`、`field`、`reference_value`、`source_value`、`status`、`locator`、`note`。`verify` 检查：该字段为数组；每行是对象且 `ref_id`/`field`/`status` 为非空字符串；`status` 取值合法；`ref_id` 必须存在于 `references`；`source_id` 若给出必须存在于 `sources`；`reference_value`/`source_value` 若给出必须为字符串。`summary.reference_checks_total` 与 `reference_checks_mismatched` 由该数组重算一致。

### 2.5 `report.md` 结构

1. 标题与 `case_id`/`status`/`task_title`/`result_digest` 概览；
2. `Summary` 计数表；
3. `## Findings`：完整连续的汇总表（ID、规则、facet、问题类型、严重度、状态、标题、定位、原句摘录），随后 `### Finding details 发现详情` 给出每个 finding 的 `#### Fxxx [RULE] Title` 详情块（定位、原文摘录、理由、修改建议、证据）；
4. `## Claim support`：每个 claim 一行（verdict、链接/规则、claim 摘录与定位）；
5. 数值检查、规范检查、参考文献元数据核对（`reference_checks`）、未检查项、不确定性、方法/版本与修订记录。

报告仅用于人工阅读与复核；`result.json` 是正式机器可读结果。

## 3. `status` 语义

| 值 | 含义 |
|---|---|
| `issues_found` | 至少一条非 advisory 且 `status="issue"` 的 finding（已确认问题） |
| `needs_review` | 没有已确认的实质 issue，但存在 `needs_review`/`requires_review` 条目；或只剩 advisory/info finding 且存在 `uncertainties` |
| `pass` | 检查完成、稿件结构完整，未发现实质问题/待复核项（允许存在 advisory/info 建议且无 uncertainties） |
| `partial` | `--draft` 快照；或输入没有可审稿件、稿件只是摘录（`is_full_manuscript == False`）且没有实质问题；或主流程未预期异常（非 `InputError` 输入校验错误）时的兜底结果（`method.mode: "fallback_partial"`，`findings` 为空，六个 facet 均列入 `not_checked`（`reason: pipeline_exception`），异常写入 `uncertainties`/`run_log.warnings`/`run_log.notes`）；此时相关未执行项列在 `not_checked` 与 `uncertainties` |

优先级：`issues_found` > `needs_review` > `partial`（草稿强制 `partial`；摘录且无 issue 时 `partial`）；`pass` 仅在完整稿件且无实质/待复核项时出现。`status` 绝不因“希望结果好看”而手改；如需改变结果，应修正输入理解或通过有依据的 `--extra add/exclude` 调整 findings。

## 4. `uncertainties` 与 `not_checked`

- `uncertainties` 是字符串列表，自动生成以下类别：无法解析到可验证来源内容的 link；仅依据元数据判定的 link；仅依据摘要的 link；低置信度 finding；`requires_review` finding；输入为摘录的提示；编号文献表存在但无法识别正文引文标记时提示需人工匹配。
- `not_checked` 是对象列表，每项含 `facet`、`item`、`reason`，可有 `detail`/`hint`。常见 reason：
  - `pdf_text_unavailable`（facet `harvest`，`item` 为文件名，`hint` 建议用环境 PDF 工具转文本后 `--with-dir`）；
  - `no_source_texts_provided`（facet `citation_support`，来源仅元数据或缺失，每条缺来源引用各出一条 `E01`/`E02` finding（带 `ref_id`/`claim_id` 与文献元数据），各 link 为 `undetermined`）；
  - `citation_style_not_detected`（facet `citation_support`，编号文献表存在但正文未识别出引文标记，跳过 `D02` 未引检查）；
  - `excerpt_only` / `not_full_manuscript`（facet `academic_norm`、`method_design`、`statistical_report` 等的摘录级未检查，见 `rc_rules` 输出）；
  - `pipeline_exception`（主流程抛出未预期内部异常（非 `InputError`）时的兜底结果：`status: partial`、`findings` 为空、六个 facet 均列入 `not_checked`，异常类型与脱敏后的信息写入 `uncertainties` 与 `run_log.warnings`/`notes`；`result.json`、报告与 `verification.json` 仍会写出并通过 `verify`）；
  - 各 `norm_checks` 中 `status: "not_checked"` 的规范项。
- 结果 `status` 为 `partial` 时必须在 `uncertainties`/`not_checked`/`run_log.warnings` 中说明缺失范围；任何缺失输入都不得被补造成具体数值或来源文本。

## 5. `change_records`、确定性与防篡改

每次 `run` 计算 `result_digest`（结果对象去掉 `result_digest`、`change_records`、`run_log` 三个字段后按键排序、`ensure_ascii=False` 紧凑 JSON 的 SHA-256），并与输出目录旧 `result.json` 比较：

- 首次运行（或 `--fresh`）：`change_records` 只有一条 `revision: 1`，`previous_digest: null`，`additions` 为 findings 数，`notes: "initial run"`（若有 `--draft`/`--extra`/`--suppress` 则 `mode`/备注相应体现）。
- 非 fresh 且输入变化或结果变化：在旧记录后追加新修订（`revision` 递增，`previous_digest` 指向上一版 digest），统计新增/移除的 finding 键、`extra_added`/`extra_excluded`、`suppressed_rules`、`notes`。
- 非 fresh 且结果完全相同（非 draft）：不追加记录，保留原有 `change_records`。
- `result_digest` 不包含 `change_records`/`run_log`，同一输入两次独立运行的 `result.json` 字节一致（`run_log.inputs.input_files` 仅列输入文件名/哈希，不含输出目录或时间戳）。

`verify` 的检查清单（`verification.json.checks`）：findings/claims/citation_links/references/sources/reference_checks 数量、逐字证据条目数、`contract_fields`、`documents` 字符数。错误会导致 `run` 退出码 1（结果仍写出供检查，但不应提交）；修复后必须重跑并确认 `verification: OK`。主流程意外异常（`InputError` 除外：坏 JSON、缺文件、`--extra` 引文不在原文等输入校验错误仍以退出码 2 拒绝且不写结果）不会让 `run` 无结果退出：`run_audit` 会写出上述 `partial` 兜底结果（含脱敏后的异常说明与最小 `case_id`），CLI 打印 `WARNING`。

## 6. 用 `verify` 校验正式输出

```sh
python -B -X utf8 /skills/weekly-skill/scripts/review_citations.py verify /app/output/result.json /input/case.json --task /input/task.md
```

也可对新的输入目录运行 `verify /app/output/result.json /input`。`verify` 只读输入与结果文件，不修改结果；退出码 0 表示 `ok: true`。如果输入包含 PDF 等额外材料，记得传入相同的 `--with-dir` 参数，否则会因文档集合不一致而报错。
