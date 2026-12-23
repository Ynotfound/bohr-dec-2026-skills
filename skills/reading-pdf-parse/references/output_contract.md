# 契约参考 · 输入、parsed.json、result.json 与 verify 自查

本文件说明 `scripts/pdfparse.py` 读什么、写什么、如何自查。输入输出均为 UTF-8 JSON（输入允许 BOM），输出统一无 BOM、LF 换行、`sort_keys=True, indent=1`。

## 1. 输入：case.json 与 PDF

顶层应是 JSON 对象；未识别的键不报错，也不臆造其值。

| 语义 | 键（别名） | 说明 |
| --- | --- | --- |
| 案例 id | `case_id`（`id`、`caseId`、`uid`；也查 `case`/`meta`/`input` 子对象的 `case_id`/`id`/`caseId`） | 缺失且未给 `--case-id` 时回退为 PDF 文件名，再回退 `unknown` |
| PDF 路径 | `pdf`、`pdf_path`、`paper`、`paper_pdf`、`article`、`document_pdf`、`input_pdf`、`file`、`path`、`document`、`input`、`source`（任意层嵌套的字符串，以 `.pdf` 结尾；优先查这些键） | 相对路径相对 case 文件所在目录解析；`--pdf` 优先；case 未给出可用路径时从 case 目录（含两级子目录，扩展名大小写不敏感）及 `/input` 发现：唯一 PDF 直接取，多份时按文件名含 `paper|article|main|input|document|reading` 优先 |
| 输出契约 | 容器键 `output_contract`、`output_contracts`、`contract`、`required_output`、`required_outputs`、`output_fields`、`required_fields`、`result_fields`、`deliverable_fields`、`must_include`（任意嵌套，深度 ≤ 4）：值为字段名列表、逗号/分号/换行分隔的字符串，或含 `fields`/`required`/`keys`/`required_fields`/`columns`/`items` 的对象/含 `name`/`field`/`key`/`id`/`title` 的列表项 | 列出的每个字段都会出现在 `result.json` 中（缺失写 `null` 并记入 `contract_gaps`）；`result_verification.contract_fields` 复查 |

`--require a,b,c` 追加契约字段。字段名解析顺序：① `result.json` 已有同名键且非 `null` → 直接使用（`contract_resolution[k] = k`）；② 别名表精确匹配（`title`、`authors`、`affiliations`、`abstract`、`keywords` → `metadata.*`；`text` → `full_text`；`metadata`/`document` → `metadata`；`uncertainty`/`uncertainties` → `uncertainty`；`reading_order` → `blocks`；`sections`/`tables`/`figures`/`equations`/`captions`/`references`/`blocks`/`full_text`/`status`/`diagnostics`/`verification`/`pages`/`evidence`/`headers_footers`/`footnotes`/`handoff`/`state_reason`/`source`/`case_id`/`limits` → 同名顶层键；`reading_markdown`/`markdown`/`markdown_report`/`reading_report` → `reading_markdown`；`parsed_document`/`parsed_result`/`parse_result`/`structured_result`/`main_result`/`reading_result` → `parsed_document`；`input_id`/`task_id`/`source_id` → `case_id`；`page_furniture`/`running_headers`/`running_footers` → `headers_footers`；`language` → `metadata.language`）；③ 启发式关键词（对规范化字段名做子串匹配，按下列顺序取第一条命中）：`page_count`/`num_pages`/`pages_count` → `len(pages)`；`full_text`/`fulltext`/`plain_text`/`raw_text`/`text_content` → `full_text`；`headers_footers`/`header_footer`/`running_head`/`running_footer`/`page_furniture`/`furniture` → `headers_footers`；`reading_markdown`/`markdown`/`reading_report`/`markdown_report` → `reading_markdown`；`main_result`/`reading_result`/`parse_result`/`structured_result`/`parsed_result`/`parsed_document`/`parsed_output` → `parsed_document`；`input_id`/`task_id`/`source_id` → `case_id`；`footnote` → `footnotes`；`reference`/`bibliograph`/`citation` → `references`；`section`/`heading`/`outline`/`structure` → `sections`；`table` → `tables`；`figure`/`fig` → `figures`；`equation`/`formula` → `equations`；`caption` → `captions`；`keyword` → `keywords`；`abstract`/`summary` → `abstract`；`affiliation`/`institution` → `affiliations`；`author` → `authors`；`title` → `title`；`evidence`/`provenance`/`locator`/`anchor`/`grounding`/`source_location` → `evidence`；`uncertain`/`limitation`/`caveat`/`unknown` → `uncertainty`；`verif` → `verification`；`diagnos`/`metric`/`statistic` → `diagnostics`；`metadata`/`front_matter`/`frontmatter` → `metadata`；`reading_order`/`layout`/`block` → `blocks`；`page` → `pages`；`handoff`/`manual`/`followup` → `handoff`；`change_log`/`changelog`/`audit_log` → `change_log`；`source`/`input` → `source`；`status`/`state`/`outcome` → `status`。例如 `paper_title` → `title`、`bibliography` → `references`、`section_outline` → `sections`、`page_count` → `len(pages)`、`uncertainty_notes` → `uncertainty`（空列表也算有值，不算缺口）；`mystery_score` 无命中 → 缺口。注意 `unknown` 是 `uncertainty` 的关键词，字段名含 `unknown` 会被解析为 `uncertainty` 而不是缺口。

映射不到或值为 `null` 的字段写 `null` 并记入 `contract_gaps`；`limits` 追加 `[contract_gap] requested fields without a computed value: ...`；若此时 `status` 为 `success` 则降为 `partial` 并在 `change_log` 记录。`contract_resolution` 记录每个请求字段的来源（顶层键名、`metadata.*`、`len(pages)`、`uncertainty`、`attached` 或 `null`）。不要手工删改这些标记。

### 1.1 `overview` 与 `attach` 工作流

- `pdfparse.py overview result.json`（或 `parsed.json`）输出：`schema`、`case_id`、`status`、`state_reason`、`source`、`title`、`authors`、`affiliations`、`abstract_chars`、`keywords`、`counts`（pages/sections/tables/figures/equations/captions/references/blocks/headers_footers/footnotes/uncertainty）、`block_roles`、`sections`、`tables`（含 `numeric_cols`）、`figures`、`equations`、`references`（前 80 条）、`uncertainty`、`contract_gaps`、`verification` 与 `result_verification` 的 summary、`handoff`。
- `pdfparse.py attach result.json --patch p.json [--case case.json|DIR] [--require a,b] [--force]`：把 `p.json`（JSON 对象，字段→值）合并进 `result.json` 并重跑 `verify_result`。规则：流水线自有字段 `schema`/`tool`/`parsed_document`/`verification`/`result_verification`/`source` 不可 attach（`RppError`，CLI 返回 2）；目标字段已有非空值且不同、又未给 `--force` → 拒绝覆盖并返回 2；补丁里的 `null` 等价于继续留缺口。合并后按 `contract_keys` + `--require` + 原 `contract_gaps` 重算缺口：无缺口时删除 `contract_gaps`、去掉 `limits` 里的 `[contract_gap]` 行；若 `status == partial` 且无不确定性且 `verification.ok` 为真 → 升回 `success`；若仍有缺口且 `status == success` → 降为 `partial`。`contract_resolution` 中更新的字段记为 `attached`，`change_log` 追加 `{step: attach, ...}`，`state_reason` 与 `handoff` 同步重算。CLI 成功输出 `{status, case_id, updated_keys, contract_gaps, result_verification, out}`（默认原地写回，`--out` 可另存）。建议补丁值写为 `{"value": ..., "evidence": "页码/块 id/bbox"}` 以便复核。

## 2. 中间 schema

### 2.1 `rpp.extract.v1`（`extract_document` 输出，`extract --out` 可见）

```
{schema, backend, pdf_version, file, sha256, bytes,
 pages: [{page, width, height, rotation, lines: [{bbox, text, size, font, bold, runs, flags}],
          images: [{bbox, index}], image_count, drawings, tables: [{bbox, rows, n_rows, n_cols, method, confidence}],
          char_count, no_text_layer, ocr, flags}],
 truncated, total_pages, warnings: [...], stats: {pages, text_chars, no_text_pages, garbled_chars}, backend_attempts: [...]}
```

行记录可选 `scripts: [{kind, text, bbox}]`；`truncated` 为真时 `pages` 只含前 `max_pages` 页，`warnings` 追加截断说明。

### 2.2 `rpp.parsed.v1`（`build_document` 输出，写 `parsed.json`）

顶层键：`schema`、`tool`（`reading-pdf-parse 1.0`）、`file`、`sha256`、`bytes`、`status`、`metadata`、`sections`、`tables`、`figures`、`equations`、`captions`、`references`、`blocks`、`full_text`、`headers_footers`、`footnotes`、`uncertainties`、`diagnostics`、`reading_order_basis`、`warnings`。

- `metadata`：`title`、`title_block`、`title_basis`、`authors`、`affiliations`、`abstract`、`keywords`、`page_count`、`body_font_size`、`author_blocks`、`affiliation_blocks`、`abstract_blocks`、`keyword_blocks`、`front_matter`（标题前 `role: front` 块的文本列表）、`front_blocks`。
- `blocks[]`：`id`（`p{页}-b{序号}`）、`page`、`order`（1..N 连续）、`role`、`bbox`、`text`、`size`、`bold`、`flags`；可选 `scripts`（`[{kind: sup|sub, text, bbox}]`，最多 40 条）、`continued_to`/`continued_from`（跨页续接的块 id）；按角色附加 `section_id`、`heading`、`caption`、`target`、`equation`、`table_id`。角色白名单：`title`、`authors`、`affiliation`、`abstract`、`keywords`、`heading`、`body`、`caption`、`equation`、`reference`、`table`、`footnote`、`front`、`empty`。
- `sections[]`：`id`、`number`、`title`、`kind`、`level`、`basis`、`parent`、`heading_block`、`page`、`bbox`、`blocks`、`children`、`text`。
- `tables[]`：`id`、`block_id`、`page`、`bbox`、`rows`、`n_rows`、`n_cols`、`numeric_cols`、`label`、`caption`、`caption_block`、`caption_basis`、`header_rows`、`method`、`confidence`、`source`、`block_ids`。
- `figures[]`：`id`、`label`、`caption`、`caption_block`、`page`、`bbox`、`image_index`、`source`、`basis`。
- `equations[]`：`id`、`block_id`、`page`、`bbox`、`number`、`text`、`raw`、`symbols`、`superscripts`、`subscripts`、`section_id`。
- `captions[]`：`id`、`block_id`、`page`、`bbox`、`kind`、`label`、`text`、`target`。
- `references[]`：`index`、`label`、`text`、`year`、`doi`、`authors`、`title`、`venue`、`url`、`arxiv`、`page`、`block_id`、`bbox`、`section_id`。
- `headers_footers[]`：`page`、`text`、`bbox`、`role`（`header`/`footer`/`page_number`）、`pages_seen`、`basis`；`footnotes[]`：`page`、`text`、`bbox`、`size`、`basis`。
- `uncertainties[]`：`{kind, page, detail}`，`kind` 包括 `no_text_layer`、`ocr_text`、`garbled_font`、`title_missing`、`title_basis`、`backend_warning`、`no_pages`、`sparse_text_layer`、`truncated`；`reading_order_basis[]`：每页 `{method, columns, gutters?, page, body_lines}`（`method` 为 `simple_xy`、`column_gutter_xy`、`multi_column_gutter_xy` 或 `sequential_no_geometry`）；`diagnostics`：`backend`、`backend_attempts`、`pdf_version`、`pages`、`blocks`、`text_lines`、`sections`、`tables`、`figures`、`captions`、`equations`、`references`、`headers_footers`、`footnotes`、`extracted_chars`、`block_chars`、`excluded_table_chars`、`truncated`、`garbled_chars`、`body_font_size`、`page_sizes`。

## 3. `rpp.result.v1`（`finalize` / `run` 写出的 `result.json`）

固定顶层键：

| 键 | 内容 |
| --- | --- |
| `schema` | `rpp.result.v1` |
| `tool` | `reading-pdf-parse 1.0` |
| `case_id` | 案例 id（见 §1） |
| `status` | `success` / `partial` / `failed` |
| `source` | `{file, sha256, bytes, backend, pages}` |
| `title`、`authors`、`affiliations`、`abstract`、`keywords` | 取自 `metadata`（缺失为 `null` 或 `[]`） |
| `sections`、`tables`、`figures`、`equations`、`captions`、`references`、`blocks` | 与 `parsed.json` 相同 |
| `full_text` | 块文本按 order 以 LF 连接，页首插入 `[[page N]]` |
| `pages` | 每页 `{page, width, height, blocks, chars, roles, block_ids}` |
| `evidence` | 可回查定位索引，见 §3.1 |
| `uncertainty` | 即 `parsed.uncertainties` |
| `limits` | 每条不确定性格式化为 `[kind] detail`；有契约缺口时追加 `[contract_gap] ...` |
| `headers_footers`、`footnotes`、`reading_order_basis` | 同 `parsed.json`（移除的页眉页脚/脚注记录、每页阅读顺序依据） |
| `state_reason` | 一句话说明当前状态（成功/失败原因/不确定性 kinds/未填契约字段） |
| `handoff` | 人工接管列表：每条不确定性或缺口 → `{page, kind, detail, action}`；`success` 时为 `[]` |
| `metadata`、`diagnostics`、`verification` | 同 `parsed.json`（`verification` 为 `verify_parsed` 的结果，17 项） |
| `change_log` | `extract` / `layout` / `structure` / `verify` 四步摘要，加 `note`、`contract`（解析与降级）与 `attach` 记录 |
| `parsed_document` | 完整的 `rpp.parsed.v1` 文档 |
| `reading_markdown` | 与 `reading.md` 相同的内容 |
| `result_verification` | `verify_result` 的结果（6 项） |
| `contract_resolution` | 仅当请求了契约字段时出现：`{字段: 来源}`（顶层键名、`metadata.*`、`len(pages)`、`uncertainty`、`attached` 或 `null`） |
| `contract_gaps` | 仅当有缺口时出现：无值的契约字段名列表 |
| 契约字段 | `output_contract` / `--require` 指定且不在固定键中的字段；按精确键、别名表、启发式关键词依次填值，填不出为 `null` |
| `error` | 仅 `run` 抽取抛错时出现：`异常类型: 消息` |

### 3.1 `evidence` 证据索引

`evidence[]` 每项都带 `kind`、`page`、`block_id`、`bbox`、`text`，便于逐条回到 PDF 定位：

| `kind` | 来源 | 额外字段 |
| --- | --- | --- |
| `title` | `metadata.title` + `title_block` | — |
| `section` | 每个 `sections[]` | `id`、`level`、`blocks`（块数） |
| `table` | 每个 `tables[]` | `id`、`caption_block` |
| `equation` | 每个 `equations[]` | `id`、`number` |
| `figure` | 每个 `figures[]` | `id`、`source`（`block_id` 为 `caption_block`） |
| `caption` | 每个 `captions[]` | `id` |
| `references` | 有参考文献时一条汇总 | 条目数与页码列表 |

`page` 为 1 起始页码；`bbox` 为 `[x0, y0, x1, y1]`（pt，左上原点）；`block_id` 指向 `blocks[]` 中的 `id`。

## 4. `verify` 自查

`pdfparse.py verify <target>`：目标是 `parsed.json` 时跑 17 项 `verify_parsed`；是 `result.json`（含 `parsed_document` 或 `schema == rpp.result.v1`）时跑 6 项 `verify_result` 加 17 项 `verify_parsed`，共 23 项。全部通过退出码 0，任一失败退出码 1；`--out report.json` 写出完整检查报告。

### 4.1 `verify_parsed` 的 17 项

| # | 检查名 | 判定 |
| ---: | --- | --- |
| 1 | `schema` | `schema == rpp.parsed.v1` |
| 2 | `unique_block_ids` | 块 id 全为非空字符串且互不重复 |
| 3 | `reading_order` | `order` 恰为 1..N 且所有 `role` 在白名单内 |
| 4 | `page_references` | 块页码为 int 且 1 ≤ page ≤ 页数；无块时通过 |
| 5 | `bbox_geometry` | 非空 bbox 为 4 个有限数、不反转、不越出页面 2pt 容差 |
| 6 | `char_coverage` | 块字符数 / (抽取字符数 − 表内剔除字符) 在 [0.75, 1.5]；无抽取文本时通过 |
| 7 | `sections` | 章节 id 唯一；`heading_block` 存在且角色为 `heading`；`parent` 存在且层级更浅；`blocks`/`children` 引用存在 |
| 8 | `references` | `label` 非空者互不重复且 `index` 互不重复（无 label 的作者-年份条目合法）；存在 references 章节时不得为空 |
| 9 | `tables` | 表 id 唯一；行列非空且 `n_rows`/`n_cols` 与 `rows` 一致；`block_id`、`caption_block` 引用存在 |
| 10 | `equations` | 编号非空者互不重复；`text` 或 `raw` 非空；`block_id` 存在 |
| 11 | `captions_figures` | caption 的 `block_id` 存在，`target` 指向存在的表/图；图都有存在的 `caption_block` |
| 12 | `text_decoding_flags` | 含 U+FFFD 的块必须带 `garbled` 标志 |
| 13 | `header_footer_excluded` | 页眉页脚文本（规范化、长度 ≥ 2）不得作为普通块正文再次出现（caption/table 角色除外） |
| 14 | `status_consistency` | `success` 无不确定性；`failed` 无块；`partial` 必须有不确性 |
| 15 | `metadata_title` | 有标题时 `title_block` 存在且角色为 `title` |
| 16 | `cross_page_links` | `continued_to` 指向存在且 `continued_from` 指回本块、页码 +1 的块；`continued_from` 对称且页码 −1 |
| 17 | `scripts_traceable` | 块 `scripts` 为列表，每项 `kind` 为 `sup`/`sub`、`text` 非空且出现在块 `text` 中、`bbox` 合法且落在块 `bbox` 内（±2pt）；公式 `superscripts`/`subscripts` 每项都出现在 `raw` 中 |

### 4.2 `verify_result` 的 6 项

`status`（合法值）、`case_id`（有 case 时须一致，否则非空）、`contract_fields`（请求的契约字段都在结果中）、`embedded_verification`（`verification` 为含 `ok` 的对象）、`parsed_document_present`（`success`/`partial` 时须为 `rpp.parsed.v1` 对象；`failed` 时允许为任意对象或 `null`）、`evidence_links`（`evidence` 为列表，每项有 `kind`；`block_id` 非空时存在于 `parsed_document.blocks`；`page` 为 `1..页数` 的整数；`bbox` 为 4 个有限数）。

## 5. `reading.md` 与 `--out-dir` 产物

`run` / `parse` 在输出目录写三个文件：`result.json`（仅 `run`）、`parsed.json`、`reading.md`。`run` 未给 `--out-dir` 时：`/app/output` 或 `/input` 存在则默认写 `/app/output`，否则写当前目录。`reading.md` 是供人复核的锚定 Markdown：`# 标题`、`> source: 文件 | backend: 后端 | status: 状态`、元数据表（`Authors`/`Affiliations`/`DOI`/`Year`/`Venue`/`arXiv`/`Pages`/`Structure` 计数）；有摘要/关键词时给出 `## Abstract` 与 `Keywords:`；随后 `## Document outline` 以缩进列表给出章节大纲（`编号 标题 (p.页码, 章节 id)`，按 `level` 缩进）；正文按页以 `<!-- page N -->`（HTML 注释，不占 `#` 标题层级）分隔，每个块以 `[块 id | 角色]` 锚定：heading 块渲染为带编号的 `#` 标题（`## 1 Introduction`、`### 2.1 ...`，并附 `[id | heading]` 标签），table 块输出 Markdown 表格网格，equation 块放入代码围栏并标注 `equation (编号)` 或 `equation (unnumbered)`，其余块输出 `[id | 角色] 文本`；已出现在元数据表/摘要中的标题、作者、单位、摘要与关键词前置块不重复渲染。随后 `## Extracted structure index` 汇总表格（id/页/行列/方法/置信度/表注）、图（id/页/标签/来源/图注）、公式（id/页/编号/表达式）与结构化参考文献（标签或序号/作者/标题/期刊/年份/DOI/arXiv/URL/页码）；末尾 `## Uncertainties` 列出每条不确定性（`[kind] detail`）。精确坐标、bbox 与全部结构化字段以 `parsed.json` / `result.json` 为准。

## 6. 退出码与坏输入

| 情况 | 行为 |
| --- | --- |
| 正常完成 | `backends` / `probe` / `extract` / `parse` / `finalize` / `run` / `overview` / `attach` / `demo` 返回 0 |
| `verify` 不通过 | 返回 1，打印 `ok: false` 与失败检查 |
| 用法错误（`argparse`） | 返回 2 |
| 输入错误（`RppError`：case/JSON 非法、PDF 不存在、空文件、非 PDF、加密、不支持的 PDF 特性） | 打印 `{ok: false, error: ...}` 返回 2 |
| `attach` 补丁非法（非对象、改流水线自有字段、无 `--force` 覆盖非空旧值、目标不是 `result.json`） | 打印 `{ok: false, error: ...}` 返回 2，原文件不变 |
| `--max-pages N` 截断 | 正常返回 0；`diagnostics.truncated: true`、`uncertainty` 追加 `truncated`，结果落为 `partial` |
| 0 页 PDF | `run` 返回 0；`status: failed`、`uncertainty: [{kind: no_pages, ...}]`、`blocks: []` |
| 有图但文字层极少（0 < 字符 < 40） | 正常解析；`uncertainty` 追加 `sparse_text_layer`，结果落为 `partial` |
| `run` 抽取失败（加密、损坏、缺路径、无可用后端） | 仍写 `result.json`：`status: failed`、`uncertainty: [{kind: extract_failed, ...}]`、`error: ...`，返回 0 |
| 扫描件（无文字层、无 OCR） | 正常返回 0；`status: failed`、`uncertainty: [{kind: no_text_layer, ...}]`、`blocks: []` |
| `run` 的 `--case` 读不出（非法 JSON 等） | 在 `change_log` 追加 `note`，按无 case 继续（仍用 `--pdf` 或尝试从 case 发现 PDF） |

契约示例见 `assets/example_case.json`（自造虚构示例，非正式案例）。

## 8. 问答字段与命令（增补）

### result.json 问答字段（case 含问题时写入）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `questions` | list | `{id, question, required, source}`，来自 case 的 questions 等键与 required_answers 必答集合 |
| `answers` | list | 每条 `{id, question, status, answer, value, evidence_class, evidence[{page, block_id, bbox, quote, locator}], method, reason}`；`status` 为 `answered` / `undetermined` / `open`；`method` 为 `rule:<名称>`（自动）或 `attached`（经 attach/answer 写入） |
| `open_questions` | list | 尚未回答且未标 undetermined 的问题 id；为空且自检通过时状态可为 `success` |

- `evidence_class`：`direct`（原文直接陈述）、`inferred`（跨块/推导，建议写 `reason`）、`undetermined`（文档不回答，必须写 `reason` 且不得带 `answer`）。
- answers 类契约字段别名（`answers`、`question_answers`、`answer_list`、`qa_answers`、`answer_map`）自动指向同一份答案列表；`attach` 合并答案后会刷新这些别名。
- 存在 open 问题或 answers 字段为空时状态降为 `partial`；解决后自动升回 `success`。

### `verify_result` 的 `answers` 检查（第 7 项）

触发条件：case 含问题（questions 等键或 required_answers）或契约字段含 answers 别名；无问答案例仍为 6 项检查（共 23 项，有问答案例 24 项）。失败标签：

| 标签 | 含义 |
| --- | --- |
| `answers must be a list of objects` | `answers` 不是对象列表 |
| `answers[i]:id` | 缺少非空字符串 id |
| `answers[i]:duplicate_id:<id>` | 同一 id 出现多次 |
| `answers[i]:open` | 条目未回答（status 为 open 或缺少答案文本） |
| `answers[i]:evidence_missing` | answered 但 evidence 不是非空列表 |
| `answers[i]:evidence[j]:block_missing` | `block_id` 不在 parsed_document 中 |
| `answers[i]:evidence[j]:page` | 页码不是 1..N 的整数 |
| `answers[i]:evidence[j]:page_mismatch` | 页码与块所在页不一致 |
| `answers[i]:evidence[j]:quote_not_found` | 引文规范化后不是块文本或全文的子串 |
| `answers[i]:evidence[j]:no_quote_or_locator` | 只有 block_id/page 而无 quote，也无 locator 落点 |
| `answers[i]:ungrounded` | 该条没有任何合格证据 |
| `answers[i]:evidence_class` | `evidence_class` 不是 direct/inferred（undetermined 走专门分支） |
| `answers[i]:evidence_class_missing` | `evidence_class` 为空且未写 `reason` |
| `answers[i]:undetermined_with_answer` | undetermined 却带答案文本 |
| `answers[i]:undetermined_reason_missing` | undetermined 未写 `reason` |
| `missing_answers:<ids>` | 问题列表中的 id 没有对应答案条目 |
| `status_success_with_open_questions` | `status: success` 却有 open 或缺失问题 |
| `open_questions_with_success` | `open_questions` 非空却 `status: success` |
| `contract_field_empty:<key>` | 契约字段为 answers 别名但值为空 |

- 证据定位方式：带 `block_id` 时引文须在块文本中（page 若给须与块一致）；不带 `block_id` 时引文须在全文或块文本中；仅给 `locator` 时必须同时给出有效 `page`（1..N）或存在的 `block_id`；字符串形式的证据视为逐字引文。

### CLI：`locate` 与 `answer`

- `locate result.json --query 关键词 [--page n] [--top k] [--out f]`：输出 `{mode: query, query, terms, count, matches[{block_id, page, role, section_id, section_title, bbox, score, matched_terms, quote, block_chars}]}`；`--exact 引文 [--block id] [--page n]`：输出 `{mode: exact, query, terms: [], count, matches[...]}`（找不到时 `count: 0`，退出码仍为 0）。缺 `--query`/`--exact` 或目标不可读返回 2。
- `answer result.json --id qN (--text 答案 --quote 引文 ... [--class direct|inferred] [--value v] | --block id [--page n] | --undetermined --reason 原因) [--allow-new] [--case case.json] [--require a,b] [--out f]`：输出 `{status, case_id, answered_id, open_questions, contract_gaps, result_verification, result_failed_checks, out}`。
- `answer` 拒绝并返回 2（原文件不变）的情形：目标不是 `result.json`（`rpp.result.v1`）；缺 `--id`（且无法从唯一问题推断）；id 不在已知问题中且未加 `--allow-new`；`--quote` 未逐字出现在原文；`--block` 不存在或与 `--page` 不一致；回答缺少 `--text`；无 `--quote`/`--block` 证据；`--undetermined` 未给 `--reason`。
- 虚构示例见 `assets/example_case.json`（含 3 个虚构问题）与 `assets/example_output.json`（问答字段节选，不代表官方评分）。
