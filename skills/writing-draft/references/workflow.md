# 工作流、标记与契约映射

本文件是 `SKILL.md` 的细则。所有脚本离线运行、只依赖 Python 3.8+ 标准库，输出 UTF-8 无 BOM、`\n` 换行、确定性（相同输入逐字节相同）。

## 1. 输入发现

- `case.json`：任意 JSON 结构。`inspect` 递归查找：
  - `case_id`：`case_id/caseId/task_id/taskId/sample_id/sampleId`（最多 3 层），再查 `meta/metadata/case/input/inputs` 内 2 层，最后退回顶层 `id`；
  - `output_contract`：键名 `output_contract/outputContract/contract/output_schema/result_schema/required_outputs/deliverables`（最多向下 4 层）。支持 JSON Schema（`properties` + `required`，区分必填/可选；嵌套对象属性展平为 `a.b` 点路径）、`{字段: 描述}` 字典、`[{name, description, required}]` 列表、纯字段名列表，以及 `{fields: {...}}`/`{schema: {...}}`/`{outputs: {...}}`/`{required_fields: ...}`/`{items: ...}` 等单键包装（可同时带 `notes/description` 元信息）。`resolve_contract` 优先使用 case 中的契约，并记录来源路径（如 `$.output_contract`）；
  - 任务文本：键名 `task/instruction/prompt/description/requirements/...` 与契约描述，仅用于章节/约束识别，**不作为证据**；
  - 材料：其余 JSON 内容按结构遍历。含 `note/text/content/body/caption/...` 文本列的记录列表按文本处理；纯标量字典列表按表格行处理（每行成为 `row` 卡，单元格数值成为 number/stat 卡）；键名为 `references/bibliography/refs/literature/citations` 的列表或字典解析为文献卡（键可作 `ref_key`，字段别名 `author/date/venue/vol/number` 等归一化；重复键自动加 `_2` 后缀）。
- 任务说明文件：与 case 同目录的 `task.md`/`task.txt`/`instructions.md`/`output-requirements.md` 及 `common/output-requirements.md`（存在则依次读入并去重）是任务说明，`gather_task_text`/`_task_text_for` 将其读入指令文本（`--task` 可额外追加/指定），用于：
  1. 契约回退：case 未定义 `output_contract` 时，`parse_contract_from_text` 从围栏 JSON、Markdown 表格（`| 字段 | 说明 |` 形式，识别中文/英文字段名列与必填说明）及反引号字段名保守提取字段列表，`contract_source="task_text"`；`inspect`/`notes-init`/`build`/`check` 统一使用 `resolve_contract`；
  2. 必需章节与约束识别（`detect_required_sections`、`detect_constraints`）；
  3. 任务说明文件永不进入证据卡，也不作为数值/引用来源。
- 约束识别（`pd_io.detect_constraints`）返回 `constraints` 字典并进入 `inspect`/`brief`/`notes-init`/`result.json`：
  - `abstract_word_limit` / `abstract_word_min`：如 `Abstract must be 250 words or fewer`、`abstract ≤ 200 words`、`摘要不超过 300 字`；
  - `min_words` / `max_words`：如 `2500 words or fewer`、`10-20 words` 区间（非摘要子句）、`至少 1500 词`、`no longer than 4000 words`；摘要子句的数值不会错记为正文上限；
  - `cite_style`：`author-year`（`author-year`/`Harvard`/`APA`/`作者-年份`）或 `numeric`（`numeric`/`Vancouver`/`numbered citations`/`顺序编码`/`数字引用`）；
  - `language`：`zh`（`用中文撰写`/`Chinese manuscript`）或 `en`（`write ... English`/`English paper`）。`notes.constraints` 中显式值优先，`cite_style="auto"` 时从约束解析。
- 同目录材料自动扫描：顶层文件优先，再递归子目录（最多 3 层，跳过隐藏目录与 `common`/`environment`）；排除 `case.json`、`task.md`/`task.txt`/`instructions.md`/`output-requirements.md`、`result.json`、`resources.yaml`、隐藏文件；嵌套文件以相对路径（如 `supplement/table.csv`）作来源标签，`locator` 的 `file:` 名称同步使用该标签。`resources.yaml`（顶层或 `environment/` 下）是资源索引，不作证据并记 warning；文本文件依次按 UTF-8（含 BOM）、GB18030、Latin-1 解码，坏文件不中断抽卡（单个文件读取失败记为 warning `... could not be read (...)` 并继续其余材料）。
  - 文本：`.md/.markdown/.txt/.log/.rst/.csv/.tsv/.json`；Markdown/TXT 段落抽取跳过标题行（`#`）、代码围栏与分隔线（`---`/`***`/`___`），保留列表项文本，行首 `Figure/Fig./Table/图/表 + 编号 + 分隔符` 的段落归为 `caption` 卡；
  - 文献：`.bib/.bibtex` 按 BibTeX 条目（`@type{key, field = value}`，支持花括号/引号/裸值与嵌套花括号，作者 `and` 分隔）解析为文献卡，字段映射 author/authors/editor→authors、year/date→year、journal/booktitle/journaltitle→journal、title、doi、volume、number/issue→issue、pages、url/howpublished/link→url；不处理 LaTeX 宏与字符串拼接；
  - 文档（标准库解析）：`.pdf`（Flate/ASCIIHex/ASCII85 流、ObjStm、字面量/十六进制字符串、ToUnicode CMap 与 Identity-H、TJ 数组）、`.docx`（段落 + 表格行，表格文字不重复计入段落）、`.xlsx`（共享字符串、工作表名、表头映射）、`.pptx`（幻灯片段落）、`.html/.htm/.xhtml`（去 script/style）；
  - 其他类型（图片、旧版 `.doc/.xls/.ppt`、压缩包、损坏文件）不解析，但列入 `summary.warnings`（嵌套文件用相对路径标签），提示转换后用 `--extra FILE` 纳入。
- 证据卡 ID `E001` 起按遍历顺序分配；数值按出现位置排序。`locator` 记录 JSON 路径与字符区间，或文件内定位：`file:名称:para[i]`、`file:名称:page[i]:para[j]`（PDF）、`file:名称:row[i]`（CSV/DOCX）、`file:名称:sheet[表名]:row[i]`（XLSX，行卡含 `col=value` 文本）、`file:名称:slide[i]:para[j]`（PPTX）、`file:名称:para[i]`（HTML）；路径可含空格；`.bib` 条目定位为 `file:名称:entry[i]`。
- 待修改初稿识别（`existing_draft`）：`pd_extract.pick_existing_draft` 在材料单元里寻找可复用的初稿，写入 `cards.json.existing_draft = {source, card_ids, chars}`（并在 `brief.md` 顶部提示）：① 路径/键名含 `draft`/`manuscript`/`initial_draft`/`revised_draft`/`original_draft`/`初稿`/`原稿`/`草稿`/`待修改`/`待润色`/`待校对`/`手稿`/`论文初稿`/`原论文` 的单个 `passage`/`note`/`caption` 单元（≥200 字符）；`paper_text`/`article_text`/`existing_text`/`revised_text`/`full_text`/`原文` 等弱键还需含 Markdown 标题；② 输入目录中文件名词干为 `draft`/`manuscript`/`paper`/`original`/`revised`/`existing`/`submitted`/`初稿`/`原稿`/`草稿`/`待修改`/`手稿`（可带后缀词）的单元按整文件聚合（纯文本/Markdown 抽取保留标题行：紧随段落的 `#` 标题存入该单元 `head_prefix`，末尾独立标题成为 `kind="heading"` 单元，不会被当作普通段落的 markdown 清洗丢掉）；③ 含 ≥2 个 `## ` 标题且 ≥400 字符的段落。键名/路径含 `comment`/`review`/`feedback`/`critique`/`rubric`/`instruction`/`checklist`/`prompt`/`评语`/`意见`/`要求`/`评价` 的单元排除；不足 200 字符不触发；非初稿材料保持原有 1500 字符截断与卡片行为。初稿单元卡放宽到 60000 字符并保留原文换行（含 `head_prefix`）；同源派生数值卡照常生成（携带 `window_pre`/`window_post`）。

## 2. notes.json 字段

| 字段 | 作用 |
| --- | --- |
| `contract_values` | output_contract 字段 → 值；值可为任意 JSON（嵌套 dict/list 递归解析令牌）；以 `@` 开头的字符串令牌被替换；令牌无法解析（`@xxx` 不在已知令牌表）时整个字段置 `null`，`contract_fill.<字段>.unresolved_tokens` 列出未解析令牌并写入 `uncertainty`，不会把 `@xxx` 原文写进交付；非契约键作为额外字段写入 `result.json` |
| `sections_required` | 强制章节列表（canonical 名或自定义标题词）；缺省时从 `task.md`/题面关键词识别，识别不到则不强制 |
| `cite_style` | `numeric`（默认，按首次出现编号）、`author-year` 或 `auto`（取约束） |
| `constraints` | 覆盖/补充自动识别的 `constraints`（如 `{"abstract_word_limit": 150, "max_words": 3000}`） |
| `terms` / `terminology` | 术语偏好：`{偏好词: [变体...]}` 或 `[{preferred, variants}]`；变体出现报 `TERM_INCONSISTENT` |
| `gaps` | 追加到 gaps 的字符串或 `{text, section}` |
| `uncertainty` / `needs_human_review` | 追加说明；非空时应交付 `partial`/`needs_review`，勿标 `complete` |
| `changes` | 追加修订记录（dict 或字符串） |
| `ignore_abbreviations` / `ignore_citation_support` | 忽略指定缩写定义检查 / 关闭 `CITATION_WEAK_MATCH` 启发式 |
| `title` / `keywords` | 标题（草稿无 `# ` 时）与关键词 |
| `translation` / `review_notes` | 译文或审稿意见，经 `@translation`/`@review_notes` 或同名字段写出 |
| `status` | 覆盖自动状态；`complete` 在仍有 gaps、`needs_human_review` 或 medium/high 问题时降级为 `partial`，有稿件时 `failed` 校正为 `partial`，均写入 `changes` |

令牌：`@manuscript`（完整 Markdown 稿）、`@abstract`、`@abstract_en`/`@abstract_zh`/`@keywords_en`/`@keywords_zh`（按中英文语言从对应摘要/关键词章节选取正文；该语言缺失时令牌不解析→字段 `null` + `uncertainty`）、`@sections`（章节标题列表）、`@references`（被引条目；全稿无引用而题面要求文献时包含 `listed_only: true` 的列出条目）与 `@cited_references`（仅被引条目；条目字段 number/key/label/text/fields/missing_fields）、`@all_references`、`@citations`（结构化引用清单：每条含 key/number/label/cited/claims/source/missing_fields/weak_support 及已知的 authors/year/title/journal/doi；被引条目 `cited: true`，其余 `cited: false` 且 number 为 null）、`@limitations`（Limitations 章节正文，无则 `gaps`）、`@issues`（检查 findings 列表，每条 code/severity/detail，最多 100 条）、`@evidence_map` 与 `@fact_source_map`（逐句主张-证据映射）、`@boundaries`（版本与边界对象：status/changes/gaps/uncertainty/needs_human_review/material_conflicts/warnings/check_summary 及可选 status_note/revision）、`@cite_style`、`@checks`、`@gaps`/`@open_questions`、`@gaps_text`、`@sources`、`@uncertainty`、`@needs_human_review`、`@changes`、`@title`、`@case_id`、`@keywords`、`@translation`、`@review_notes`、`@word_count`、`@captions`（定义的图表标签）、`@constraints`、`@revision`（有基线时的 diff 报告；无基线时自动映射返回 `{base_draft: null, note, changes}` 兜底而非空值）、`@section:<canonical>`（章节编译后正文，如 `@section:results`、`@section:data_availability`）。`notes-init` 只为能映射到已知令牌的契约字段生成 `contract_values` 条目，映射不了的字段列在 `notes-init` 输出的 `unmapped_fields` 里（需手工补值），不再写入 `"@字段名"` 占位；未知 `@令牌` 的处理见上表。

## 3. 草稿标记与编译规则

- `[E###]` 或 `[E###,E###]`（3–4 位，简写 `[E9]`→`E009`；允许标记内空格与全角分隔符 `[ E001 ]`/`[E001，E002]`）：本句证据卡。**必须位于句末标点之前**；句内数字都必须被所标卡之一覆盖。
- `[@key]` 或 `[@key1; @key2]`（分隔符可为 `;`、`,`、全角 `，` 与 `、`）：文献卡键。数字制按首次出现编号 `[n]`；作者-年份制渲染 `(Zhang & Patel, 2021)`（`;`/`and`/`&` 分隔作者；>2 位 `et al.`；缺年份 `n.d.`；中文作者同样支持）。未知键渲染 `[?key]` 并报 high 级 `CITATION_UNRESOLVED`。
- `[[GAP: 文本]]`、`[[GAP 文本]]`、`[[GAP]]`：编译为可见 `[GAP: 文本]`（空为 `[GAP: to be confirmed]`），写入 `gaps`（origin=draft）与 `needs_human_review`；草稿里已编译的可见 `[GAP: 文本]`/`[GAP]` 同样识别并记入 `gaps`，因此重编译成稿保持幂等、缺口不丢失也不重复累积（双括号优先，内层不再重复匹配）。
- 标记按位置附着到所在句子，形成 `evidence_map.json` 的 `claims`；`result.json.evidence_map` 只保留带 evidence 或 citations 的句子，每条附 `locators`（`来源#卡号=数值`）与 `numbers`（句中数字→匹配卡 ID，经卡值 `Decimal` 索引匹配：精确值哈希 + 舍入候选二分窗口，结果与逐卡比对一致、保持原卡片顺序）；另附 `evidence_detail`（`id/kind/source/locator/quote`，有值时含 `value/unit`，缺卡为 `missing: true`）与 `citation_detail`（`key/label/source/year/title/journal/doi`，缺字段时含 `missing_fields`，未解析为 `unresolved: true`），让 `result.json` 自身可离线核查。
- 参考文献：草稿无 References/参考文献章节且存在被引键时，按引用顺序自动生成章节；已有**空** References 章节时按被引键回填（记入 `changes` 与 `refs_filled_count`）；若全稿无任何 `[@key]` 引用但题面要求 references 且提供了文献卡，则列出全部提供文献（`changes` 记录 `listed_references`），`uncertainty` 说明「no citations were placed ...」，每个未引条目报 `REFERENCE_UNCITED`；草稿已有非空 References 章节则保持原样（可被 `REFERENCE_FIELD_MISSING`/`REFERENCE_UNCITED`/`DUPLICATE_REFERENCE`/`CITATION_TEXT_UNMATCHED` 检查）。缺失字段不补造：缺年份 `(n.d.)`，缺 DOI 不写，不出现双句点。
- 重建时自动合并 `summary.material_conflicts` 为 `gaps`（origin=material_conflict，含卡片编号）；`status` 与证据状态矛盾时自动降级并在 `changes` 留痕。
- 修订留痕（`compile_draft(base_text=..., base_name=...)`）：先把基线草稿同样编译成干净稿，再与当前编译稿按块/句子做 `SequenceMatcher` diff，`result.json.revision` 含 `base_draft`、`summary`（added/removed/changed/unchanged 句数与相似度）、`edits_total`、`edits`（最多 400 条，含操作/基线段/当前段），同时向 `changes` 追加一条摘要。单机 `diff` 子命令对任意两文本使用同一算法。
- `brief` 把 cards 压成写作提纲：契约字段（含建议令牌）、检测到的必需章节与约束、数值卡（id/值/单位/语境/来源）、段落/图注/行卡、文献（缺失字段与 `[@key]` 写法）、图表标签、材料冲突与 warnings；检测到材料初稿时开头附 `## Existing input draft detected`（来源、字符数、卡号与复用说明）。
- 初稿复用（`compose_auto_draft` → `_compose_existing_draft`）：存在 `existing_draft` 时不从零拼脚手架，而是以原稿为底：① 保留原标题、`##` 章节标题、段落与 Markdown 表格行；② 逐句在句末标点前挂 `[E###]`（该段初稿卡号在前，最多再附 2 个跨卡精确数值命中），覆盖段落内全部数值；③ 已有引用规范化：无 References 章节或作者-年份制时，把 `[n]`（1..文献数）或 `(Author, Year)`/`（Author et al.，Year）`（支持全角括号、`&`/`and`/`和`/`、`/`等`）转为 `[@key]`；若原稿自带非空 References 章节且为数字制，仅当正文 `[n]` 按首次出现顺序为 1..k 才转换，否则保留原样文字、不重排编号；References 章节内容保持原样；④ 缺失的必需章节按规范顺序补齐（生成兜底脚手架时剔除初稿卡及其派生数值卡，避免把原稿复述进新章节；有非初稿材料可自动成句，否则写 `[[GAP: ...]]`）；⑤ 之后照常编译：渲染引用与 References、检查、契约填充。`run` 的 JSON 摘要中 `autodraft_from` 为 `"input_draft"`（脚手架生成为 `"evidence_cards"`）。

## 4. 自动字段映射（无显式 notes 值时的兜底）

字段名规范化（小写下划线；中文按 `CJK_RULES` 关键词表映射到同一 canonical 关键词）后按序匹配：

1. 含 `case`+`id`，或字段名整体为 `input_id/sample_id/instance_id/example_id/record_id` → `case_id`
2. `title`/`*_title` → 标题
3. 含 `abstract`（不含 graphical/translat/bilingual）→ 摘要正文（中文 `摘要` 同）；字段名带语言标记（`abstract_en`/`abstract_zh`/`英文摘要`/`中文摘要`）→ 从同语言摘要章节正文取值（缺失则 missing，不回退到通用摘要）；字段名整体为 `summary/synopsis/executive_summary/overview/short_summary` → 摘要正文
4. 含 `keyword`（`关键词` 同）→ 语言特定 `keywords_en`/`keywords_zh`（`英文关键词`/`中文关键词`）优先取同语言关键词章节正文，否则 `notes.keywords` 或首个关键词章节正文（均无则 missing）
5. 含 `translat`/`bilingual` → `notes.translation`
6. `word_count`/含 `word`+`count`/`字数`/`词数` → 稿件词数（整数）
7. 含 `review_comment/review_note/critique/reviewer` → `notes.review_notes`
7a. 字段名为 `cite_style/citation_style/reference_style/referencing_style/*_cite_style` 或中文 `引用格式/引用体例/引用风格` → 引用风格（先于 manuscript 规则）
7b. 含 `boundar/anomal/exception/warning`，或字段名为 `version_and_boundaries/versions_and_boundaries/version_boundaries/versions_boundaries/version_info/version_note/version_notes`，或中文 `版本与边界/版本说明/版本信息/边界/异常/警告` → 版本与边界对象 `boundaries`（先于 manuscript 规则）
8. 含 `manuscript/draft/paper/article/document/revised/final_text`（不含 status/state/count/check/review/issue/gap 及 type/genre/style/format/language/audience/venue/journal/template/rubric/guideline/requirement/length 等体裁/格式词）或 `稿件全文/全文/正文/初稿/目标产物/主结果/主要结果/交付物/交付文本/输出文本/产物/稿件/成稿/文稿/论文全文/论文`，或字段名整体为 `text/content/output_text/result_text/deliverable/deliverable_md/result_md/output_md/final_manuscript/manuscript_text/full_text/target_artifact/target_output/target_deliverable/target_manuscript/main_result/primary_result/primary_output/main_output/main_deliverable/final_output/final_deliverable/final_draft/final_paper/final_article/manuscript_final/manuscript_md/draft_md/paper_md/paper_text/article_text/draft_text/revised_manuscript/revised_draft/deliverable_text/deliverable_markdown/output_manuscript/output_artifact/main_manuscript/full_manuscript/artifact_text/primary_artifact`: 含 `path/file` → `"manuscript.md"`；含 `section` → 章节列表；否则 → 完整稿件文本
9. 含 `section/coverage/outline`（`覆盖章节/章节列表/章节`）→ 章节标题列表（若同时存在内部章节对象，内部明细存入 `checks.sections_detail`，契约字段写入标题列表）
10. 含 `reference/bibliograph`（`引用文献/参考文献/文献列表`，不含 check/status/audit/missing）→ `references` 条目列表（有被引条目时等于被引条目；全稿无引用但提供了文献时含 `listed_only: true` 条目）；含检查类词 → checks
11. 含 `citation`（`引用/引用清单/citation_list`）→ 引用对照 `@citations`（结构化清单：key/number/label/cited/claims/source/missing_fields/weak_support 与已知文献字段）
11a. 含 `issue`/`problem` 且不含 `review`（`问题清单/问题列表/发现问题/存在问题/待解决问题/问题说明/issues/open_issues/issue_list`）→ `@issues` findings 列表（code/severity/detail）
12. 含 `evidence/provenance/source_map/fact/claim/trace/mapping/locator`（`证据映射/数据来源映射/证据对应/来源定位/溯源/出处/定位`）→ 证据映射
13. 含 `gap/open_question/not_supported/caveat/unsupported/missing`（`缺口/待确认`）→ gaps
14. 含 `limitation`（`局限/study_limitations`）→ `@limitations` = Limitations 章节正文（无则 gaps）；该规则先于 gap 规则匹配
15. 含 `human/review/todo/pending/confirm/question`（`待人工确认`）→ needs_human_review
16. 含 `uncertain/confidence`（`不确定`）→ uncertainty
17. 含 `changelog/change_log/edit_log/editlog/change/revis/diff/history` 或词元 `log/logs/edit/edits/changed`（`修改记录/修订记录`）→ changes（methodology 等含 log 子串的字段名不再误判）
18. 含 `check/valid/audit/qc/consisten/verification/report`（`检查/校验/自检`）→ checks（结构含 findings 计数、章节覆盖、约束、词数、追溯率）
19. 词元含 `status/state`（`完成状态/状态`）→ status；含 `source`（`来源`）→ sources
20. 字段名整体对应章节（下划线视作空格）且该章节存在正文：`data_availability/funding/author_contributions/conflict_of_interest/ethics/acknowledgements/limitations/keywords/supplementary/abstract/introduction/methods/results/discussion/conclusion/references` → 对应章节正文（`auto:section:<key>`）

映射不合适时在 `contract_values` 显式指定覆盖。每个字段的填充来源写入 `result.json.contract_fill`（`notes`/`auto:*`/`missing`）；必填字段无法映射时置 `null` 并追加到 `uncertainty`（`check` 报 `CONTRACT_FIELD_EMPTY` high）；可选字段留空为 `null` 且只记 low、不写入 `uncertainty`。`sections` 契约字段写入章节标题列表，章节明细在 `result.json.checks.sections_detail`。`contract_values` 中的未解析令牌使该字段置 `null`、`contract_fill.<字段>.unresolved_tokens` 列出令牌并追加 `uncertainty`（必填字段仍为 `null`，`check` 报 `CONTRACT_FIELD_EMPTY`）。

## 5. 命令与产物

- `run`：一键流水线（默认 `/input/case.json`、`/app/work`、`/app/output`）；任务说明取 case 指令 + 同目录 `task.md`/`task.txt`/`instructions.md`/`output-requirements.md` 与 `common/output-requirements.md`；已有 notes/draft 复用（畸形/非 dict notes 回退为空 notes），不存在 auto 生成（材料含初稿时先复用初稿，`autodraft_from="input_draft"`）；有 `autodraft.md` 且与 `draft.md` 不同则作为基线 diff；编译、写四个产物并打印 JSON 摘要，退出码 0。`case.json` 解析失败但输入目录有可读材料时不立即失败：尽量从原文正则恢复 `case_id`，用材料与 `task.md` 契约继续生成 `partial`/`complete` 结果，并在 `warnings`/`uncertainty` 记录 `case.json could not be parsed (...)`；只有无材料可抽时才抛错进入下面的 `failed` 占位。顶层捕获异常：输入损坏或脚本出错时不崩溃，`write_failure_output` 写诚实 `failed` 的 `result.json`（尽量从坏文件恢复 `case_id`；全部契约字段按字段名分类填占位——稿件为 `# Manuscript unavailable` + `[GAP]`、摘要类字段为 `[GAP]` 占位、其余 `null`；附 `error`/`error_type`/`uncertainty`/`needs_human_review`/`contract_fill`）并写占位 `manuscript.md`；若 `out/result.json` 已是含 `case_id` 的有效结果则原样保留，只返回 `error`/`error_type`/`preserved_existing_result`。其他子命令异常由 `main` 捕获为 JSON 错误并退出码 1。
- `inspect` / `cards` / `brief` / `notes-init` / `autodraft` / `build` / `check` / `verify` / `diff` / `demo`：分步命令，详见 `SKILL.md` 与 `python3 -B scripts/paperdraft.py --help`。`build`/`verify` 支持 `--task`（额外指令文本）与 `--base-draft`；`check` 支持 `--task`、`--cite-style`（`numeric`/`author-year`/`auto`，默认 `auto` 按任务措辞解析，可显式覆盖）与 `--manuscript`（缺省从 `result.json` 取稿件，兼容常见键名与契约中映射为 manuscript 的字段，如 `稿件全文`）。

| 文件 | 内容 |
| --- | --- |
| `manuscript.md` | 干净可编辑稿：标题、章节、自动/回填参考文献、可见 `[GAP: ...]` |
| `result.json` | `case_id`、`status`、`title`、`word_count`、`deliverables`、`sections`、`manuscript`（与 manuscript.md 同文，`check` 可直接读取）、`references`（被引条目 + 全稿无引用时的 `listed_only` 条目）、`evidence_map`（每条含 `evidence_detail`/`citation_detail`）、`sources`、`checks`、`gaps`、`uncertainty`（含材料 gaps 文本）、`needs_human_review`、`changes`、`boundaries`（与 `@boundaries` 对象一致）、`constraints`、`captions`、`contract_fill`、可选 `revision`、全部契约字段 |
| `evidence_map.json` | 全量 claims（每句 evidence/citations/gaps）、用到的卡片原文与 locator、引用对照 |
| `check_report.json` | 本次检查的 findings、章节覆盖、数值令牌匹配表、图表清单、约束、追溯率 |

`status` 规则：存在 high/medium finding、gaps 或 `status` 建议为 `partial`/`needs_review` 时默认 `partial`；无上述问题默认 `complete`。`notes.status` 可覆盖，但 `complete` 与 high/medium 或 gaps 冲突会被降级并写入 `changes`；有稿件却写 `failed` 会校正为 `partial`。`needs_human_review` 非空时应使用 `partial`/`needs_review`，不要标 `complete`。`check` 对最终 `result.json` 重新执行契约与稿件检查，high 级问题退出码 1。
