# 记录规范化、去重、检索评测与两轮筛选

实现位于 `scripts/slr_core.py` 与 `scripts/slr_query.py`。

## 1. 记录规范化（`normalize_records`）

- 记录列表自动定位：在 case JSON 中寻找形如记录列表的数组（元素为含 title/abstract 等字段的 dict），常见路径为 `records` / `studies` / `items` / `articles` / `文献` 等；辅助的来源或全文映射（`sources` / `documents` / `fulltexts` / `files` / `attachments` 等）会按记录 id、`source_id`、DOI 或标题合并进对应记录，不重复计数。纯文档级条目（只有 `file`/`path`/`content` 等而无可识别记录标识）不会追加成新记录；无可关联字段的条目按跳过处理，合并统计写入 `record_merge_info`（merged/appended/skipped）。
- 字段别名（大小写不敏感，节选）：

| 规范字段 | 别名（英文 / 中文） |
| --- | --- |
| `id` | `record_id`、`rid`、`key`、`source_id`、`bibkey`、`uid`、`code`、`编号`、`记录id`、`记录编号`、`文献id`、`文献编号`、`study_id`、`ref_id` |
| `title` | `title`、`name`、`name_en`、`标题`、`题目` |
| `abstract` | `abstract`、`summary`、`snippet`、`abstract_en`、`摘要` |
| `authors` | `authors`、`author`、`creators`、`authorships`、`作者` |
| `year` | `year`、`publication_year`、`pub_year`、`date`、`published`、`年份` |
| `venue` | `venue`、`journal`、`conference`、`publisher`、`期刊`、`来源` |
| `doi` | `doi`、`DOI`、`identifier_doi`、`doi_url` |
| `url` | `url`、`link`、`href`、`source_url`、`链接` |
| `language` | `language`、`lang`、`语言` |
| `type` | `type`、`study_type`、`publication_type`、`doc_type`、`design`、`类型`、`研究类型`、`文献类型`、`研究设计` |
| `keywords` | `keywords`、`keyword`、`terms`、`subject`、`topics`、`关键词` |
| `fulltext` | `fulltext`、`full_text`、`text`、`content`、`body`、`fulltext_path`、`full_text_path`、`全文`、`正文` |
| `quality` | `quality`、`quality_score`、`appraisal`、`risk_of_bias`、`study_quality`、`质量评价`、`偏倚风险` |

- `doi_norm`：去 `https://doi.org/`、`doi:` 前缀并小写；仅当匹配 `^10\.\d{4,9}/\S+$` 才视为有效 DOI。
- `language` 规范化为 `en/zh/de/fr/es/ja/ru/pt` 等短码（支持 English/中文/英文 等写法）；`type_norm` 识别 rct/cohort/case_control/cross_sectional/systematic_review/meta_analysis/protocol/experiment 等及中文（随机对照试验、队列研究、动物实验 等）；缺失时尝试从文本推断。
- 本地全文/材料文件：记录字段 `fulltext_path`/`full_text_path`（或辅助映射的 `file`/`path` 等）可以是相对 case 目录或搜索目录的路径，支持 `.txt/.md/.html/.htm/.json/.jsonl/.csv/.tsv/.pdf`；读取时 HTML 去标签、JSON 取 `fulltext/full_text/text/content/body/article/abstract` 字段、CSV/TSV 逐行拼接，PDF 依次尝试 `pdftotext`、已安装的 pypdf/PyPDF2/fitz/pdfminer、纯标准库 zlib 文本流解析（详见 `scripts/slr_util.py`）。
- 自动发现：当 case 路径指向真实文件或显式传入 `--fulltext-dir` 时，会在 case 目录、常见子目录（`sources/`、`fulltexts/`、`files/`、`materials/`、`docs/`、`documents/`、`papers/`、`pdfs/`、`input/`）以及 `/input/sources`、`/input/fulltexts`、`/app/work/fulltexts` 等目录中列出材料文件（跳过 `task.md`、`skill.md`、`submission.md`、说明/脚本/缓存/结果 JSON 等），按记录 id/source_id 规范化 token、DOI 与标题词评分为无全文记录自动匹配并载入 `fulltext`；成功加载会记入 `materials.fulltext_loaded_ids`、`materials.extraction_methods` 与 `change_log`（`source_material_loaded` / `material_files_discovered`）。
- `fulltext_path` 无法解析或文件不可读时记录标记 `fulltext_path_unreadable:<name>`，`has_fulltext=false`，并进入 `materials.unreadable_fulltext_ids` 与不确定性，不会导致崩溃；空文件/超大文件（>8MB）/扫描版 PDF 同样按不可读或不含文本处理，不推测缺失内容。
- 来源读取错误：输入记录带 `status`/`retrieval_status` 为 error/fail/unavailable 或 `error`/`retrieval_error` 时，规范记录写入 `retrieval_status="error"`、`retrieval_error` 及标记 `source_error:<detail>`、`fulltext_unavailable_at_source`；缺失全文不会被当作可评价全文，筛选按 `D-fulltext`（E6）处理，并登记 `source_unavailable` 不确定性。`sources` 与 `records` 均保留检索状态与错误文本，供人工复核。
- `_provided`：记录自带的人工筛选决定（`screening.title_abstract`、`screening.fulltext`、`screening_decision`、`decision`、`eligibility`、`eligible`、`title_abstract_decision`、`fulltext_decision` 等）被规范化保存，供筛选阶段使用。

## 2. 去重（`deduplicate`）

- 精确 DOI 相同 → 合并，`reason = "same_doi:<doi>"`。
- DOI 不同或缺失时比较规范化标题（`norm_title`：小写、去重音、仅留字母数字与 CJK）：
  - 同年且作者兼容 → 合并，`reason = "same_title_compatible"`；
  - 同年但作者明确冲突 → 只标记 possible duplicate；
  - 不同年份 → 不合并，仅记入 `possible_duplicates`（如 `same_title_different_year`）。
- 合并时保留信息更完整的记录为主记录（`kept_id`），被合并记录中主记录缺失的字段会补入并记录来源；`duplicates` 列出 `{id, merged_into, reason, match_basis, merged_fields, title}`（`match_basis` 为 `doi` 或 `title`），`method_counts` 汇总各匹配依据次数，`clusters[]` 给出 `{kept_id, merged_ids, merged_field_provenance:[{id, merged_fields}]}` 追溯补全字段来源。
- 去重守恒：`identified = unique + duplicates_removed`，由自检 `dedupe_accounting` 复核。

## 3. 检索式解析与语料评测（`slr_query.py`）

- 语法：字段前缀 `TI:`/`AB:`/`KW:`/`FT:`/`TS:`/`TX:`/`ALL:`（也接受 `=`），布尔 `AND` / `OR` / `NOT`，括号分组，双引号短语；无字段前缀时用 `TS`（全部字段）。
- 匹配：小写、空白折叠；单词做整词边界匹配，短语做子串匹配；`term*` 支持前缀通配。
- 输出：`{query, ok, error, hits, misses, term_stats}`；`term_stats` 给出每个检索词的字段、命中数与命中的记录 id。词项拆分先用 `; , / or and 或 和 与 及` 分隔，再补充整短语与带 `with` 子句，避免长检索串被当成单一短语。
- 检索式语法错误（如未闭合引号）→ `ok=false`、`error` 描述问题、`hits=[]`、`misses` 为全部记录。
- 检索覆盖：`search_strategy.provided_queries[*]` 附带 `hits_included` / `misses_included`，只针对最终纳入记录；若存在漏检，写入 `search_strategy.notes` 并登记 `search_misses_included` 不确定性。离线评测不代表真实数据库检索，`execution_status="not_executed_offline"`。
- 概念块与逐库检索式（`build_search`）：`search_strategy.concepts` 每块形如 `{id, element, boolean, synonyms, controlled_terms:[{term, vocabulary, status:"proposed_not_verified"}], intent}`，`element` 取 population/intervention/comparison/outcome/topic/context；`database_queries` 针对 PubMed（`[Title/Abstract]`）、Web of Science（`TS=(...)`）、Scopus（`TITLE-ABS-KEY(...)`）、Embase（`:ti,ab,kw`）、CNKI（`SU=(...)`）、Google Scholar、generic 分别渲染可粘贴完整检索式，并附 `limits`（年份/语言/类型/检索日期说明）与 `database_declared`/`databases_recommended`。
- 语料验证：`search_strategy.validation` 固定 `scope="supplied_corpus_only"`（只评测所给记录，不代表外部数据库查全率），包含 `combined_boolean`、`hits_included`、`misses_included`、`included_recall`；若严格组合式漏检已纳入研究，另给 `relaxed`（放宽到干预/结局/主题块）的命中、漏检与召回率及说明 `note`。
- 检索日期诚实标注：`search_strategy.search_date = {status:"not_executed_offline", value:null, note:"..."}`；离线不伪造执行日期。若案例提供 `search_date` 等字段则原样保留并说明来源。

## 4. 两轮筛选（`screen_records`）

- 第一轮 `title_abstract`：对所有去重后记录执行排除类标准（含显式与 D-year/D-lang/D-type/D-topic/D-question-topics），未排除者若存在纳入类规则且不满足则排除；无法求值（缺元数据）判 `uncertain`。输出的 `screening.reason_catalog` 列出各理由代码含义与条数，`excluded_reason_ids` 按理由代码汇总被排除/存疑记录 ID。
- 第二轮 `fulltext`：仅对第一轮 `include` 的记录执行全文类标准（如 `D-fulltext`）；`uncertain` 不进入第二轮。
- 决定结构：`{record_id, stage, decision, reason_code, reason, reviewer, rule_ids, evidence, caveats, matched_criteria?, criteria_checked?}`；`reviewer` 取值 `rule_engine`、`case_provided`、`agent_override`。
- 排除/存疑决定必须带 `reason_code` 与 `reason`（自检 `decisions_have_reasons`）；规则证据 `evidence` 例如 `year:value` 或 `type:value`。
- 规则引擎 `include` 决定必须绑定依据：`matched_criteria` 为已通过的纳入条款 ID 列表（无纳入规则时为 `no_exclusion_triggered`），`criteria_checked` 为对应轮次检查过的机器条款 ID；`evidence` 至少包含一条来自 title/abstract/fulltext 的线索句（含 `field`、`locator`、`quote`）；全文轮 include 会继承题目摘要轮已通过的纳入条款（`rule_ids` 与 `matched_criteria` 同步），由自检 `include_decisions_bound` 核验。条款规则支持字段/运算符同义词，详见 `references/protocol.md`。

### 优先级与 overrides

1. agent override（最高）：`overrides.screening[RID] = {stage, decision, reason_code?, reason?, note?, evidence?}`；`stage` 为 `auto`、`title_abstract` 或 `fulltext`。
2. case 自带决定：与规则引擎结论不一致时仍采用自带决定，并写入 `screening.disagreements`（`{record_id, stage, rule_decision, provided_decision, resolution:"provided_decision_applied"}`）。
3. 规则引擎：默认。

校验：`decision=exclude` 的 override 必须同时提供非空 `reason_code` 与 `reason`，否则被拒绝（`override_issues` 例：`exclude_override_requires_reason_code_and_reason`），保留规则结果。每条生效的 override 记入 `override_changes`（`{record_id, stage, from, to, reason}`）与 `change_log`（`screening_override`）；被拒绝的记入 `change_log`（`override_rejected`）与不确定性（`override_issue`）。

## 5. PRISMA 计数（`compute_prisma`）

输出字段：`identified`、`duplicates_removed`、`screened`、`title_abstract_excluded`、`title_abstract_uncertain`、`fulltext_assessed`、`fulltext_excluded`、`fulltext_uncertain`、`included`、`excluded_reasons{title_abstract:{code:count}, fulltext:{code:count}}`、`excluded_reason_ids`、`excluded_ids`、`fulltext_missing`、`fulltext_missing_ids`、`duplicate_ids`、`flow`、`identities`、`consistent`、`included_ids`、`uncertain_ids`。

`flow` 为 10 个顺序框（`identification`、`duplicates_removed`、`screened`、`title_abstract_excluded`、`title_abstract_uncertain`、`fulltext_assessed`、`fulltext_missing`、`fulltext_excluded`、`fulltext_uncertain`、`included`），每框含 `{box, label, n, ids?, by_reason?}`，与计数及明细一一对应，由 `prisma_flow_consistent` 自检核验。

恒等式（自检逐条核对并重算）：

- `identified = duplicates_removed + screened`
- `screened = title_abstract_excluded + title_abstract_uncertain + fulltext_assessed`
- `fulltext_assessed = fulltext_excluded + fulltext_uncertain + included`
- 轮次长度：`len(title_abstract_round) = screened`，`len(fulltext_round) = fulltext_assessed`

`uncertain` 记录不计入纳入，且出现在 `uncertain_ids` 与不确定性登记中，等待人工 overrides。

## 6. 筛选日志模板与伴随产物

- 每条决定的字段、两轮流程步骤、无理由覆盖拒绝规则与证据回退顺序见 `references/templates.md` 第 3 节；可直接复制该表核对结果中的 `screening.decisions`。
- CLI 在同目录额外写出 `screening_log.csv`（每条记录：id、stage、decision、reason_code、reason、matched_criteria、证据定位器/引文、来源），便于在表格软件中复核或作为独立筛选日志交付。
