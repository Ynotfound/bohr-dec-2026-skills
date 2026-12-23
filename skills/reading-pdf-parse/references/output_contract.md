# 契约参考 · 输入、parsed.json、result.json 与 verify 自查

本文件说明 `scripts/pdfparse.py` 读什么、写什么、如何自查。输入输出均为 UTF-8 JSON（输入允许 BOM），输出统一无 BOM、LF 换行、`sort_keys=True, indent=1`。

## 1. 输入：case.json 与 PDF

顶层应是 JSON 对象；未识别的键不报错，也不臆造其值。

| 语义 | 键（别名） | 说明 |
| --- | --- | --- |
| 案例 id | `case_id`（`id`、`caseId`、`uid`；也查 `case`/`meta`/`input` 子对象的 `case_id`/`id`/`caseId`） | 缺失且未给 `--case-id` 时回退为 PDF 文件名，再回退 `unknown` |
| PDF 路径 | `pdf`、`pdf_path`、`input`、`file`、`path`、`document`（可为字符串或含 `pdf`/`pdf_path`/`path`/`file` 的对象） | 相对路径相对 case 文件所在目录解析；`--pdf` 优先 |
| 输出契约 | `output_contract`（列表，或含 `fields`/`required`/`keys`/`required_fields` 的对象；对象无这些键时取其自身键名）；另有顶层 `required_fields`、`result_fields` | 列出的每个字段都会出现在 `result.json` 中（缺失写 `null` 并记入 `contract_gaps`） |

`--require a,b,c` 追加契约字段。字段名先精确匹配 `result.json`，再查别名表：

| 契约字段（别名） | 映射到 |
| --- | --- |
| `title` / `authors` / `affiliations` / `abstract` / `keywords` | `metadata.*` |
| `sections` / `tables` / `figures` / `equations` / `captions` / `references` / `blocks` / `full_text` / `status` / `diagnostics` / `verification` / `pages` | 同名顶层键 |
| `text` | `full_text` |
| `metadata` / `document` | `metadata` |
| `uncertainty` / `uncertainties` | `uncertainty` |
| `evidence` | `evidence` |
| `reading_order` | `blocks` |

映射不到或值为 `null` 的字段记入 `contract_gaps`；`limits` 追加 `[contract_gap] requested fields without a computed value: ...`；若此时 `status` 为 `success` 则降为 `partial` 并在 `change_log` 记录。不要手工删改这些标记。

## 2. 中间 schema

### 2.1 `rpp.extract.v1`（`extract_document` 输出，`extract --out` 可见）

```
{schema, backend, pdf_version, file, sha256, bytes,
 pages: [{page, width, height, rotation, lines: [{bbox, text, size, font, bold, runs, flags}],
          images: [{bbox, index}], image_count, drawings, tables: [{bbox, rows, n_rows, n_cols, method, confidence}],
          char_count, no_text_layer, ocr, flags}],
 warnings: [...], stats: {pages, text_chars, no_text_pages, garbled_chars}, backend_attempts: [...]}
```

### 2.2 `rpp.parsed.v1`（`build_document` 输出，写 `parsed.json`）

顶层键：`schema`、`tool`（`reading-pdf-parse 1.0`）、`file`、`sha256`、`bytes`、`status`、`metadata`、`sections`、`tables`、`figures`、`equations`、`captions`、`references`、`blocks`、`full_text`、`headers_footers`、`footnotes`、`uncertainties`、`diagnostics`、`reading_order_basis`、`warnings`。

- `metadata`：`title`、`title_block`、`title_basis`、`authors`、`affiliations`、`abstract`、`keywords`、`page_count`、`body_font_size`、`author_blocks`、`affiliation_blocks`、`abstract_blocks`、`keyword_blocks`。
- `blocks[]`：`id`（`p{页}-b{序号}`）、`page`、`order`（1..N 连续）、`role`、`bbox`、`text`、`size`、`bold`、`flags`；按角色附加 `section_id`、`heading`、`caption`、`target`、`equation`、`table_id`。
- `sections[]`：`id`、`number`、`title`、`kind`、`level`、`basis`、`parent`、`heading_block`、`page`、`bbox`、`blocks`、`children`、`text`。
- `tables[]`：`id`、`block_id`、`page`、`bbox`、`rows`、`n_rows`、`n_cols`、`label`、`caption`、`caption_block`、`caption_basis`、`header_rows`、`method`、`confidence`、`source`、`block_ids`。
- `figures[]`：`id`、`label`、`caption`、`caption_block`、`page`、`bbox`、`image_index`、`source`、`basis`。
- `equations[]`：`id`、`block_id`、`page`、`bbox`、`number`、`text`、`raw`、`symbols`、`section_id`。
- `captions[]`：`id`、`block_id`、`page`、`bbox`、`kind`、`label`、`text`、`target`。
- `references[]`：`index`、`label`、`text`、`year`、`doi`、`page`、`block_id`、`bbox`、`section_id`。
- `headers_footers[]`：`page`、`text`、`bbox`、`role`（`header`/`footer`/`page_number`）、`pages_seen`、`basis`；`footnotes[]`：`page`、`text`、`bbox`、`size`、`basis`。
- `uncertainties[]`：`{kind, page, detail}`；`diagnostics`：`backend`、`backend_attempts`、`pdf_version`、`pages`、`blocks`、`text_lines`、`sections`、`tables`、`figures`、`captions`、`equations`、`references`、`headers_footers`、`footnotes`、`extracted_chars`、`block_chars`、`excluded_table_chars`、`garbled_chars`、`body_font_size`、`page_sizes`。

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
| `metadata`、`diagnostics`、`verification` | 同 `parsed.json`（`verification` 为 `verify_parsed` 的结果） |
| `change_log` | `extract` / `layout` / `structure` / `verify` 四步摘要，加 `note` 与 `contract` 降级记录 |
| `parsed_document` | 完整的 `rpp.parsed.v1` 文档 |
| `reading_markdown` | 与 `reading.md` 相同的内容 |
| `result_verification` | `verify_result` 的结果（5 项） |
| `contract_gaps` | 仅当有缺口时出现：无值的契约字段名列表 |
| 契约字段 | `output_contract` / `--require` 指定且不在固定键中的字段；按别名表填值，填不出为 `null` |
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

`pdfparse.py verify <target>`：目标是 `parsed.json` 时跑 15 项 `verify_parsed`；是 `result.json`（含 `parsed_document` 或 `schema == rpp.result.v1`）时跑 5 项 `verify_result` 加 15 项 `verify_parsed`，共 20 项。全部通过退出码 0，任一失败退出码 1；`--out report.json` 写出完整检查报告。

### 4.1 `verify_parsed` 的 15 项

| # | 检查名 | 判定 |
| ---: | --- | --- |
| 1 | `schema` | `schema == rpp.parsed.v1` |
| 2 | `unique_block_ids` | 块 id 全为非空字符串且互不重复 |
| 3 | `reading_order` | `order` 恰为 1..N 且所有 `role` 在白名单内 |
| 4 | `page_references` | 块页码为 int 且 1 ≤ page ≤ 页数；无块时通过 |
| 5 | `bbox_geometry` | 非空 bbox 为 4 个有限数、不反转、不越出页面 2pt 容差 |
| 6 | `char_coverage` | 块字符数 / (抽取字符数 − 表内剔除字符) 在 [0.75, 1.5]；无抽取文本时通过 |
| 7 | `sections` | 章节 id 唯一；`heading_block` 存在且角色为 `heading`；`parent` 存在且层级更浅；`blocks`/`children` 引用存在 |
| 8 | `references` | `label` 非空者互不重复；存在 references 章节时不得为空 |
| 9 | `tables` | 表 id 唯一；行列非空且 `n_rows`/`n_cols` 与 `rows` 一致；`block_id`、`caption_block` 引用存在 |
| 10 | `equations` | 编号非空者互不重复；`text` 或 `raw` 非空；`block_id` 存在 |
| 11 | `captions_figures` | caption 的 `block_id` 存在，`target` 指向存在的表/图；图都有存在的 `caption_block` |
| 12 | `text_decoding_flags` | 含 U+FFFD 的块必须带 `garbled` 标志 |
| 13 | `header_footer_excluded` | 页眉页脚文本（规范化、长度 ≥ 2）不得作为普通块正文再次出现（caption/table 角色除外） |
| 14 | `status_consistency` | `success` 无不确定性；`failed` 无块；`partial` 必须有不确性 |
| 15 | `metadata_title` | 有标题时 `title_block` 存在且角色为 `title` |

### 4.2 `verify_result` 的 5 项

`status`（合法值）、`case_id`（有 case 时须一致，否则非空）、`contract_fields`（请求的契约字段都在结果中）、`embedded_verification`（`verification` 为含 `ok` 的对象）、`parsed_document_present`（`success`/`partial` 时须为 `rpp.parsed.v1` 对象；`failed` 时允许为任意对象或 `null`）。

## 5. `reading.md` 与 `--out-dir` 产物

`run` / `parse` 在输出目录写三个文件：`result.json`（仅 `run`）、`parsed.json`、`reading.md`。`reading.md` 是供人复核的锚定 Markdown：`# 标题`、`Authors:`、`Affiliations:`、`> source: 文件 | backend: 后端 | status: 状态`；有摘要/关键词时给出 `## Abstract` 与 `Keywords:`；随后按页输出 `## Page N`，每个块以 `[块 id | 角色]` 开头（heading 块渲染为对应级别的 `#` 标题并附标签，table 块输出 Markdown 表格，equation 块放入代码围栏并标注 `equation (编号)` 或 `equation (unnumbered)`，其余块输出 `[id | 角色] 文本`）；末尾 `## Uncertainties` 列出每条不确定性。精确坐标、bbox 与全部结构化字段以 `parsed.json` / `result.json` 为准。

## 6. 退出码与坏输入

| 情况 | 行为 |
| --- | --- |
| 正常完成 | `backends` / `probe` / `extract` / `parse` / `finalize` / `run` / `demo` 返回 0 |
| `verify` 不通过 | 返回 1，打印 `ok: false` 与失败检查 |
| 用法错误（`argparse`） | 返回 2 |
| 输入错误（`RppError`：case/JSON 非法、PDF 不存在、空文件、非 PDF、加密、不支持的 PDF 特性） | 打印 `{ok: false, error: ...}` 返回 2 |
| `run` 抽取失败（加密、损坏、缺路径、无可用后端） | 仍写 `result.json`：`status: failed`、`uncertainty: [{kind: extract_failed, ...}]`、`error: ...`，返回 0 |
| 扫描件（无文字层、无 OCR） | 正常返回 0；`status: failed`、`uncertainty: [{kind: no_text_layer, ...}]`、`blocks: []` |
| `run` 的 `--case` 读不出（非法 JSON 等） | 在 `change_log` 追加 `note`，按无 case 继续（仍用 `--pdf` 或尝试从 case 发现 PDF） |

契约示例见 `assets/example_case.json`（自造虚构示例，非正式案例）。
