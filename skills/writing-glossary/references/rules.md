# writing-glossary 判定规则（references/rules.md）

本文件说明 `scripts/` 中可执行规则，便于人工复核与二次开发。所有判定只依赖输入材料，不联网、不调用模型。

## 1. 输入归一化与模式

- 模式取值 `audit` / `build` / `maintain`（别名 `c01` / `c02` / `c03`、`maintenance`/`update`、审查/建设/维护等，也识别字符串中包含 c01/c02/c03 或 build/audit/maintain 的写法）。声明值无法识别时推断：有维护请求 → maintain；有旧术语表行 → audit；否则 build。`mode_source` 记录 `declared` 或 `inferred`。
- `brief` 可内联（含 `task` 内联对象）、`{path/file/...}` 引用、`brief_file`/`task_file` 等文件字段或指向相对 case 文件的路径，回退到同目录 `brief.json`；字段接受别名（field/discipline、direction/focus、targetCount/quantity、topics/keywords、中文键）以及 case 顶层或 `inputs`/`materials`/`task` 等嵌套对象同名键；`domain` 缺失记为 `未声明领域` 并写入诊断。
- 来源字段 `access` 归一化为 `full_text`、`abstract_only`、`metadata_only`、`unread`、`access_failed`、`missing`，接受变体与中文值（全文/仅摘要/仅元数据/未读/未提供/获取失败）。未声明时按内容推断：存在正文（`text` 或非空 `sections`）→ `full_text`，仅有 `abstract` → `abstract_only`，否则 `metadata_only`，并置 `access_inferred=true`。声明 `full_text` 但无正文时：有摘要降级为 `abstract_only`，否则降级为 `unread`，均写入诊断；声明 `abstract_only` 但无摘要降级为 `metadata_only`。非 `full_text`/`abstract_only` 的来源不保留可读 sections；`title` 缺失记为 `未命名来源 <id>`。
- 来源类型 `kind` 分为学术（`journal`、`review`、`article`、`research_article`、`preprint`、`book`、`chapter`、`conference` 等）与非学术（`note`、`reading_note`、`webpage`、`blog`、`news`、`slides`、`forum`、`wiki` 等）。枚举值之外，按类型/来源字符串中的提示词归类：含 note/blog/web/slide/forum/wiki/lecture/handout/笔记/博客/网页/讲义 等归为非学术 `note`；含 journal/review/article/paper/preprint/book/conference/thesis/report/期刊/论文/综述 等归为学术；含 DOI/journal/venue 字段视为学术。非学术来源可作线索，但不能支撑 collected 术语。
- case 路径解析：显式参数为文件时直接读取；为目录时递归查找 `input.json`/`case.json`（深度 ≤4，按路径排序，命中即不再下探，跳过 `common`/`output`/`outputs`/`templates`/`__pycache__`/`.git`/`node_modules` 与隐藏目录）；`run` 未给 `--case` 时按 `/input`、`/app/input`、`/app/environment`、`environment`、`cases`、`inputs` 顺序扫描，再查当前目录的 `input.json`/`case.json`/`case_input.json`。目录中多个 case：第一个写入 `--out` 根目录，其余写入 `--out/cases/<标签>/`（标签为 case 所在目录名或文件名，非 `[A-Za-z0-9._-]` 字符替换为 `-`，重名加序号），全部结果在 stdout `extra_cases` 中列出。
- 既有词库资源说明：`provenance`（或 `provenance.json` 等）优先于 `existing_library` 自身字段提供 `version`/`source`/`usage`/`description`；`rows`（列表或字典）的逐行 `origin`/`source`/`note`/`provenance`/`status` 拼入旧表行 `provenance`（已有内容则追加去重），随 `source_note` 进入术语或待补证项。`library_info` 记录规范化后的原表快照 `original_rows` 与 `rows_digest`（sha256 前 16 位），并按 `origin`、`original_id`、`merged_existing_ids` 拆分 `kept_existing_terms`/`pending_from_existing`/`merged_existing_ids`/`new_terms`/`request_terms`/`pending_new`。

## 2. 来源卡去重

- `work_key`：优先显式 `work_key`/`work_id`/`paper_id`/`canonical_work`（前缀 `wk:`）；其次小写 DOI；否则归一化标题；最后退回 `id:<sid>`。入口带 `same_as`/`duplicate_of`/`canonical_source_id` 等别名指向时并入目标入口的 `work_key`。
- 同一 `work_key` 的多个原始入口合并为一条来源卡：主入口按访问级别优先级（`full_text` < `abstract_only` < `metadata_only` < `unread` < `missing` < `access_failed`）选取，其余入口进入 `routes`，全部原始 ID 记入 `raw_ids`。
- 去重后独立论文数计入 `sources_counted`；证据与术语只允许引用主入口 ID，不得引用已合并入口（V12 检查）。

## 3. 释义对抽取与概念聚类

- 中英对照模式：`中文（English[, ACR]）` 与 `English（中文）`，支持中英文括号及全角/半角逗号；括号内额外缩写写入 `acronyms` 并进入 `aliases`。
- 英文候选过滤：去除首尾标点、停用词与单位样词（如 `mAh`、`eV`），拒绝含数字、超过 6 个词或首尾为停用词的串；允许单个带连字符的复合词（如 `self-discharge`）；拒绝单个全大写词。
- 种子概念来自：简报 `concepts`、旧术语表 `zh`/`en`、维护请求文本中的对照写法。简报 `concepts` 条目可为对象（`zh`/`en` 及 `name_zh`/`name_en`、`zh_name`/`en_name` 等别名，或 `label`/`topic`/`theme` 等标签）；若既无对照写法也无引号词，则把裸标签作为单语种子（中文 2–12 字、英文不超过 6 个词），只用于聚类与待补证，不足以单独收录。
- 以归一化中文 / 归一化英文（小写、空白折叠）做并查集聚类；同一概念的不同英文表面形式取出现次数最多者，次数相同优先小写开头，再按长度与字典序，保证确定性。其余表面形式及旧表别名进入 `aliases`。

## 4. 证据与线索

- 定义线索 `DEF_CUES`：`是指`、`定义为`、`指的是`、`称为`、`简称`、`意指`、`是一种`、`是一类`、`是常用`、`为一种`、`refers to`、`is defined as`、`defined as`、`denotes`、`is a`、`is an`、`is the`、`are the`、`is termed`、`known as`、`stands for`、`is used to`、`are used to`、`is one of`。
- 边界线索 `BOUNDARY_CUES`：`仅指`、`特指`、`仅限于`、`仅限`、`区别于`、`不同于`、`不包括`、`不适用于`、`只在`、`仅当`、`only when`、`only if`、`restricted to`、`distinct from`、`as opposed to`、`not to be confused`、`does not include`、`limited to`、`in contrast to`。
- 证据记录字段：`id`、`source_id`、`locator`（如 `para3#s1`）、`quote`（原句）、`read_scope`（`full_text`/`abstract`）、`quote_status`（`verified`/`not_found`/`source_missing`/`unverified_no_text`）、`match_type`（`gloss`/`definition`/`usage`/`existing_record`）、`academic`、`kind`、`language`、`is_gloss`、`definition_cue`、`boundary_cue`、`origin`（`existing`/`extracted`）、`term_ids`、`pending_ids`。
- 引文核验：对空白做归一化后必须逐字出现在所声明读取范围的原文中；旧表引文找不到即标 `not_found` 并作为审计问题 `quote_not_found`。旧证据引用的来源未出现在 `sources.json` 时保留原记录并标 `quote_status=source_missing`，写入审计问题 `source_missing`，不编造引文；V06 允许该状态引用缺失来源，待补证 `source_refs` 可记录 `{id, access: "missing"}`（V08 认可）。
- collected 术语的定义证据与边界证据（若有）必须 `quote_status=verified`、`read_scope=full_text`、`academic=true`；`definition` 为原文定义子句抽取或旧表继承，不改写；`definition_source` 为 `clause_extracted_from_quote` 或 `inherited_from_existing_table`（继承时 `definition_inherited=true`），`definition_basis` 为 `explicit_definition`（显式定义句）或 `usage_consensus`（多篇全文用法归纳），`boundary_source` 为 `quote`/`existing_table`/`none`。
- 定义/边界判定（`decide`）只在 `access=full_text` 且 `academic=true` 的证据中查找 `def_hit`/`bound_hit`；非学术或摘要来源不触发定义或边界。生成 collected 术语时再按 `_term_eligible` 过滤：仅保留 `access=full_text`、`academic=true`、`read_scope=full_text`、`quote_status` 为 verified 或无（新抽取即视为 verified）的证据；定义/边界证据缺失合格候选时，仅在同一合格集合内回退选择，否则留空并标记 `boundary_unspecified` 或从旧表继承定义。

## 5. 待补证原因（PENDING_REASONS）

`no_academic_source`（仅非学术来源）、`abstract_only`（仅摘要可用）、`keyword_only_no_definition`（仅出现关键词、无定义句）、`gloss_without_definition`（有对照无定义）、`mapping_unverified`（旧表中英配对未被全文支持）、`concept_mismatch`（概念与证据不匹配）、`access_failed`（全文获取失败）、`missing_source`（来源缺失）、`unread_source`（来源未读）、`metadata_only`（仅有元数据）、`unpaired_concept`（只有单语词形）、`not_in_materials`（材料中未出现）、`disputed`（存在冲突）、`evidence_not_found`（引文未在原文找到）。

待补证项字段：`id`、`zh`、`en`、`subfield`、`aliases`、`reason`、`reason_detail`、`suggested_action`、`evidence_ids`、`source_refs`（`[{id, access}]`）、`status=pending`、`review_status`、`original_id`、`audit_issues`、`source_note`。`access_failed`/`missing_source`/`unread_source`/`metadata_only` 类必须给出非空 `source_refs`（V08 检查）；其中 `{id, access: "missing"}` 可指向未提供的来源。术语表与待补证表按归一化中英文互斥（V09 检查）。

- 受限来源到待补证原因的映射：没有可读证据且引用了受限来源时，按该来源的 `access` 映射 `access_failed→access_failed`、`missing→missing_source`、`unread→unread_source`、`metadata_only→metadata_only`（不再一律记为 `access_failed`）。
- 受限来源题名匹配：对 `access_failed`/`missing`/`unread`/`metadata_only` 来源，若其题名包含概念的中文名，或包含按空白切分且允许复数词形（`s`/`es`）的英文名，则把该来源加入该概念的 `source_refs`（仅用于说明“有此来源但未取得/未读”，不产生引文、不触发 collected，定义与边界仍只来自全文可读学术来源）。该规则用于简报概念、旧表行、冲突概念与 `add_term` 新增词。

## 6. 旧表清洗与变更记录

审计问题写入 `audit_issues`（含 `row_id`、`code`、`detail`、`before`/`after` 等）：如 `concept_mismatch`（中英错配）、`duplicate_word_form`（重复词形）、`quote_not_found`（旧引文无法核验）、`source_missing`（旧证据来源缺失）。

- 中英错配旧行按有效配对归属：`zh` 命中概念 A 而 `en` 命中概念 B 时，若全文对照能唯一确定正确配对则修正为有效配对，否则保留原行并转 `concept_mismatch` 待补证；修正后的行与同词形旧行按归一化键合并，保留证据更充分或未错配的原 ID，错配行同时记录 `correct_mapping` 与 `duplicate_word_form`（含 `merged_into`）且只把修正后的词形计入别名，不产生重复待补证项；仅来自旧表种子的冲突由旧表审计解决，不再另建冲突概念。

每个实质性改动都生成一条变更记录：`id`（`CH-001` 起）、`request_id`（旧表清洗为空）、`action`、`target_type`（`term`/`pending`/`sources`）、`target_id`、`merged_ids`、`before`、`after`、`reason`、`result`、`issue_code`、`evidence_ids`。

| action | 含义 | result 取值 |
| --- | --- | --- |
| `correct_mapping` | 按全文对照修正旧表中英错配 | `corrected` |
| `merge_duplicate` | 合并重复词形，保留旧 ID | `merged` / `already_merged` / `no_duplicate` |
| `replace_evidence` | 用可核验全文引文替换失效旧引文 | `replaced` |
| `move_to_pending` | 旧行证据不足，转入待补证 | `pending` |
| `verify_mapping` | 请求：核对中英对应 | `confirmed` / `needs_review` / `still_pending` |
| `dedupe_sources` | 请求：按论文去重来源 | `merged` / `no_duplicate_routes` |
| `check_boundary` | 请求：核对使用边界 | `confirmed` / `unspecified` |
| `add_term` | 请求：补充术语 | `added` / `pending_only` / `already_exists` |
| `access_impact` | 请求：说明获取受限的影响 | `reported` |
| `unrecorded_request` | 无法识别的请求（同时写入诊断） | `unresolved` |

请求类型识别：显式 `type`（或 `request_type`/`requestType`/`action_type`/`op`/`操作`）优先，接受同义词（verify-mapping/mapping/glossary_mapping/consistency_check、deduplicate_sources/source_merge、boundary-check/核对边界、add_missing/add_terms/新增术语、access_review/access_restriction/未取得全文、合并重复词形 等，先精确匹配再按最长子串匹配）；否则按关键词顺序 同论文/入口去重 → 合并 → 边界 → 新增/补充 → 全文/获取/影响 → 核对/对应 → 未识别（因此“合并同一论文的两个入口”归为来源去重）。请求 id 接受 `requestId`/`rid`；文本接受 `request_text`/`requestText`；`pairs` 支持字符串、`{zh,en}` 对象与二元组，`term` 对象可提供 `zh`/`en`。无显式 ID 的合并请求若审计阶段已合并重复词形，记为 `already_merged` 并在 `merged_ids`/`after.audit_merges` 引用审计合并；没有对应审计合并时保持 `unresolved`。`add_term` 在既无 `pairs`/`zh`/`en` 也无对照写法时，从请求文本提取单个裸词：优先引号内词（中文 2–12 字或英文 ≤6 词），其次“新增/补充/添加/补录/加入/纳入/增加/收录/提取 + 可选‘术语/词条/概念’ + 可选冒号”后的中文或英文词，或英文 add/insert/include/append 后的词；随后按同一套证据门槛判定（有全文定义证据才 `added`，否则 `pending_only`，单语词形记 `unpaired_concept`，已存在记 `already_exists` 或指向既有待补证），不再直接输出 `unparsed_term`。

## 7. ID 稳定与确定性

- 旧表 ID 保留在术语或待补证项上（`original_id`）；被合并行的 ID 仅出现在 `merged_ids`。新术语用 `TERM-0001` 起，待补证用 `PEND-001` 起，证据用 `EXEV-01` 起，变更用 `CH-001` 起。
- 所有列表按 ID 自然顺序排序；`run_log` 不含任何时间戳；相同输入重复运行产物逐字节一致。

## 8. 朴素基线（baseline）

`baseline.naive` 模拟“直接检索对照与旧表种子、不做访问级别/定义/引文核验、去重覆盖旧 ID、无待补证表”的做法；`baseline.skill` 用同一评价口径重算本技能输出。指标：`collected`（收录数）、`grounded`（有可核验全文证据的定义数）、`old_ids_retained`（保留的旧 ID 数）、`sources_counted`（计入来源数）、`pending`（待补证数）、`pending_items_wrongly_collected`（本应待补证却被收录数）、`verifiable_quotes_with_locator`（可逐字核验且带定位的证据数）、`changes_recorded`（技能变更记录数）；另有 `old_rows_total`、`pending_total` 与说明 `note`。基线仅用于自测对照，不代表官方评分。
