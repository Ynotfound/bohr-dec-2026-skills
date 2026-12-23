# 算法参考 · 版面与结构识别规则

本文件说明 `scripts/` 中解析流水线每一步做什么、用到哪些阈值、为什么这样判定。阈值默认值定义在 `scripts/rpp_io.py` 的 `DEFAULT_CONFIG`，`assets/config.json` 是同一组数值的外部副本；`--config <json>` 可覆盖其中的数值键（未知键与非数值忽略，缺失键取默认值）。

## 0. 数据流与统一行结构

```
PDF → rpp_backends.extract_document → doc（schema rpp.extract.v1）
    → rpp_layout.layout_document    → layout（页眉页脚、脚注、沟槽排序、块）
    → rpp_struct.build_document     → parsed（schema rpp.parsed.v1）
    → rpp_compose.finalize          → result（schema rpp.result.v1）+ rpp_verify 自检
```

统一行记录：`{bbox: [x0, y0, x1, y1], text, size, font, bold, runs: [[x0, x1, text], ...], flags}`。坐标原点在页面左上角、单位 pt、y 向下增大；`runs` 保存同一行内各 span 的横向区间，供表格列锚点使用。行 bbox 高度约定约为 `0.8×size + 0.2×size = size`（原生后端：顶边 = 基线 − 0.8×字号，底边 = 基线 + 0.2×字号）。

## 1. 抽取层（rpp_backends.py / rpp_native.py）

**输入校验顺序**（`extract_document`）：文件不存在 → `PDF not found: ...`；0 字节 → `PDF is empty (0 bytes): ...`；前 1024 字节不含 `%PDF-` → `not a PDF (missing %PDF- header): ...`。均为 `RppError`，CLI 捕获后打印 `{ok: false, error: ...}` 并返回 2。

**后端选择**（`--backend auto`）：`fitz`（已安装时）→ `pdfplumber`（已安装时）→ `poppler`（PATH 上有 `pdftotext` 时）→ `native`（内置）。任一端抛错记入 `backend_attempts` 并尝试下一个；错误信息含 `encrypted` 时立即上抛（`encrypted PDF: password required`）。全部尝试完取字符数最多者；某个后端字符数 > 0 即停止。`backend_attempts` 每项为 `后端: 结果` 字符串，例如仅一项 `fitz: ok`，或先出现 `pdfplumber: ModuleNotFoundError: ...` 再出现 `native: ok`。

- **fitz**：`page.get_text('dict')` 的 span 合并为行（bbox 取 span 并集，size 取最大 span 字号，bold 由字体名含 bold 或 flags 位 16 判断）；`page.find_tables()` 收集表格网格（`method: fitz.find_tables`）。调用被 `redirect_stdout` 包裹，PyMuPDF 的提示信息不会污染 CLI 的 JSON 输出。
- **pdfplumber**：`extract_words` 按 `top` 聚合为行（容差 `max(2.0, 0.35×size)`），行内按列间隙切分：间隙 > `max(2.5×size, 18.0)` 且不属于「公式段 + 右侧 (N) 标签」时切分为多个单元格行段（每段成为一条行记录，`runs` 为词）；`find_tables()` 收集后端表格（`confidence: high`）。
- **poppler**：解析 `pdftotext -bbox-layout -enc UTF-8` 的 XHTML，`<line>` → 行、`<word>` → run；字号估计为 `(max yMax − min yMin) × 0.8`；不提供表格与图片列表。
- **native**：纯标准库 PDF 解析器。读取 `startxref`/xref 表与 xref 流、间接对象与对象流；支持 `FlateDecode`、`ASCIIHexDecode` 流；字体支持简单字体（`/Widths`，缺省宽 500；`/Encoding /Differences` 与 cp1252 基编码）与 Type0/Identity-H（双字节 CID，优先 ToUnicode CMap 的 `bfchar`/`bfrange`）；解释 `BT/ET/q/Q/cm/Tf/Tc/Tw/Tz/TL/Ts/Tm/Td/TD/T*/Tj/TJ` 以及单引号、双引号操作符的内容流，文本矩阵与 CTM 联合定位，按 `字宽/1000×字号` 推进；`re m l c v y f F f* S s B b h` 计入 drawings，页面资源中的图片 XObject 计入 image_count（不输出图片 bbox）。缺 ToUnicode 的 CID 字形输出 U+FFFD 并计入 `garbled_chars`；`/Encrypt` → `encrypted PDF: password required, cannot extract text offline`；不支持的滤镜或缺特性抛 `RppError` 并让 `auto` 回退。native 不做 `/Rotate` 旋转重排（`rotation` 记 0），也不产出表格网格。
- **行合并 `group_runs`**：run 按基线（yb）排序、同基线合并为行；相邻 run 间隙容差 `tol = 0.55×max(size)`，右延上限 `max(4×max(size), 36)`；左 run 被覆盖时用 prepend 合并；公式编号 (N) 始终并入左行。
- **公式标签合并 `_merge_eq_tags`**（fitz/pdfplumber/poppler）：若某行文本为独立标签 `(N)` 或 `(N.M)`，且与上一行同基线（`|Δcy| ≤ max(1.5, 0.4×size)`）并位于其右侧（`x0 ≥ 上一行 x1 − 0.5`），并入上一行。

**无文字层与 OCR**：每页 `char_count < 10` 记 `no_text_layer`。`--ocr auto` 仅对这些页尝试 OCR：引擎要求 PATH 上有 `tesseract`（优先 `pytesseract` + PIL，否则命令行 `tesseract <png> stdout --psm 6`），渲染优先 `pdftoppm -r 200 -png -singlefile`，其次 fitz `get_pixmap(dpi=200)`。OCR 行 `bbox: null`、`flags: ['ocr']`，页面标记 `ocr_text` 并计入正文。无引擎时不尝试，页面保持 `no_text_layer`，`warnings` 记录原因。

## 2. 版面层（rpp_layout.py）

**正文字号 `body_size`**：剔除页眉页脚后，按（字号，行文本长度）加权取累计权重过半处的字号；无字号信息时为 10.0。

**页眉/页脚 `detect_headers_footers`**：只看 bbox 顶边 ≤ `header_band×H`（0.085H）或底边 ≥ `(1 − footer_band)×H` 的边带行。比较键 = 规范化空白后转小写、连续数字折叠为 `#`。同一键在同一侧边带出现于 ≥ `repeat_min_pages`（默认 2，下限 2）页且文本 ≤ 140 字符 → `header` 或 `footer`（`basis` 记录出现页数）；否则匹配页码模式（纯数字、`- N -`、`Page N (of M)`、罗马数字）→ `page_number`。被标记行不进入正文，记录写入 `headers_footers`（`page, text, bbox, role, pages_seen, basis`）。

**脚注 `is_footnote_line`**：行底边 ≥ `(1 − 1.15×footer_band)×H`，且以下任一成立：以 † ‡ § ¶ ∗ ✉ 开头且长度 > 2；字号 ≤ 0.84×body_size 且长度 > 15。脚注行从正文排序中移除，生成 `hint: footnote` 的独立块（`role: footnote`），记入 `footnotes` 与 `blocks`，但不归属任何章节，也不参与标题、章节与 caption 判定。

**栏沟 `_find_gutter`**：内容边界 `lo/hi` 取全部行 x0 的 2% 分位与 x1 的 98% 分位，`W = hi − lo`。行数 < 6 或 `W ≤ 40` → 无沟槽。宽度 ≥ `hgap_ratio×W`（0.55W）的行视为通栏行，不参与统计。其余行按 x0 排序扫描，形成候选空隙 `(g0, g1, 左行数, 右行数)`；只保留同时满足以下条件的候选：间隙 ≥ `max(col_gap_pt, col_gap_frac×W)`（默认 max(10pt, 0.02W)）；空隙中心在 `[lo + 0.22W, lo + 0.78W]`；左右各 ≥ 3 行；左右各至少 3 行文本长度 ≥ 24；同基线配对（右行中心与某个左行中心 `|Δcy| ≤ 2.0pt`）的右行数 ≤ 0.5×min(左行数, 右行数)。合格候选中取最宽者。配对检查用于排除把表格列间空隙误判为栏沟（同一表格行被切成多个单元格行时会产生大量同基线配对）。

**阅读顺序 `order_lines`**：无沟槽 → `_simple_order`：按 y0、x0 排序，同基线行（`|Δcy| ≤ 0.45×行高`，行高取两者较大者）并为一行后按 x0 读出。有沟槽 `(g0, g1)`，`mid = (g0+g1)/2`：自上而下扫描；遇到横向跨越沟槽的行（`x0 < g1 − 1` 且 `x1 > g0 + 1`）时先 flush 已累积的栏内带（带内按 `x1 ≤ mid` 与 `x1 > mid` 分左右，先左后右、各自 `_simple_order`），再输出该通栏行；页尾 flush。`reading_order_basis` 每页记录 `method`（`column_gutter_xy` 或 `sequential_no_geometry`）与正文行数。

**块合并 `layout_document`**：按排序后的行顺序累积成块，以下任一条件满足则另起新块：上一行或当前行属于「单元起始」（caption 起始模式，或长度 ≤ 100 且匹配 `^编号 / 罗马数字 + 空白 + 大写` 的标题模式；`_starts_unit`）；行距 `gap > max(1.5, block_gap_ratio×max(ps,ls))`（0.42×字号）；字号差 `> 0.13×max(ps,ls)`；当前行 x0 比上一行左移 > 6pt；当前行 x0 比上一行右移 > `0.95×max(ps,ls)`（首行缩进或栏间回绕）。块文本用 `join_lines` 连接：行尾 `-` 且前词长度 ≥ 3 且后行小写开头 → 去连字符合并（`dehyphenated`）；行尾 `-` 且后行小写开头（短词）→ 保留连字符紧贴（`tight`）；CJK 相邻 → 直接相连（`tight`）；其余单空格连接。块记录 `id: p{页}-b{页内序号}`、`page`、`order`（全篇递增）、`bbox`（行 bbox 并集）、`text`、`size`（行字号中位数）、`bold`（过半行加粗）、`flags`（行级 flags 与合并 flags 的并集）、`line_count`、`hint`、`role`（初始为 `footnote` 或 `unassigned`）。

## 3. 结构层（rpp_struct.py）

**表格**（两类来源，结果合并进 `tables`，按页码、y0、id 排序）：

1. 文本网格 `extract_text_tables`：先 `_row_rows` 把同基线行（`|Δcy| ≤ max(1.5, 0.35×max(size))`）合成合成行，其 runs 按 x0 排序，间距 `< max(0.9×size, 6.0)` 的 run 合并。对序列位置 i，`_try_table` 要求：首合成行有 2–10 个列锚点（run 的 x0 去重，容差 6pt）、run 数等于锚点数、最大列间隙 ≥ `max(10pt, 1.6×size)`；后续合成行锚点数与首行相同（逐个 `|Δx0| ≤ 7pt`）、与上一行距离 ≤ `max(4pt, 1.9×size)`；至少 2 行、非空单元 ≥ 4、平均单元长度 ≤ 28。若候选表 bbox 落在后端表格 bbox 内的面积比例 ≥ 0.4 则跳过（避免与后端子表重复）；否则消费这些行，生成 `tbl-p{页}-{序号}` 表（`method: text_grid_runs`、`confidence: medium`、`source: layout`、`block_ids` 记录来源块）并新增 `role: table` 的块（文本为 Markdown 表格），原行块只保留未被消费的行。
2. 后端网格 `merge_backend_tables`：逐单元规范化空白、去全空行、右补空串对齐列数；若某个行块 bbox 与表格 bbox 的重叠 ≥ 该块面积的 50%，则删除该行块并累加 `excluded_table_chars`（供字符覆盖率自检）。后端表 `method` 为 `fitz.find_tables` 或 `pdfplumber.find_tables`，`source: backend`。

表记录字段：`id`、`page`、`bbox`、`rows`、`n_rows`、`n_cols`、`label`、`caption`、`header_rows`、`method`、`confidence`、`source`、`block_ids`；在 `parsed.json` 中 `block_id` 为 `id` 把前缀 `tbl` 换成 `tab` 的块号。表注匹配：同页的 Table caption 中，与表 bbox 中心纵向距离 ≤ 240pt 的最近者；`caption_basis: nearest caption on same page`，同时把该 caption 的 `target` 置为 `{kind: table, id, basis}`。

**标题 `title`**：取第 1 页第一个 `unassigned` 块。优先级：字号 ≥ `title_ratio`（1.35）× body_size → 选中（`title_basis: font size ...× body`）；否则字号 ≥ 1.15× body、为该页其余块最大字号且文本 ≤ 260 字符 → 选中（`largest page-1 font`）；若根本没有字号信息 → 选中并追加 `title_basis` 不确定性。其余情况不设标题并记 `title_missing`（抽取文本 > 0 时）。

**前置内容**：标题之后、遇到第一个章节标题之前（`front_open`）：匹配 `Abstract/摘要` 的块进入摘要模式（同行剩余文本 ≥ 25 字符则该块整块为 abstract，否则该块作为 heading 并进入摘要模式；摘要模式下后续非标题块均为 abstract）；匹配 `Keywords/关键词:` 的块进入关键词模式（后续非标题、非 caption、非 equation 的块并入关键词）；其余块含单位关键词（universit/institut/department/laborator/college/school/academy/cent(er|re)/faculty 或 大学/学院/研究所/实验室/研究院/系 等）且 ≤ 280 字符 → `affiliation`，否则为 `authors`。输出时作者按逗号与 and 拆分、单位按分号拆分、关键词按分号（单个时再按逗号）拆分。

**章节与标题 `match_heading`**：候选块需 ≤ 120 字符、`line_count ≤ 3`、且不是 caption 或 equation。依次判定：编号 `^N(.N)*.? + 大写/汉字`（`level = 点数 + 1`，上限 4）或罗马数字（level 1）；标题文本（去空白、去尾部冒号与句点）查 `KNOWN_HEADINGS` 表（abstract/introduction/methods/results/discussion/conclusion/references/acknowledgments/keywords/appendix/back_matter 及中文别名），已知标题即使不编号也识别，`kind` 取表中类别；编号模式且整行 ≤ 100 字符、不以句号结尾、≤ 14 词 → `section`（`basis: numbered heading pattern`）；否则字号 ≥ `heading_ratio`（1.12）× body、不以 `.` 或 `;` 结尾、≤ 14 词 → 标题（字号 ≥ 1.28× body 为 level 1，否则 level 2）；否则加粗、≤ 10 词、≤ 80 字符、≤ 2 行、不以 `.` 或 `;` 结尾 → level 3（`bold short line`）。进入 `references` 类章节后（`in_refs`）：仅字号 ≥ heading_ratio × body 的块才允许另起普通新章节，防止参考文献里的编号条目被误判为标题。章节记录：`id: sec-NN`、`number`、`title`、`kind`、`level`（1–4）、`basis`、`parent`（栈式父子关系）、`heading_block`、`page`、`bbox`、`blocks`（块 id 列表）、`children`、`text`（块文本以 LF 连接）。

**图注与图**：`caption_info` 匹配 `Figure / Fig. / Table / Scheme / Chart / Extended Data Fig / Supplementary Table|Figure / 图 / 表` 加编号（可带字母后缀）；若编号后的剩余文本以 shows/lists/summarizes/presents/reports/gives/compares/displays/contains/is/are/was/were 开头，则不当作 caption（正文里引用图表的句子不算）。caption 块 `role: caption`，带 `caption` 与 `target`。`Table` 类归表注，其余归图注。图记录由 figure 类 caption 生成：在同页未用过的后端图片中按 `|Δ中心 y| + 0.25×|Δx0|` 找最近者，距离 ≤ 560 → `nearest image on same page`；若仅有 1 张图且仅 1 个图注 → `only image on page`；匹配成功 `source: caption+image` 并填 `bbox` 与 `image_index`，否则 `source: caption_only`、`bbox: null`、`basis: unmatched`。图记录字段：`id: fig-NN`、`label`、`caption`、`caption_block`、`page`、`bbox`、`image_index`、`source`、`basis`；对应 caption 的 `target` 置为 `{kind: figure, id, basis}`。

**公式**：`equation_info` 处理长度 3–170 字符、≤ 26 词的行。行尾为 `(N)` / `(N.M)` / `(Na)` 且（含 ≥ 1 个数学符号或含 `=`/`≈`/`≤`/`≥`）且 ≤ 22 词 → 带编号公式；无编号但含 ≥ 2 个数学符号、含等号/近似/不等号、≤ 16 词且不以句号结尾 → 无编号公式。数学符号集合 `MATH_CHARS` = 常用希腊字母（α–ω、Α–Ω 子集）与 `±×÷≤≥≠≈∞∑∏∫√∂∇→←↔°′″·−∈∀∃⊂⊆∪∩`。输出：`id: eq-NN`、`block_id`、`page`、`bbox`、`number`、`text`（去掉行尾编号后的表达式）、`raw`（整行原文）、`symbols`（去重排序的数学符号）、`section_id`。

**参考文献**：进入 `references` 类章节后，块 `role: reference` 并归属该章节。`parse_references` 对每块按 `[n]` 标记切分：若 ≥ 2 个标记且首个在行首，则每段一条；否则单标记去前缀或整块一条。每条抽取 `label`（形如 `[n]`）、`year`（括号年份或独立 19xx/20xx）、`doi`（`10.xxxx/...`），并记录 `index`、`text`、`page`、`block_id`、`bbox`、`section_id`。无 `[n]` 标记的条目 `label: null`（验证只要求非空标签互不重复）。

**块角色白名单**（`verify_parsed` 的 `reading_order` 检查）：`title`、`authors`、`affiliation`、`abstract`、`keywords`、`heading`、`body`、`caption`、`equation`、`reference`、`table`、`footnote`、`front`、`empty`。

**文档状态**：`extracted_chars == 0` → `failed`；否则有任何不确定性 → `partial`；否则 `success`。不确定性来源：后端 warnings（`backend_warning`）、无文字层页（`no_text_layer`，有 OCR 时注明引擎）、OCR 页（`ocr_text`）、乱码字符（`garbled_font`，列出含 garbled 标志的块 id）、缺标题（`title_missing`）、无字号推断标题（`title_basis`）。`full_text` 由块按 order 拼接，页边界插入 `[[page N]]` 标记。

## 4. 阈值一览（assets/config.json 与 DEFAULT_CONFIG）

| 键 | 默认 | 含义 |
| --- | ---: | --- |
| `header_band` | 0.085 | 页眉带高度占页高比例 |
| `footer_band` | 0.085 | 页脚带高度比例（脚注判定用 1.15 倍） |
| `repeat_min_pages` | 2 | 页眉/页脚需重复出现的最少页数（下限 2） |
| `col_gap_pt` | 10.0 | 栏沟最小间隙（pt） |
| `col_gap_frac` | 0.02 | 栏沟最小间隙（占内容宽比例） |
| `hgap_ratio` | 0.55 | 宽度 ≥ 该比例内容宽的行视为通栏行 |
| `hgap_min_pt` | 2.0 | 保留配置项（当前版本未参与判定） |
| `block_gap_ratio` | 0.42 | 行距超过该比例×字号则另起块 |
| `title_ratio` | 1.35 | 标题字号相对正文的最小倍数 |
| `heading_ratio` | 1.12 | 标题候选字号相对正文的最小倍数 |
| `table_row_tol` | 0.6 | 保留配置项（当前版本未参与判定） |

## 5. 确定性与可复核性约定

- 所有排序使用显式键（页码、`order`、坐标、id），不依赖集合遍历顺序；不使用随机数、时间戳、网络或系统语言环境。
- JSON 以 `sort_keys=True, indent=1, ensure_ascii=False` 序列化并追加 LF；文件 UTF-8 无 BOM；同一输入重复运行输出逐字节一致。
- 不同后端因行 bbox 高度不同，`full_text` 的块边界可能相差一个换行；测试对 token 序列与结构化字段断言，而不是对 `full_text` 原文断言。
- `rpp_io.tokens` 与 `rpp_io.lcs_ratio` 仅用于自测评估（`demo` 与测试），不参与解析决策。
