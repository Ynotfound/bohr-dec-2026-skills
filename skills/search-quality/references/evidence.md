# 证据定位与复核

## 1. 支持的原文标记

`sq_io.parse_blocks` 把每个候选的文本切成块，并按行识别页码与章节：

| 写法 | 作用 |
| --- | --- |
| `## Methods`、`# Abstract`（# 后需空白或中文）、`# Page 3: Results`、`[section: Methods]`、`## 章节：方法` | 设置章节（`#H` 等无空白开头的表格行不当标题） |
| `[[page 3]]`、`[p.3]`、`[page 3]`、`--- Page 3 ---`、`## Page 3` | 设置页码 |
| 文本中行内的 `[p.4]` 或 `[page 4]` | 归一化时转成页码标记 |
| 空行 | 分段；每段成为一个 block |

候选可用以下任一结构提供正文，优先级从高到低：`passages`（`[{page, section, text}]`）、`pages`（`[{page, text}]`，页码取 `page`/`number` 或顺序号）、`sections`（`{章节名: 文本}`，名字里的数字作为页码）、`full_text` / `fulltext` / `extracted_text` / `article_text` / `plain_text` / `text_content` / `ocr_text` / `text` / `content` / `body` / `manuscript`、`file` / `pdf_path` / `extracted_text_path` 等（相对输入目录的 `.txt`/`.md`/`.json`/`.csv`/`.html`/`.xml` 文本，或 `.pdf`）、`abstract` / `abstractText`。JATS/HTML 标记（`<jats:p>`、`<h4>`、`<jats:title>` 等）在归一化时清洗为纯文本或 `## 标题` 行。Word 等其他二进制文件不解析，只记录 `unsupported_binary_source`，评价时弃权。

**PDF 最佳努力结构化抽取**：`sq_io.extract_pdf_text` 优先只用标准库：展开 `ObjStm` 对象流与普通对象的 `stream ... endstream`，对 `/FlateDecode` 用 `zlib` 解压（支持 PNG/TIFF 预测器），按内容流操作符顺序提取文本（`Tj`/`TJ`/`'`/`"`），依据 `Tf` 字体与 `ToUnicode` CMap（`beginbfchar`/`beginbfrange`、bfloat 十六进制码）解码 CID/子集字体，字面字符串支持括号转义、八进制与 UTF-16BE BOM，十六进制字符串按字体 CMap 或 UTF-16BE/单字节解码，`Td`/`TD`/`Tm`/`T*` 换行拼接。若存在 `/Catalog`→`/Pages`→`/Kids` 页树，按页序输出 `[[page N]]` 并按常见章节标题（Abstract/Introduction/Methods/Results/Discussion/Conclusion/References 等）插入 `# Section`；无页树或解析失败时退回对象流扫描。文本需通过 `_pdf_text_ok` 门槛（长度、字母数、可打印比例）才视为有效；抽取结果含乱码特征（高比例私用区/替换符）时拒收，避免把字体编码垃圾当全文。内置解析失败或过短时，再尝试本地 `pdftotext -layout -enc UTF-8`（仅当环境存在该命令，按换页符切页并加 `[[page N]]`），仍无效则查找同名 `.txt`/`.md`/`.markdown`、`<stem>.ocr.txt`、`<pdf名>.txt`、`<stem>_extracted.txt` 伴随文本。成功时候选得到 `full_text` 并记 `pdf_text_extracted:<文件名>`（伴随文本回退记 `pdf_text_extracted_from_sibling:<pdf>:<txt>`）；失败记 `pdf_text_extraction_failed:<文件名>` 或 `skipped_unparseable_pdf:<文件名>`，候选保留原有 `abstract_only` / `metadata_only` 可得性并弃权。加密、扫描图像、无 CMap 的复杂 CID 字体与图表数值仍不在能力范围内，不要据此声称已读全文。

**伴随文件与目录扫描**：输入目录（根目录及两级子目录）中的工作流、rubric、契约、引用图与导入/增量状态伴随文件先由 `_load_companions` 读取：`workflow`/`quality_workflow` 等键进入 `query_log` 与 `tracking`；`output_contract` 并入契约；`rubric`/检查点清单进入 `rubric` 与评价；引用图/参考文献伴随文件并入输入引用图；导入/增量状态原样回显且不应用。输入没有候选列表时按相对路径排序扫描：`.txt`/`.md`/`.csv`/`.tsv`/`.html`/`.xml` 作为全文记录（子目录路径写入 `file`/`source_file`，`doc_id` 加目录前缀）；`.json` 尝试抽取记录数组（Crossref `message.items`、EuropePMC `resultList.result`、通用 `records`/`results`/`data`/`candidates` 等，字典键可为记录 ID 并注入 `doc_id`），成功记 `json_records_loaded:<文件名>:<条数>`，无数则记 `skipped_non_record_json`；文件名含 `reference`/`citation`/`graph`/`query`/`queries`/`rubric`/`checklist`/`import`/`state`/`criteria`/`log`/`history`/`contract`/`manifest`/`timeline`/`incremental`/`workflow` 的 JSON 视为索引/状态/伴随文件跳过并记 `skipped_state_or_index_json:<文件名>`；`.pdf` 走上面的抽取（失败时先尝试同名伴随文本，记 `pdf_text_extracted_from_sibling:<pdf>:<txt>`，否则记 `skipped_unparseable_pdf:<文件名>`）；已有可解析 PDF 的同名 `.txt`/`.md` 文本跳过并记 `skipped_text_sibling_of_pdf:<文件名>`；其他文件记 `skipped_non_text_file:<文件名>`；`.pdf` 超过 25MB 或其它文件超过 400KB 记 `skipped_large_file:<文件名>`。`task.md`、`case.json`、`readme.md`、`resources.yaml`、`environment.yaml`、`manifest.json` 跳过。所有名称与路径在结果中截断为 300 字符以内并转为相对形式。

**来源响应归并与字段别名**：候选列表可在 `candidates`、`records`、`documents`、`papers`、`works` 等键下，或嵌套在来源响应对象中（深度不超过 4，跳过 rubric/查询/引用图/导入状态等非候选键，按内容去重后归并，记 `candidate_source:nested_record_scan`）。字段别名：记录 ID `id`/`doc_id`/`document_id`/`record_id`/`paper_id`/`item_id`/`source_id`（或字典键）；标题 `title`/`name`（列表自动拼接）；年份 `year`/`pubYear`/`issued`/`published`/`published-print`/`published-online`/`date` 等（支持 `{date-parts: [[2021, 5]]}`）；期刊 `venue`/`journalTitle`/`container-title`/`journalInfo.journal` 等；作者 `author`（Crossref `{given, family}`）/`authorList`/`authorString`/`authors`；DOI `doi`/`DOI`/`doi_url`；链接 `url`/`links`/`fullTextUrlList.fullTextUrl`；标识 `pmid`/`pmcid`/`pmc`/`arxiv_id`/`openalex_id` 等与 PubMed `articleids`（`pubmed`/`pmc`/`doi`）存入候选 `identifiers`（`extra` 标量同步保留）；关键词 `keywords`/`keywordList`；摘要 `abstract`/`summary`/`abstractText`。字典键为记录 ID 的嵌套记录会把键注入 `doc_id`（不覆盖已有值）；来源标注的 `is_fixture`/`synthetic*` 等夹具标记原样保留，不改写为真实文献。记录内 `reference`/`references`/`referenceList` 解析为 `{ref_key, doi, title, year, venue, authors}`（最多 12 位作者），进入候选 `references` 与引用图。重复记录合并时，保留者缺失的元数据可由同组记录补齐并重算分数，候选记 `metadata_enriched_from_duplicate_record`。输入引用图的边进入 `references`（`origin: input_reference_graph`）与 `tracking.reference_graph`，`applied: false`，只索引不篡改候选引用计数来源。

`availability` 若声明为 `full_text`，但正文仅有 Abstract 段落，会降级为 `abstract_only` 并写入 `full_text_declared_but_only_abstract_available`。

## 2. 证据对象的字段

```json
{
  "doc_id": "trial-alpha",
  "quote": "The trial was open-label and participants were not blinded to group allocation.",
  "block_id": "trial-alpha-b004",
  "page": 2, "section": "Methods", "paragraph": 4, "sentence_index": 1,
  "char_start": 0, "char_end": 76,
  "match_type": "risk", "cue": "open-label", "severe": false,
  "quote_sha256": "…16 位十六进制…"
}
```

- `quote` 是块内按句切分得到的原文片段，不是改写或拼接。
- `block_id` 是 `doc_id + '-b' + 三位序号`，唯一对应一个块；`page`、`section`、`paragraph`、`sentence_index` 构成可读定位。
- `char_start`/`char_end` 是 `quote` 在所属 block 文本中的字符区间（UTF-8 解码后的 Python 字符下标），`block_text[char_start:char_end].strip() == quote`。
- `quote_sha256` 是 `sha256(quote.strip())` 的前 16 位十六进制。
- `checkpoint_id` 由评估阶段附加；`evidence_index` 中每条再分配 `evidence_id`（`E0001` 起）。

## 3. 定位与证据优先顺序

1. 按文档块顺序（页码、章节、段落自然顺序）扫描每个块；块内按句号、问号、叹号等句末标点切句（小数点如 `0.05` 不切分；句末标点后跟空格、换行或文本结尾均可切分，过短片段与下一句合并）。
2. 每个检查点分别扫描正向线索（`evidence`）与风险线索（`risk_evidence`），每类保留最先命中的 1 条（内部最多扫描 2 条）。同一句命中多个线路索时，优先记录 `high:` 严重风险线索。
3. 有全文时，`reported` / `reported_with_concern` 至少带 1 条 `evidence`；`concern_only` 的 `evidence` 为空、`risk_evidence` 非空；`not_reported` 两者皆空；`insufficient_evidence` 两者皆空。
4. 不跨块拼接引句，不引用摘要代替正文方法；无法定位的证据不写入。
5. 输入检查点清单时，正向/风险线索改用该条目的 `cues` / `risk_cues`；`cue_source: derived` 的线索同样按句匹配（英文词附词干变体，中文问题/关键词经内置双语词表展开英文线索并补筛选后的中文二元组），仍属词面派生，判定需人工确认。
6. 每个线索命中先做否定语境检查：同一分句内前置否定（`no`/`not`/`without`/`never`/`none`/`neither`/`nor`/`lacks` 或中文 `无`/`未`/`不`/`非`/`缺乏`，最多回看 4 个英文词或 3 个汉字）或后置 `was not used/performed/reported` 会屏蔽该命中；`no conflict of interest` / `no competing interest` 为正向披露白名单。含否定的风险线索（`high:no control group`、`not blinded`、`not randomized`）整体匹配，不受屏蔽影响，因此“无对照组/未随机”不会被同句正向词误判为合格。

## 4. `verify` 做哪些核对

`sq_verify.verify_result` 独立重算并检查：

- `case_id` 与输入一致；契约字段与固定顶层字段齐全；状态取值合法。
- `candidates`、`evaluations`、`omissions` 中的 `doc_id` 都来自输入且唯一；`evaluations` 覆盖全部候选；筛选决策与理由字段完整。
- 每个引句：`block_id` 存在；`quote` 是该块原文子串；`page`、`section` 与块一致；`char_start/char_end` 切片等于 `quote`；`quote_sha256` 一致；`evidence_index` 数量与各检查点证据数相等。
- 每个文档：用 `sq_rules.aggregate_overall` 重算总体等级与计数，必须与存储值一致；非全文文档必须为 `insufficient_evidence` 且所有检查点为 `insufficient`；`reported` 类检查点必须带证据。
- `search_summary.counts` 与候选列表实际计数一致；`contract_fill` 与顶层字段一致。
- `ranking` 序号为 `1..n`、`doc_id` 顺序与 `candidates` 一致、`decision` 合法；`references` 为列表、`ref_id` 唯一、`source_doc_id` 与 `resolved_doc_id` 都来自输入、各候选 `reference_count` 之和等于引用索引条数；`query_log` 为含 `query_terms` 列表的对象；`tracking` 为对象，回显标志 `workflow_executed`/`reference_graph_applied`/`import_state_applied` 必须为 `false`，`import_scope` 取值合法。
- `scope_limits.live_remote_coverage`、`global_novelty_or_latest_publication_claim`、`fabricated_full_text_or_citation_or_status_claim` 均为 `false`，且 `tracking.workflow_executed`/`reference_graph_applied`/`import_state_applied` 与 `tracking.reference_graph.stats.input_graph.applied` 必须为 `false`。
- `rubric` 概览含 `version`、`source`（`input`/`builtin`）与 `checkpoint_count`：`source: input` 时必须等于输入检查点条数，`builtin` 时非空；每篇 `evaluations` 的 `appraisal_dimensions` 与顶层 `appraisal_dimensions`（`[{doc_id, dimensions}]`）覆盖四类维度且每维带 `id`（`research_design`、`measurement_and_analysis`、`bias_risk`、`evidence_sufficiency`）；`review_queue` 条目 `queue_id` 唯一、`priority` 为 `high`/`medium`/`low`、`doc_id`（冲突项可逗号分隔多个）均来自输入。

失败的典型原因：手工改写了 `quote` 但未更新定位；把摘要引句标成 `page 2`；删除了某条证据却未同步 `evidence_index`；改动了 `overall.grade` 未重算；契约字段被删除。`verify` 返回 `ok=false` 并给出具体 `issues`，据此修正后重跑。

## 5. 输入异常与处置

| 情况 | 脚本行为 | 结果中的位置 |
| --- | --- | --- |
| 文件缺失、非 UTF-8、JSON 语法错误或其他未预期异常 | `run` 捕获后仍写出如实的空壳结果与校验报告，CLI 退出码 2、输出 `error/message`；`inspect`/`verify` 等直接报错退出 | `<outdir>/result.json`（`status: failed_input`、`self_check.ok=false`、`uncertainty` 含 `input_failed:`） |
| 候选无标题且无摘要 | 排除，`missing_metadata` | `omissions`、`reason_codes` |
| 无年份或超出年限 | 排除，`year_out_of_range` | `omissions` |
| 重复 DOI/标题 | 保留信息更全者，其余 `duplicate_record` | `omissions`、`duplicate_of` |
| 同 DOI 不同标题/年份 | 保留重复合并决定，另记冲突 | `conflicts` |
| 全文不可得/受限 | 仍参与排序，但评价全部弃权 | `availability`、`uncertainty` |
| 空候选集（含目录无可用文本） | 不编造，状态 `empty_no_candidates` | `status_detail`、`notes` |
| PDF 抽取失败或过短 | 先回退同名伴随文本或本地 `pdftotext`；仍失败记 `pdf_text_extraction_failed` / `skipped_unparseable_pdf`，弃权 | `notes`、`availability` |
| 输入含查询日志/迭代/导入状态/引用图 | 原样回显，`executed_iterations=1`，`import_state_applied=false`、`reference_graph_applied=false`、`workflow_executed=false` | `tracking`、`query_log`、`uncertainty` |
| 输入含 organizer-local 增量导入/状态 | 识别为 `import_scope: organizer_local_incremental`，只回显不执行导入、不声称远端覆盖 | `tracking.import_scope`、`scope_limits`、`uncertainty` |
| 输入含引用图伴随文件/嵌套引用图 | 边并入 `references`（`origin: input_reference_graph`）并统计解析结果，`applied=false` | `references`、`tracking.reference_graph.stats.input_graph` |
| 子目录与伴随文件混放 | 根目录与两级子目录均扫描；工作流/rubric/契约/引用图/状态文件作为伴随材料加载，不入候选 | `query_log`、`rubric`、`tracking`、`contract_fill` |
| PDF 含页树/ObjStm/子集字体 ToUnicode CMap | 按页序输出 `[[page N]]` 与章节标题，解码成功则提取全文（记 `pdf_text_extracted:<文件名>`），乱码或过短拒收 | `notes`、`availability`、`page`/`section` |
| 输入检查点清单缺关键词 | 从条目文本派生线索（英文词干、中文双语扩展与二元组）并标 `derived` | 检查点 `cue_source`、`rationale`、`uncertainty` |
