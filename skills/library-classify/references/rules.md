# library-classify 规则与数据契约

本文档说明 `library-classify` 的输入输出契约、分类/命名/去重规则、降级策略和限制。所有判断只使用输入文件内容、文件名、同目录同名 sidecar、资料根目录覆盖层文件与 `case.json` 中显式给出的元数据/别名/备注，不调用网络模型，不补造缺失字段。

## 1. 输入契约

### 1.1 case.json 顶层字段

| 字段 | 说明 |
|-|-|
| `case_id`（或 `id`/`caseId`/`caseID`/`task_id`） | 输入标识，原样写入 `result.json.case_id`。缺失时回退为文件名并写入 `notes`。 |
| `files` / `library` / `items` / `materials` / `entries` / `documents` / `docs` / `records` / `corpus` / `resources` / `papers` / `file_list` / `filelist` / `library_files` / `manuscripts` / `file_entries` / `library_records` / `document_entries` / `document_list` | 文件清单，元素可为相对路径字符串或对象（见 1.2）。取值也可以是 `{路径: 条目或文本}` 映射，或含 `files`/`items`/`entries`/`documents`/`docs` 的嵌套对象（嵌套对象中的 `rules`/`metadata`/`aliases`/`questions`/`output_contract` 等同级键会被提升到顶层视图）。若 `case.json` 顶层本身就是非空列表且元素均为字符串或对象，则直接视为 `files` 清单；其他非法列表仍按输入错误处理（退出码 2）。 |
| `library_dir` / `input_dir` / `materials_dir` / `root_dir` / `input_path` / `library_path` / `root` / `library_root` / `materials_root` / `corpus_dir` / `corpus_root` / `files_dir` / `documents_dir` / `docs_dir` / `source_dir` / `data_dir` / `base_dir` / `workspace` / `library_dir_path` / `library`（字符串路径） | 若未提供清单，则递归扫描该目录；值也可以是 JSON 清单文件或单个文件（取其父目录）。均缺省时按 `case.json` 所在目录下的 `library/`、`files/`、`materials/`、`data/`、`input/`、`documents/`、`docs/`、`corpus/` 子目录查找；否则若只有唯一可见子目录则扫描该子目录，最后回退到 `case.json` 所在目录。 |
| `rules` | 规则对象或相对本文件的规则 JSON 路径（见第 4 节）。 |
| `sidecars` / `sidecar_texts` / `text_sidecars` / `sidecar_dir` / `text_dir` | `{相对路径或文件名: 文本或文本文件路径}`，或直接给出 sidecar 目录路径（同 `--sidecars`），为扫描件/无法解析文件提供外部文本层；也可用命令行 `--sidecars` 指向 `<相对路径>.txt` 目录。 |
| `output_contract` / `contract` / `output_schema` | 官方输出契约，支持对象（`fields`/`required_fields`/`required`/`properties`/`output_fields`/`expected_fields`/`keys` 或嵌套的 `schema`/`output_schema`/`contract`，也支持直接键名）、字符串列表、对象列表（`name`/`field`/`key`）或逗号/分号/换行分隔的字符串。所有键都会出现在 `result.json` 中，缺失字段以 `null` 占位并在 `contract_notes` 说明，来源与映射方式记录在 `contract_coverage`。 |
| `aliases` / `alias_map` / `alias` / `name_aliases` / `file_aliases` / `aliases_map` / `old_names` / `duplicate_aliases` | `{路径或文件名: 别名说明或元数据对象}` 或列表（元素含 `path`/`file`/`name`/`target`/`new` 定位目标，`alias`/`aliases`/`old`/`previous_name` 等给出旧名或说明）。字符串写入条目 `entry_notes`（`alias: ...`），对象合并进元数据；键不是实际文件时按值反查目标条目（如 `{"旧名.pdf": "docs/scan.pdf"}` 会记到 `docs/scan.pdf` 的 `alias: 旧名.pdf`）；未按键控且同时提到两个条目的自由文本说明也参与版本/重复关系推断；采用后的别名列表汇总到逐条目的 `aliases` 字段（字符串列表），并在检索与 `index` 中可命中。 |
| `metadata` / `metadata_overrides` / `metadata_map` / `meta` / `file_metadata` / `metadata_table` / `meta_table` / `metadata_catalog` / `metadata_records` / `bibliographic_metadata` / `catalog` / `catalog_metadata` / `extra_metadata` | `{路径或文件名: 元数据对象}`，或 `[{"file"/"path": ..., 字段...}]` 列表，或 JSON 文件路径。优先级低于条目自带 `metadata`，高于正文抽取。 |
| `version_notes` / `admin_version_notes` / `administrative_version_notes` / `admin_version_relations` / `version_admin_notes` / `version_relations` / `version_history` | `{路径或文件名: 说明、说明列表或元数据对象}`；对象中的 `note`/`notes`/`text`/`comment` 写入 `entry_notes`（`version_note: ...`），其余字段（如 `version`、`doi`）合并进元数据。列表或字符串等未按键控的自由文本会按提及的两个条目名/路径/长度 ≥ 12 的规范化标题匹配条目：含版本/预印本/旧版/修订等线索时推断 `version_of`，仅含 duplicate/copy/副本/重复 等线索时推断 `duplicate_of`，以最先被提及的条目为源，写入 `metadata`、`note_relation: <字段> -> <目标>` 与 `entry_notes`。 |
| `administrative_notes` / `admin_notes` / `admin_memos` / `administrative_memos` | `{路径或文件名: 管理备注、列表或 {note, ...元数据}}`，备注写入 `entry_notes`（`admin_note: ...`）；未按键控且提到两个条目的自由文本同样参与版本/重复关系推断。 |
| `permissions` / `access` / `restricted_files` / `denied_files` / `unreadable_files` / `inaccessible_files` / `blocked_files` / `restrictions` / `permission_denied` / `denied_paths` / `restricted_paths` / `locked_files` / `no_read_files` | 权限限制：映射（值 `false`/`denied`/`restricted`/`none` 等，或 `{readable: false}`）或路径列表；命中的条目按 `permission_denied` 跳过且不读取内容。 |
| `queries` / `questions` / `searches` / `search_questions` / `question_list` / `search_queries` / `questions_and_searches` / `information_needs` / `user_questions` / `search_requests` / `asks` / `prompts` / `qa`（及单数 `query`/`question`/`search` 字符串） | 可选检索问题：字符串、字符串列表、`{id, question/query/text}` 列表或 `{id: 问题文本或对象}` 映射；也支持指向 JSON 文件；缺省时还会探测资料目录下的 `questions.json`/`queries.json`/`searches.json`/`search_questions.json`。存在时输出 `query_results`（始终存在，无问题时为 `[]`）。 |
| `task` / `workorder` / `work_order` / `instructions` / `brief` / `request` / `prompt`（及 `task_text`/`task_file`/`task_md`/`task_description`/`work_order_md`/`workorder_md`/`operator_instructions`，或资料根目录的 `task.md`） | 可选任务/工单文本，可为字符串、字符串列表或对象：对象取 `text`/`instructions`/`brief`/`description`/`content` 作为任务文本（`task_context.source` 形如 `case.workorder.instructions`），`workorder` 对象的 `questions`/`queries`/`searches`（列表或对象）追加到 `queries`；顶层或 `workorder` 中的 `name_template`/`naming_template`/`file_name_template`/`filename_template`/`rename_template` 与 `dir_template`/`directory_template`/`folder_template`/`directory_naming` 若至少含 1 个占位符且全部占位符都在已知白名单内（显式模板键允许单个占位符，如 `{year}`；无占位符或含未知占位符的键被忽略，不出现在 `task_context.template_hints` 中），则作为显式模板采用并记入 `task_context.template_hints`。另抽取形如 `{first_author}_{year}_{short_title}` 的命名模板与 `{topic}/{kind}` 的目录模板（仅在未显式提供对应规则时采用，并去除末尾标点），以及 Questions/问题/检索任务章节下的列表项问题并追加到 `queries`；摘要写入 `task_context`（来源、字数、摘录、抽取问题数、模板提示）。 |
| 其他键 | 保留在 `result.json.case_context`，不丢弃原始上下文。 |

目录扫描模式还会读取资料根目录下的 `metadata.json`、`aliases.json`、`alias.json`、`alias_map.json`、`version_notes.json`、`administrative_version_notes.json`、`version_relations.json`、`admin_notes.json`、`administrative_notes.json`、`search_questions.json` 作为覆盖层，并跳过 `case.json`/`task.md` 及这些清单文件本身（以及隐藏文件、任一上级目录以 `.` 开头的文件）；资料根目录的 `task.md` 会作为任务文本读取（用于模板提示与问题抽取）。这些覆盖层与顶层同名字段合并，顶层优先。

### 1.2 文件条目格式

- 字符串：相对 `case.json` 所在目录的路径。
- 对象：`path`/`name`/`relpath`/`rel_path`/`file`/`filename`/`file_name`/`relative_path`/`original_path`/`source`/`location` 指定相对路径；`metadata`/`meta` 提供显式元数据，条目对象顶层的已知元数据字段（如 `title`/`authors`/`year`/`journal`/`doi` 及其别名）也会被收集且优先级低于 `metadata`；`text`/`content`/`text_content`/`ocr_text`/`sidecar_text`/`body` 提供内联文本；`render`/`format` 可选 `pdf`、`pdf_no_text`、`pdf_corrupt`、`pdf_encrypted`、`docx`，用于把内联文本合成为真实可解析文件（自测与示例使用）；`readable: false` 或 `permission` 为 `denied`/`none`/`restricted`/`blocked`/`unreadable` 表示无读取权限；`permission: true/false` 作为布尔权限标记保留。
- 若相对路径文件不存在，会尝试条目对象中的 `source_path`/`file_path`/`abs_path`/`absolute_path`/`local_path`/`src_path`/`url_path`。
- 映射形式 `{路径: 文本}`：路径存在真实文件时按文件处理，否则把文本作为内联条目；`{路径: {字段...}}` 自动补上 `path`。
- 绝对路径、`..`、空路径、符号链接、无权限、文件缺失分别产生 `unsafe_or_empty_path`、`symlink_not_followed`、`permission_denied`、`missing_file`，进入 `skipped`、`failures` 与 `recovery_log`，不会被当成已完成。

## 2. 文本与元数据提取

### 2.1 文本来源优先级

1. 条目内联文本，或 `sidecars` / `--sidecars` 外部文本层（命中 sidecar 时 `text_source=sidecar`，否则内联文本经文件字节路径记为 `file`）；
2. 文件字节：UTF-8 BOM → UTF-16 BOM → 含 NUL 视为二进制 → UTF-8 → GB18030 → Big5 → Latin-1（降级时记录 `legacy_encoding` 警告）；
3. PDF：内置保守解析器读取未加密、未压缩或 Flate 压缩内容流中的 `Tj`/`TJ` 等文本操作符（`text_source=pdf_stream`）；文本操作数支持字面量 `(...)` 与 `<十六进制>` 字符串，若流内含 ToUnicode CMap（`beginbfchar`/`beginbfrange`，支持单码映射、区间数值目标与数组目标），会据此解码字符码：多个 CMap 流按映射一致性分组（重叠码位 ≥ 80% 一致才合并为同一字体组），每个字符串依次尝试 2 字节与 1 字节码，2 字节码全部命中或命中 ≥ 60%、或 1 字节码全部命中时视为有效解码；多字体 CMap 互相冲突导致有效解码结果不唯一时不猜字，该字符串留空（字面量若字节可读作 ASCII 文本则按字面量解码）；无可用 CMap 的十六进制字符串仅在字节可读作 ASCII 纯文本时解码，否则留空；Info 字典的 `/Title`、`/Author`、`/Subject`、`/Keywords`（支持字面量转义与十六进制 UTF-16BE 字符串）先在文件前段查找，再扫描解压后的压缩对象流（最多 80 个、每个不超过 400KB）；XMP 包中的 `dc:title`、`dc:creator`、`dc:subject` 与 `prism:doi`/`pdfx:doi`/`dc:identifier`/`prism:url` 中的 DOI 在大文件前 2MB 与后 2MB 范围内查找（覆盖文件尾部追加的 XMP）；`/Encrypt` 标记加密（`text_source=pdf_encrypted`），正文少于 30 字符标记 `text_layer_missing`（扫描件）；
4. DOCX：读取 `word/document.xml` 段落文本（`text_source=docx`）；
5. 其余类型或无法取得文本时 `text_source=none`，仅依据文件名、PDF 元数据与显式元数据。

`text_source` 取值：`file`、`sidecar`、`pdf_stream`、`pdf_encrypted`、`docx`、`none`。

### 2.2 元数据解析器

- **KV 行**：`Title:`、`Authors:`、`Year:`、`Journal:`、`DOI:`、`Keywords:`、`Abstract:`、`Type:` 等（中英冒号均可，中文键如 `标题：`、`作者：`、`年份：`、`期刊：`、`关键词：`、`摘要：`、`文献类型：`、`学校：`、`链接：`、`重复于：`、`版本属于：`）。解析器按冒号切分，允许 PDF 文本抽取后多字段拼在同一行；同一字段先出现者优先。
- **BibTeX**：`@article{...}` 等条目中的 `title`、`author`、`year`、`journal`/`booktitle`、`doi`、`keywords`、`abstract`、`eprint`/`archiveprefix`。
- **RIS**：`TY`、`TI`/`T1`、`AU`/`A1`、`PY`/`Y1`、`JO`/`JF`/`T2`、`DO`、`KW`、`AB`、`UR`、`ER`。
- **JATS/XML**：`article-title`、`contrib`/`surname`、`pub-date/year`、`journal-title`、`article-id`（doi/arxiv）、`kwd`、`abstract`。
- **PDF 元数据**：Info 字典（`/Title`、`/Author`、`/Subject`、`/Keywords`）与 XMP（`dc:title`、`dc:creator`、`dc:subject`、DOI），同时扫描原始字节前段与解压后的压缩流（覆盖压缩 Info 字典与后置 XMP），`metadata_evidence` 标注 `pdf_meta: info dict`。
- **文件名**（最低优先级，`metadata_evidence[:filename]`）：`作者-年份-标题.ext`；`Author (2020) Title.ext`；`YEAR-Author-Title.ext`；`Author2021.ext`；`2107.12345v1.pdf`；`DOI` 片段；`YEAR` 词元。解析前会去除 ` (1)`/` copy`/`副本` 等副本标记；`data`/`dataset`/`paper`/`download`/`scan`/`正文` 等通用词不会被当作作者。

### 2.3 字段归一与优先级

- 归一字段：`title`、`authors`（列表，支持 `Name; Name`、`and`、`，`/`、` 分隔及对象 `{given, family}`/`{name}`）、`year`（4 位整数）、`journal`/`venue`、`doi`（小写、去 `https://doi.org/` 前缀）、`arxiv_id`、`keywords`、`abstract`、`declared_type`、`declared_version`、`related_doi`、`duplicate_of`、`version_of`、`notes`、`language`、`volume`、`issue`、`pages`、`publisher`、`institution`、`degree`、`url`。
- 字段别名（大小写不敏感）：`article_title`/`paper_title`→`title`；`creator`/`creators`/`author_list`→`authors`；`publication_year`/`pub_date`/`published`→`year`；`venue`/`publication`/`container_title`/`booktitle`→`journal`；`kw`/`tags`/`labels`/`subject`→`keywords`；`doc_type`/`document_type`/`genre`→`declared_type`；`version_label`/`version_note`→`declared_version`；`summary`→`abstract`；`description`/`comment`→`notes`；`related-doi`/`is_version_of`→`related_doi`；`same_as`/`identical_to`/`copy_of`/`alias_of`→`duplicate_of`；`supersedes`/`replaces`/`previous_version`/`superseded_by`/`new_version_of`/`preprint_of`/`published_as`/`renamed_from`→`version_of`；`lang`→`language`；`link`/`uri`→`url`；`school`/`university`→`institution`；`degree_type`→`degree`；`page`→`pages`；`arxiv`/`eprint`→`arxiv_id`。未识别键按原样保留。
- 每个字段候选带来源：`filename=2`、`text_scan=4`（正文中的 DOI 词元）、`pdf_meta/text/bibtex/ris/jats/docx=5`、`provided=7`。`provided` 为条目自带 `metadata`/`meta` 与 case 级覆盖层（`metadata`/`aliases`/`version_notes`/`admin_notes`）合并后的显式元数据，优先级最高；同优先级按解析器顺序后者覆盖前者，高优先级永不被低优先级覆盖。
- 最终 `metadata_sources` 记录字段来源类别（`filename`/`text_scan`/`pdf_meta`/`text`/`bibtex`/`ris`/`jats`/`provided`），`metadata_evidence` 记录可复核定位（如 `text: line: Title: ...`、`pdf_meta: info dict`、`filename prefix`、`provided`）；别名/版本备注/管理备注的来源文字逐条记入 `entry_notes`。缺失字段保持 `null`/空并进入 `uncertainty`，绝不推断作者、年份或 DOI。

## 3. 分类、主题、标签、命名

### 3.1 文献类型（kind）

按以下顺序判定并在 `kind_evidence` 记录信号：

1. 显式 `declared_type`（`map_type` 归一：article/preprint/conference/thesis/supplement/erratum/review/book/misc 等）；
2. 补充材料：标题/文件名/备注/关键词中的 supplement/supporting information/SI/附录/补充材料；
3. 勘误：标题或文件名以 erratum/corrigendum/correction/retraction/勘误 开头；
4. 学位论文：`degree` 字段或带词边界的 thesis/dissertation/doctoral/PhD/master thesis 或 学位论文/博士/硕士（避免命中 synthesis、photosynthesis）；
5. 数据集：扩展名属于 `.csv .tsv .dat .nc .fits .h5 .hdf5 .parquet .xlsx .xls`，或标题/备注含 dataset/data availability/dryad/zenodo/figshare/OSF；
6. 会议论文：venue/文件名/标题中的 conference/proceedings/workshop/symposium/neurips/icml/iclr/cvpr/acl 等；
7. 预印本：arXiv 标识且无正式期刊/卷页、venue 匹配 arXiv/bioRxiv/medRxiv/SSRN/preprint、文件名含 preprint 且无期刊/DOI；
8. 已发表论文：有期刊/DOI/卷/页码等已发表证据，或标题+作者+年份齐全且存在正文文本；
9. PDF 无文本层或加密：`scanned`；
10. 其余：`misc`。

### 3.2 主题（primary_topic / topics）

- 规则 `topics` 将主题映射为关键词列表。标题命中权重 3，关键词权重 2，摘要权重 1。
- 拉丁关键词按词边界匹配并容忍简单复数（`s`/`es`）；中文关键词按子串匹配。
- 得分最高者为主主题；并列按 `topic_priority` 顺序、再按名称排序。未命中任何主题时主主题为 `unknown_topic`（默认 `general`），证据为空。`topic_evidence` 记录命中的主题、字段和关键词。

### 3.3 标签（tags）

- 合并顺序：kind → 命中主题（按得分排序） → 关键词；不添加年份或期刊标签。
- 归一：小写、去首尾空白/标点、应用 `tag_synonyms` 同义合并、去除停用词、去重。
- 先加入的 kind 与主题优先保留，总数达到 `max_tags`（默认 8）后截断，最后按字典序输出。标签与条目的对应关系汇总在 `tags`（tag → 排序后的 id 列表）。

### 3.4 目录与命名

- 目录模板 `dir_template`（默认 `{kind}/{year}`），可用占位符：`topic`、`kind`、`year`、`first_author`、`journal`；未知目录使用 `unknown_topic` 与 `unknown` 年份段。示例规则 `assets/example_rules.json` 使用 `{topic}/{kind}/{year}`。
- 文件名模板 `name_template`（默认 `{first_author}-{year}-{short_title}`），支持占位符：`first_author`、`year`、`title`、`short_title`、`doi`、`arxiv`、`journal`、`kind`、`topic`、`id`。
- 降级：第一作者缺失写 `anon`；年份缺失写 `nd`；标题缺失写 `untitled`；`short_title` 取前 `truncate_title_words`（默认 5）个词并做 slug；占位符为空时记录到 `name_notes`。
- 安全化：Unicode 归一，保留中英文、数字、`-`、`_`、`.`；空白/非法字符折叠为 `-`；限制 `max_name_length`（默认 80）并保留扩展名；保留原扩展名大小写。
- 冲突：目标路径按大小写不敏感比较；同一目标路径按 id 排序，先到者保留原名，其余依次追加 `-2`、`-3`… 并写入 `name_notes`，绝不覆盖。

## 4. 规则 JSON 字段

| 字段 | 类型 | 默认 | 说明 |
|-|-|-|-|
| `version` | int | 1 | 规则版本。 |
| `dir_template` | str | `{kind}/{year}` | 目录模板。 |
| `name_template` | str | `{first_author}-{year}-{short_title}` | 命名模板。 |
| `max_name_length` | int | 80 | 文件名最大长度（最小 16）。 |
| `max_tags` | int | 8 | 每项标签上限。 |
| `truncate_title_words` | int | 5 | short_title 词数。 |
| `topics` | obj | `{}` | 主题 → 关键词列表。 |
| `topic_priority` | list | `[]` | 并列时的主题优先顺序。 |
| `tag_synonyms` | obj | `{}` | 同义词 → 规范标签。 |
| `keep_priority` | list | 见脚本 | 版本角色优先级：article、conference、thesis、revision、preprint、erratum、supplement、dataset、misc、scanned。 |
| `unknown_topic` | str | `general` | 未命中主题时的目录/标签。 |

未知键原样保留；非法类型抛出带字段名的 `LCError`，CLI 以退出码 2 输出可读错误。命令行 `--rules` 覆盖 `case.json` 内联规则；`apply` 会把最终规则写入 `rules.snapshot.json`，`verify` 与内部自检用该快照重算，保证可复核。未通过 `--rules` 或 `case.rules` 显式提供 `dir_template`/`name_template` 时，若任务文本中抽到合法模板提示（如 `{first_author}_{year}_{short_title}`、`{topic}/{kind}`）则作为规则默认值并记入 `task_context.template_hints`；含未知占位符的模板被忽略。

## 5. 去重与版本关系

1. 用并查集按以下键合并同组：`doi`、`related_doi`、去掉版本后缀的 `arxiv_id`、`titlekey`（归一标题 + 第一作者 + 年份）、`titleauth`（归一标题长度 ≥ 20 且第一作者相同）、字节级 `sha256`（仅非空文件）、显式 `duplicate_of` / `version_of`（值可为条目 id、相对路径、文件名或去扩展名，大小写不敏感解析，兼容 `same_as`/`identical_to`/`copy_of`/`alias_of`/`supersedes`/`replaces`/`previous_version`/`superseded_by`/`preprint_of`/`published_as` 等别名字段），以及第 8 条由自由文本备注推断出的 `duplicate_of`/`version_of`。
2. `version_role`：supplement/erratum/dataset 为附属角色；preprint、thesis、conference、revision（`declared_version` 含 revis/修订/corrected 或文件名含修订标记）、published 为主角色；misc/scanned 为 other。附属角色不参与主版本竞争。
3. 主版本选择：按 `keep_priority` 取最优角色 → 年份最新 → 去除副本标记 `(1)`/`copy`/`副本`/`duplicate` 的罚分 → id 最小。
4. 若最优角色且同为最新年份的成员存在不同字节内容，判定为版本冲突：所有冲突成员状态 `conflict_retained`，都保留在整理目录，写入 `conflicts` 与 `uncertainty`，不擅自选边。
5. 其余同字节成员为 `duplicate`（`duplicate_of` 指向代表），不同字节的旧版本/预印本等为 `archived_version`（`related_to` 指向主版本）；二者分别归档到 `library/_archive/duplicates/<原相对路径>` 与 `library/_archive/versions/<原相对路径>`，不删除。
6. 补充材料、勘误、数据集等附属材料为 `related_material`，正常进入整理目录并用 `related_to` 指向同组主版本。
7. 每个版本组输出 `work_key`、`basis`（组内共享的合并键）、`canonical_id`、`conflict`、`members`、`kept`、`archived`。
8. 自由文本备注关系：`version_notes`、`administrative_notes`、`aliases` 中未按键控的说明文本，若同时按条目名/路径/去扩展名（长度 ≥ 3，忽略大小写）或长度 ≥ 12 的规范化标题子串提到至少两个条目，则按版本线索（version/preprint/supersed/replace/earlier/older/newer/latest/revis/更新/旧版/预印本/版本 等）与重复线索（duplicate/copy/identical/same/副本/重复/拷贝 等）推断：有重复线索且无版本线索时设 `duplicate_of`，否则有任一版本或重复线索时设 `version_of`；以文本中最先提及的条目为源、另一条目为目标，仅当源条目元数据未显式给出该字段时写入，并在源条目 `entry_notes` 追加 `version_note: ...` 与 `note_relation: <字段> -> <目标>`。含明确否定表述（如 not a version、unrelated、different papers、independent work、无关、并非、没有关系、无关联、不是同一、不是版本或副本 等）的备注文本不参与关系推断（按键控的 `version_note`/`admin_note` 仍正常写入 `entry_notes`）。

## 6. 输出、自检与恢复

- `apply` 在临时 staging 目录构建 `library/`、`result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json`、派生文件 `index.json`、`inventory.json`、`versions.json`、`recovery_log.json` 与 `.library-classify` 标记，内部自检通过后原子替换目标目录；输入文件只读，绝不修改。
- `result.json` 顶层固定包含：`case_id`、`skill`（`name`/`version`）、`status`（`ok`/`partial`/`failed`）、`status_reasons`、`summary`、`input`、`output_contract`、`library`、`manifest`、`metadata`、`directories`、`versions`、`tags`、`operations`、`path_changes`、`sources`、`skipped`、`failures`、`conflicts`、`uncertainty`、`recovery`、`notes`、`limits`、`inventory`、`index`、`topics`、`duplicates`、`file_types`、`recovery_log`、`query_results`、`aliases`、`version_notes`、`administrative_notes`（覆盖层回显，未提供时为空对象/列表）、`task_context`（任务文本来源/字数/摘录/问题数/模板提示）、`artifacts`（`result_json`、`library_dir='library'`、`manifest`、`operations_log`、`rollback_manifest`、`rules_snapshot`、`index_json='index.json'`、`inventory_json='inventory.json'`、`versions_json='versions.json'`、`recovery_log_json='recovery_log.json'`、`path_base`），以及 `output_contract` 要求的全部字段（映射关系见 `contract_coverage`：直接键记 `direct`，同义键记 `aliased_from:<目标>` 并列入 `contract_aliases`，未知键再按小写词元启发式匹配已有分区并记 `heuristic_alias_from:<目标>`，仍未匹配字段置 `null`、记 `null_unmapped` 并列出在 `contract_notes.unmapped_contract_fields`）。
- 派生分区：`inventory`（每个输入的 `original_path`、`sha256`、`size`、`extension`、`kind`、`status`、`text_source`、`readable`、`permissions`、`source`、`skip_reason`）；`index`（`terms` 词项 → id 列表最多 5000 个并标记 `truncated`，`by_tag`/`by_directory`/`by_kind`/`by_topic`、`term_count`；每个条目的贡献包含 `final_path`/`archive_path`/`doi`/`aliases`）；`topics`（主题 → 排序后的条目 id 列表，跳过 `skipped` 条目，`general` 等未命中主题也计入）；`duplicates`；`file_types`；`recovery_log`。其中 `index.json`、`inventory.json`、`versions.json`、`recovery_log.json` 另存为输出目录下的独立 JSON 文件，内容分别等于 `result.json` 的 `index`/`inventory`/`versions`/`recovery_log` 分区（`skipped`/`duplicate_archived`/`version_archived`/`conflict_retained`/`related_material_linked`/`needs_review`/`version_conflict`/`rollback_available` 事件及 `recommended_action`）。
- `operations.jsonl` 每行一个操作，记录 `seq`、`id`、`action`（place/archive/skip）、`source`、`target`、前后 sha256、`reversible=true` 与原因。
- `verify` 根据 `case.json` 与 `rules.snapshot.json` 重算并执行 23 项检查：`required_output_files`（含四个清单与四个派生文件）、`case_id_matches`、`required_sections`、`output_contract_fields_present`、`manifest_matches_plan`、`library_matches_plan`、`operations_jsonl_matches_result`、`all_operations_reversible`、`every_input_covered`、`manifest_paths_safe`、`library_files_complete`、`library_no_extra_files`、`library_hashes_match`、`rollback_manifest_present`、`rollback_paths_safe`、`rollback_manifest_matches`、`path_changes_cover_manifest`、`sources_cover_inputs`、`skipped_failures_consistent`、`derived_sections_match_plan`（含 `topics`）、`derived_artifact_files_present`、`derived_artifact_files_match`、`status_and_summary_match_plan`。
- `rollback` 只删除 `rollback.json` 中路径为安全相对路径（无盘符、无 `..`、非绝对路径）且哈希仍匹配的受管副本，跳过被修改文件与不安全路径条目并写入 `rolled_back.json`；原始输入始终不变。
- 幂等：对同一受管输出目录重复 `apply` 得到逐字节一致的结果 JSON、清单与文件树（不包含时间戳）。
- 检索 `query_results`：把问题切为词元——拉丁词（长度 ≥ 2、去除英语停用词）与中文片段（长度 ≤ 6 的整段或长片段二字组，去除中文停用词如“论文/研究/哪些/关于”）——并做中英文同义词扩展（如 preprint↔预印本、article↔期刊论文、thesis↔学位论文、supplement↔补充材料、duplicate/copy↔重复/副本、version↔旧版本/版本、conflict↔冲突、skipped↔缺失/跳过、alias↔别名、metadata↔元数据）；在文件名、归档路径、标题、作者、期刊、DOI、arXiv、关键词、摘要、年份、标签、主题、kind、别名、条目备注与跳过原因上匹配，返回 `query_id`、`query`、`terms`、`matched_terms`、`unmatched_terms`、`total_matches`、`matches`（最多 10 个，含 `id`/`score`/`matched_terms`/`path`/`status`/`kind`/`title`/`year`/`doi`/`aliases`/`duplicate_of`/`related_to`，经同义扩展命中的项另含 `expanded_matches`）、`top_match`（首个命中项的 `id`/`path`/`title`/`status`/`kind`/`doi`/`aliases`/`duplicate_of`/`related_to`）、`citations`（最多 3 条命中证据）与 `answer`（一句话结论：以 `Top match F00x: <标题> (<年份>) [status]` 开头，命中时依次附带 `; stored at <归档路径>`、`; DOI <doi>`、`; duplicate_of X` 或 `; related_to X`、`; N matching item(s)` 与未命中词元，无命中时明确说明）；`status` 为 `matched`/`no_match`，`evidence` 给出词元与来源；不调用外部服务。
- `run` 为一条命令流水线（默认 `/input/case.json` → `/app/output/library` → `/app/output/result.json`，`verify` 报告写到 `/app/work/verify-report.json`）；当 `--result` 的父目录与库输出目录不同时，`apply`/`run` 会把 `manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json` 及派生文件 `index.json`、`inventory.json`、`versions.json`、`recovery_log.json` 复制到结果文件旁（`artifacts` 记录相对路径基准），`run` 的 stdout 摘要包含 `artifact_files`；失败时向 `--result` 写出 `status=failed` 的诚实结果（含 `case_id`、契约键、`error`、`failures` 与 `recovery.strategy=not_started`），退出码 2，stderr 不打印绝对路径或回溯。

## 7. 与现有工具的分工和复用

- 对比 Zotero/EndNote 等文献管理器：本技能不依赖 GUI、数据库或网络，直接读取原始目录/清单并在沙盒内产出可机器复核的 JSON 与日志，适合批处理和自动化评分场景；元数据抽取保留逐字段证据与来源。
- 对比 fdupes/rmlint 等去重工具：精确哈希之外还结合 DOI/arXiv/标题+作者+年份识别“同文不同名”，并区分预印本/正式版/补充材料等版本角色，同优先级冲突不擅自删除而是双方保留待复核。
- 对比 rename/bulk-rename 工具：命名由可配置模板和抽取元数据驱动，带安全化、截断、大小写不敏感冲突后缀、`name_notes` 与 `manifest`/`rollback` 清单，可在不修改输入的前提下原子发布与回滚。
- 复用方式：`assets/example_rules.json` 可直接作为自定义领域词表与模板起点；`scripts/lc_core.py` 中的 KV/BibTeX/RIS/JATS/PDF/DOCX 解析、文件名解析与 `normalize_fields` 可独立导入用于其他科研整理流水线；`verify` 的 23 项检查与 `manifest.json`/`operations.jsonl`/派生索引文件格式可作为同类整理任务的审计模板；`assets/tag_vocabulary.json` 提供可复用的标签同义词、主题种子词与命名占位符，`assets/example_output.json` 为标明示例的示意输出。

## 8. 边界与限制

- PDF 解析器不执行 OCR，不解析加密 PDF；CID 字体仅在流内提供 ToUnicode CMap（`bfchar`/`bfrange`）时可解码，不完整支持其他编码、复杂过滤器或跨行断词；Flate 压缩流可解压扫描（单流上限 400KB、最多 80 个），其他过滤器或更深层对象结构可能漏检；多字体互相冲突的 ToUnicode CMap 不合并猜字，解码结果不唯一时对应文本留空，因此部分 CID 字体 PDF 可能缺少正文文本但不会输出错字；无 CMap 的十六进制字符串仅在字节可读作 ASCII 纯文本时解码；此类文件标记 `scanned`/`encrypted`/`needs_review`，需要人工或外部 sidecar 文本补充。
- 主题与标签完全由可配置词表驱动；词表未覆盖的领域会落到 `unknown_topic` 并保留证据为空，不猜测。
- 版本关系依赖 DOI、arXiv、标题+作者（+年份）或字节哈希/显式关系；缺少这些字段且标题差异很大的不同版本不会被合并，属于有意的保守行为；由自由文本备注推断关系时要求同时提到至少两个条目名/路径（长度 ≥ 3）且含明确版本或重复线索，仅作为显式关联的补充，不替代哈希/DOI/标题键分组；含否定表述的备注会被跳过，可能漏掉个别真实关系，属于保守取舍。
- 目录扫描模式下的根目录覆盖层只识别固定文件名（`metadata.json`、`aliases.json`/`alias.json`、`version_notes.json`/`administrative_version_notes.json`、`admin_notes.json`/`administrative_notes.json` 等）；其他自定义文件名请写在 `case.json` 顶层字段或通过清单传入；任务文本提示只识别常见占位符模板与 Questions/问题 列表，不解析复杂自然语言指令，结果仍以显式 `rules` 为准。
- 所有输出为 UTF-8 无 BOM 文本，仅依赖 Python 3.10+ 标准库，可离线确定性运行。
