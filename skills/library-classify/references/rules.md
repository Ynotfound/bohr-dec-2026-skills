# library-classify 规则与数据契约

本文档说明 `library-classify` 的输入输出契约、分类/命名/去重规则、降级策略和限制。所有判断只使用输入文件内容、文件名、同目录同名 sidecar 与 `case.json` 中显式给出的元数据，不调用网络模型，不补造缺失字段。

## 1. 输入契约

### 1.1 case.json 顶层字段

| 字段 | 说明 |
|-|-|
| `case_id`（或 `id`） | 输入标识，原样写入 `result.json.case_id`。缺失时回退为文件名并写入 `notes`。 |
| `files` / `library` / `items` / `materials` / `entries` | 文件清单，元素可为相对路径字符串或对象（见 1.2）。 |
| `library_dir` / `input_dir` / `materials_dir` / `root_dir` / `input_path` / `library_path` / `root` | 若未提供清单，则递归扫描该目录。均缺省时按 `case.json` 所在目录及其 `library/`、`files/`、`materials/`、`data/`、`input/` 子目录查找。 |
| `rules` | 规则对象或相对本文件的规则 JSON 路径（见第 4 节）。 |
| `sidecars` | `{相对路径或文件名: 文本或文本文件路径}`，为扫描件/无法解析文件提供外部文本层；也可用命令行 `--sidecars` 指向 `<相对路径>.txt` 目录。 |
| `output_contract` | 官方输出契约，支持对象（`fields`/`required`/`properties` 或直接键名）与列表。所有键都会出现在 `result.json` 中，缺失字段以 `null` 占位并在 `contract_notes` 说明。 |
| `aliases` | `{路径或文件名: 别名说明或元数据对象}`。字符串写入条目 `notes`，对象合并进元数据。 |
| `metadata` / `metadata_overrides` | `{路径或文件名: 元数据对象}`，优先级低于条目自带 `metadata`。 |
| `version_notes` | `{路径或文件名: 说明或元数据对象}`，说明写入 `notes` 作为证据。 |
| `administrative_notes` / `admin_notes` | `{路径或文件名: 管理备注}`，写入条目 `notes`。 |
| `queries` / `questions` / `searches` | 可选检索问题列表。存在时输出 `query_results`。 |
| 其他键 | 保留在 `result.json.case_context`，不丢弃原始上下文。 |

### 1.2 文件条目格式

- 字符串：相对 `case.json` 所在目录的路径。
- 对象：`path`/`name`/`relpath`/`file` 指定相对路径；`metadata` 提供显式元数据；`text`/`content`/`text_content`/`ocr_text` 提供内联文本；`render` 可选 `pdf`、`pdf_no_text`、`pdf_corrupt`、`pdf_encrypted`、`docx`，用于把内联文本合成为真实可解析文件（自测与示例使用）；`readable: false` 或 `permission` 为 `denied`/`none` 表示无读取权限。
- 若相对路径文件不存在，会尝试条目对象中的 `source_path`/`file_path`/`abs_path`/`local_path`/`src_path`。
- 目录扫描模式忽略隐藏文件（任一上级目录以 `.` 开头）以及根目录下的 `case.json`、`task.md`。
- 绝对路径、`..`、空路径、符号链接、无权限、文件缺失分别产生 `unsafe_or_empty_path`、`symlink_not_followed`、`permission_denied`、`missing_file`，进入 `skipped` 与 `failures`，不会被当成已完成。

## 2. 文本与元数据提取

### 2.1 文本来源优先级

1. 条目内联 `text` 或 `sidecars` / `--sidecars` 外部文本层（`text_source` 记为 `sidecar` 或 `entry_text`）；
2. 文件字节：UTF-8 BOM → UTF-16 BOM → 含 NUL 视为二进制 → UTF-8 → GB18030 → Big5 → Latin-1（降级时记录 `legacy_encoding` 警告）；
3. PDF：内置保守解析器读取未加密、未压缩或 Flate 压缩内容流中的 `Tj`/`TJ` 等文本操作符，并读取文档信息字典的 `/Title`、`/Author`、`/Subject`；`/Encrypt` 标记加密，正文少于 30 字符标记 `text_layer_missing`（扫描件）；
4. DOCX：读取 `word/document.xml` 段落文本；
5. 其余类型无文本流时仅依据文件名与显式元数据。

### 2.2 元数据解析器

- **KV 行**：`Title:`、`Authors:`、`Year:`、`Journal:`、`DOI:`、`Keywords:`、`Abstract:`、`Type:` 等（中英冒号均可）。解析器按冒号切分，允许 PDF 文本抽取后多字段拼在同一行；同一字段先出现者优先。
- **BibTeX**：`@article{...}` 等条目中的 `title`、`author`、`year`、`journal`/`booktitle`、`doi`、`keywords`、`abstract`、`eprint`/`archiveprefix`。
- **RIS**：`TY`、`TI`/`T1`、`AU`/`A1`、`PY`/`Y1`、`JO`/`JF`/`T2`、`DO`、`KW`、`AB`、`UR`、`ER`。
- **JATS/XML**：`article-title`、`contrib`/`surname`、`pub-date/year`、`journal-title`、`article-id`（doi/arxiv）、`kwd`、`abstract`。
- **文件名**：`作者-年份-标题.ext`、`2107.12345v1.pdf`、`DOI` 片段、`YEAR` 词元；仅作最低优先级候选并记录 `metadata_evidence[:filename]`。

### 2.3 字段归一与优先级

- 归一字段：`title`、`authors`（列表）、`year`（4 位整数）、`journal`/`venue`、`doi`（小写、去 `https://doi.org/` 前缀）、`arxiv_id`、`keywords`、`abstract`、`declared_type`、`declared_version`、`related_doi`、`duplicate_of`、`version_of`、`notes`、`language`、`pages`、`publisher`、`url`。
- 每个字段候选带来源优先级：`filename=2`、`text_scan=4`、`pdf_meta/pdf_text/bibtex/ris/jats/docx=5`、`provided/alias/overlay/version_note=7`；同优先级后者覆盖前者。
- 最终 `metadata_sources` 记录字段来源类别，`metadata_evidence` 记录可复核定位（如 `text: line: Title: ...`、`pdf: info /Title`、`filename prefix`、`provided`）。缺失字段保持 `null`/空并进入 `uncertainty`，绝不推断作者、年份或 DOI。

## 3. 分类、主题、标签、命名

### 3.1 文献类型（kind）

按以下顺序判定并在 `kind_evidence` 记录信号：

1. 显式 `declared_type`（`map_type` 归一：article/preprint/conference/thesis/dataset/supplement/erratum/review/book/misc 等）；
2. 数据集：扩展名属于 `.csv .tsv .dat .nc .fits .h5 .hdf5 .parquet .xlsx .xls`；
3. 补充材料：文件名或标题中的 supplement/supporting information/SI/附录/补充材料；
4. 勘误：erratum/corrigendum/retraction/勘误/更正；
5. 学位论文：带词边界的 thesis/dissertation/doctoral/PhD/master thesis 或 学位论文/博士/硕士（避免命中 synthesis、photosynthesis）；
6. 会议论文：venue/文件名中的 conference/proceedings/workshop/symposium/neurips/icml/iclr/cvpr/acl 等；
7. 预印本：arXiv 标识、`preprint` 文件名/venue/类型；
8. 已发表论文：有期刊/DOI/卷期页码等已发表证据；
9. PDF 无文本层：`scanned`；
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

未知键原样保留；非法类型抛出带字段名的 `LCError`，CLI 以退出码 2 输出可读错误。命令行 `--rules` 覆盖 `case.json` 内联规则；`apply` 会把最终规则写入 `rules.snapshot.json`，`verify` 用该快照重算，保证可复核。

## 5. 去重与版本关系

1. 用并查集按以下键合并同组：`doi`、`related_doi`、去掉版本后缀的 `arxiv_id`、`titlekey`（归一标题 + 第一作者 + 年份）、`titleauth`（归一标题长度 ≥ 20 且第一作者相同）、字节级 `sha256`（仅非空文件）、显式 `duplicate_of` / `version_of`（支持 id、相对路径、文件名、去扩展名匹配）。
2. `version_role`：supplement/erratum/dataset 为附属角色；preprint、thesis、conference、revision（文件名/声明版本含 revis/修订/corrected）、published 为主角色；misc/scanned 为 other。附属角色不参与主版本竞争。
3. 主版本选择：按 `keep_priority` 取最优角色 → 年份最新 → 去除副本标记 `(1)`/`copy`/`副本`/`duplicate` 的罚分 → id 最小。
4. 若最优角色且同为最新年份的成员存在不同字节内容，判定为版本冲突：所有冲突成员状态 `conflict_retained`，都保留在整理目录，写入 `conflicts` 与 `uncertainty`，不擅自选边。
5. 其余同字节成员为 `duplicate`（`duplicate_of` 指向代表），不同字节的旧版本/预印本等为 `archived_version`（`related_to` 指向主版本）；二者分别归档到 `library/_archive/duplicates/<原相对路径>` 与 `library/_archive/versions/<原相对路径>`，不删除。
6. 补充材料、勘误、数据集等附属材料为 `related_material`，正常进入整理目录并用 `related_to` 指向同组主版本。
7. 每个版本组输出 `work_key`、`basis`（组内共享的合并键）、`canonical_id`、`conflict`、`members`、`kept`、`archived`。

## 6. 输出与自检

- `apply` 在临时 staging 目录构建 `library/`、`result.json`、`manifest.json`、`operations.jsonl`、`rollback.json`、`rules.snapshot.json` 与 `.library-classify` 标记，内部自检通过后原子替换目标目录；输入文件只读，绝不修改。
- `result.json` 顶层固定包含：`case_id`、`status`（`ok`/`partial`/`failed`）、`status_reasons`、`summary`、`input`、`output_contract`、`library`、`manifest`、`metadata`、`directories`、`versions`、`tags`、`operations`、`path_changes`、`sources`、`skipped`、`failures`、`conflicts`、`uncertainty`、`recovery`、`notes`、`limits`，以及 `output_contract` 要求的全部字段（缺失时置 `null` 并给出 `contract_notes`）；若输入含检索问题则追加 `query_results`。
- `operations.jsonl` 每行一个操作，记录 `seq`、`id`、`action`（place/archive/skip）、`source`、`target`、前后 sha256、`reversible=true` 与原因。
- `verify` 根据 `case.json` 与 `rules.snapshot.json` 重算，检查输出文件、`case_id`、必需分区、契约字段、manifest、library 投影字段、操作日志、可逆性、输入全覆盖、路径安全、文件完整性与哈希、rollback 清单。
- `rollback` 只删除 `rollback.json` 中哈希仍匹配的受管副本，跳过被修改文件并写入 `rolled_back.json`；原始输入始终不变。
- 幂等：对同一受管输出目录重复 `apply` 得到逐字节一致的结果 JSON、清单与文件树（不包含时间戳）。
- 检索 `query_results`：把问题切为拉丁词元（中文无空格时用整句），在文件名、标题、作者、期刊、DOI、关键词、标签、主题和 kind 上匹配并返回得分、条目 id、归档后路径；不调用外部服务。

## 7. 边界与限制

- PDF 解析器不执行 OCR，不解析加密 PDF，不完整支持 CID 字体、复杂编码或跨行断词；此类文件标记 `scanned`/`encrypted`/`needs_review`，需要人工或外部 sidecar 文本补充。
- 主题与标签完全由可配置词表驱动；词表未覆盖的领域会落到 `unknown_topic` 并保留证据为空，不猜测。
- 版本关系依赖 DOI、arXiv、标题+作者+年份或字节哈希；缺少这些字段且标题差异很大的不同版本不会被合并，属于有意的保守行为。
- 所有输出为 UTF-8 无 BOM 文本，仅依赖 Python 3.10+ 标准库，可离线确定性运行。
