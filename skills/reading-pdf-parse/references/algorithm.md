# 算法参考 · 版面与结构识别规则

本文件说明 `scripts/` 中解析流水线每一步做什么、用到哪些阈值、为什么这样判定。阈值默认值定义在 `scripts/rpp_io.py` 的 `DEFAULT_CONFIG`，`assets/config.json` 是同一组数值的外部副本；`--config <json>` 可覆盖其中的数值键（未知键与非数值忽略，缺失键取默认值）。

## 0. 数据流与统一行结构

```
PDF → rpp_backends.extract_document → doc（schema rpp.extract.v1）
    → rpp_layout.layout_document    → layout（页眉页脚、脚注、沟槽排序、块）
    → rpp_struct.build_document     → parsed（schema rpp.parsed.v1）
    → rpp_compose.finalize          → result（schema rpp.result.v1）+ rpp_verify 自检
    → rpp_compose.overview / attach → 紧凑摘要 / 回填契约字段后重跑 verify_result
```

统一行记录：`{bbox: [x0, y0, x1, y1], text, size, font, bold, runs: [[x0, x1, text], ...], flags}`。坐标原点在页面左上角、单位 pt、y 向下增大；`runs` 保存同一行内各 span 的横向区间，供表格列锚点使用；行上可选 `scripts`：`[{kind: sup|sub, text, bbox}]`，由各后端对纵向偏移的小字号 run 识别。行 bbox 高度约定约为 `0.8×size + 0.2×size = size`（原生后端：顶边 = 基线 − 0.8×字号，底边 = 基线 + 0.2×字号）。

## 1. 抽取层（rpp_backends.py / rpp_native.py）

**输入校验顺序**（`extract_document`）：文件不存在 → `PDF not found: ...`；0 字节 → `PDF is empty (0 bytes): ...`；前 1024 字节不含 `%PDF-` → `not a PDF (missing %PDF- header): ...`。均为 `RppError`，CLI 捕获后打印 `{ok: false, error: ...}` 并返回 2。

**后端选择**（`--backend auto`）：`fitz`（已安装时）→ `pdfplumber`（已安装时）→ `poppler`（PATH 上有 `pdftotext` 时）→ `native`（内置）。任一端抛错记入 `backend_attempts` 并尝试下一个；错误信息含 `encrypted` 时立即上抛（`encrypted PDF: password required`）。全部尝试完取字符数最多者；某个后端字符数 > 0 即停止。`backend_attempts` 每项为 `后端: 结果` 字符串，例如仅一项 `fitz: ok`，或先出现 `pdfplumber: ModuleNotFoundError: ...` 再出现 `native: ok`。

- **fitz**：`page.get_text('dict')` 的 span 合并为行（bbox 取 span 并集，size 取最大 span 字号，bold 由字体名含 bold 或 flags 位 16 判断）；`page.find_tables()` 收集表格网格（`method: fitz.find_tables`）。调用被 `redirect_stdout` 包裹，PyMuPDF 的提示信息不会污染 CLI 的 JSON 输出。
- **pdfplumber**：`extract_words` 按 `top` 聚合为行（容差 `max(2.0, 0.35×size)`），行内按列间隙切分：间隙 > `max(2.5×size, 18.0)` 且不属于「公式段 + 右侧 (N) 标签」时切分为多个单元格行段（每段成为一条行记录，`runs` 为词）；`find_tables()` 收集后端表格（`confidence: high`）。
- **poppler**：解析 `pdftotext -bbox-layout -enc UTF-8` 的 XHTML，`<line>` → 行、`<word>` → run；字号估计为 `(max yMax − min yMin) × 0.8`；不提供表格与图片列表。
- **native**：纯标准库 PDF 解析器。读取 `startxref`/xref 表与 xref 流、间接对象与对象流；支持 `FlateDecode`、`ASCIIHexDecode` 流；字体支持简单字体（`/Widths`，缺省宽 500；`/Encoding /Differences`、cp1252/MacRoman 基编码）与 Type0/Identity-H（双字节 CID，优先 ToUnicode CMap 的 `bfchar`/`bfrange`）；对无 ToUnicode 但 `/Encoding` 名为 `UniGB-UCS2-H` 或含 `UTF16` 的 Type0 字体，按 UTF-16BE 直接解码字节（不计入 `garbled_chars`，样例 `ucs2_font.pdf`）；解释 `BT/ET/q/Q/cm/Tf/Tc/Tw/Tz/TL/Ts/Tm/Td/TD/T*/Tj/TJ` 以及单引号、双引号操作符的内容流，文本矩阵与 CTM 联合定位，按 `字宽/1000×字号` 推进；`Do` 操作符展开 Form XObject（`/Subtype /Form`）：递归收集嵌套 Form（收集深度 ≤ 3，解释深度 < 4）及其自带 `/Resources` 的字体与内容流，内部文本坐标 = Form `/Matrix` × 外层 CTM 叠加后解释（样例 `form_xobject.pdf`）；`re m l c v y f F f* S s B b h` 计入 drawings，页面资源中的图片 XObject 计入 image_count（不输出图片 bbox）。缺 ToUnicode 且非 UCS2 的 CID 字形输出 U+FFFD 并计入 `garbled_chars`；`/Encrypt` → `encrypted PDF: password required, cannot extract text offline`；不支持的滤镜或缺特性抛 `RppError` 并让 `auto` 回退。native 不做 `/Rotate` 旋转重排（`rotation` 记 0），也不产出表格网格。
- **上下标 `scripts`（四种后端）**：以行内最大 run 字号为 `base_size`，字号 `< 0.8×base_size`、文本 ≤ 16 字符且相对大字号 run 中位基线纵向偏移足够大的 run 记为 `sup`/`sub`：fitz 用 span 原点 `dy = origin_y − base_y`（`dy ≤ −0.18×base_size` 上标，`≥ 0.14×base_size` 下标）；native 用基线 `yb`（`−0.145×` / `+0.115×`）；pdfplumber、poppler 以同样规则取字号与纵向位置。`scripts` 附着在行记录上，结构层汇总到块 `scripts` 与公式 `superscripts`/`subscripts`。
- **行聚类与合并 `group_runs`（native）**：定位后的 run 按 `(yb, x0)` 排序；同一视觉行的聚类条件为 `|yb − row.yb_ref| ≤ max(1.2, 0.45×size)`（`size = max(row.max_size, r.size)`），`yb_ref` 跟踪最大字号 run 的基线（同字号取平均），因此上/下标小 run 会并入其宿主行而不另起一行。行内 run 按 x0 排序后合并为组：`−tol ≤ gap ≤ lim` 时并入（`tol = 0.55×size`，`lim = max(1.7×size, 16.0)`）；右侧为公式编号 `(N)`/`(N.M)` 且 `x0 ≥ 组右端 − 0.5` 时无条件并入；与组 x 区间重叠的较小 run（`gap < −tol` 且 `x1` 落在组内）并入并左扩；文本与坐标几乎相同的重复 run 去重。组内 run 间隙 `> 0.22×max(size)` 且前文不以空格结尾时插入一个空格。行 bbox 取各 run `[x0, yb − 0.8×size, x1, yb + 0.2×size]` 的并集；行字号取中位数，加粗按过半 run 判定。
- **公式标签合并 `_merge_eq_tags`**（fitz/pdfplumber/poppler）：若某行文本为独立标签 `(N)` 或 `(N.M)`，且与上一行同基线（`|Δcy| ≤ max(1.5, 0.4×size)`）并位于其右侧（`x0 ≥ 上一行 x1 − 0.5`），并入上一行。

**无文字层与 OCR**：每页 `char_count < 10` 记 `no_text_layer`。`--ocr auto` 仅对这些页尝试 OCR：引擎要求 PATH 上有 `tesseract`（优先 `pytesseract` + PIL，否则命令行 `tesseract <png> stdout --psm 6`），渲染优先 `pdftoppm -r 200 -png -singlefile`，其次 fitz `get_pixmap(dpi=200)`。OCR 行 `bbox: null`、`flags: ['ocr']`，页面标记 `ocr_text` 并计入正文。无引擎时不尝试，页面保持 `no_text_layer`，`warnings` 记录原因。

## 2. 版面层（rpp_layout.py）

**正文字号 `body_size`**：剔除页眉页脚后，按（字号，行文本长度）加权取累计权重过半处的字号；无字号信息时为 10.0。

**页眉/页脚 `detect_headers_footers`**：只看 bbox 顶边 ≤ `header_band×H`（0.085H）或底边 ≥ `(1 − footer_band)×H` 的边带行。比较键 = 规范化空白后转小写、连续数字折叠为 `#`。同一键在同一侧边带出现于 ≥ `repeat_min_pages`（默认 2，下限 2）页且文本 ≤ 140 字符 → `header` 或 `footer`（`basis` 记录出现页数）；否则匹配页码模式（纯数字、`- N -`、`Page N (of M)`、罗马数字）→ `page_number`。被标记行不进入正文，记录写入 `headers_footers`（`page, text, bbox, role, pages_seen, basis`）。

**脚注 `is_footnote_line`**：行底边 ≥ `(1 − 1.15×footer_band)×H`，且以下任一成立：以 † ‡ § ¶ ∗ ✉ 开头且长度 > 2；字号 ≤ 0.84×body_size 且长度 > 15。脚注行从正文排序中移除，生成 `hint: footnote` 的独立块（`role: footnote`），记入 `footnotes` 与 `blocks`，但不归属任何章节，也不参与标题、章节与 caption 判定。

**栏沟 `_find_gutters`**：内容边界 `lo/hi` 取全部行 x0 的 2% 分位与 x1 的 98% 分位，`W = hi − lo`。行数 < 6 或 `W ≤ 40` → 无沟槽。宽度 ≥ `hgap_ratio×W`（0.55W）的行视为通栏行，不参与统计。其余行以区间 `(x0, x1, 中心 y, 文本长度)` 表示，由 `_sub_gaps` 按 x0 排序扫描形成候选空隙 `(g0, g1, 左行数, 右行数)`；保留同时满足以下条件的候选：间隙 ≥ `max(col_gap_pt, col_gap_frac×W)`（默认 max(10pt, 0.02W)）；空隙中心在 `[lo + c_margin×W, hi − c_margin×W]`（首条 `c_margin = 0.22`）；左右各 ≥ 3 行；左右各至少 3 行文本长度 ≥ 24；同基线配对（右行中心与某个左行中心 `|Δcy| ≤ 2.0pt`）的右行数 `pairs` 若 `> 0.5×max(1, min(左行数, 右行数))` 且左右行文本长度中位数的较小者 `< 20`，则剔除（排除把表格列间空隙或对齐短行误判为栏沟）。

**1–3 栏**：合格候选中先取最宽者 `gutters[0]`。若页内参与统计的行数 ≥ 12，再分别在 `gutters[0]` 左侧子区间 `(lo, g0)` 与右侧子区间 `(g1, hi)` 的行集合上调用 `_sub_gaps`（子区间宽 > 40 且行数 ≥ 6，边界余量 `c_margin = 0.14`），把两子区间里最宽的合格空隙作为第二条栏沟；两条栏沟按位置排序即 3 栏，否则保持 2 栏（上限 `max_cols = 3`）。

**阅读顺序 `order_lines`**：无沟槽 → `_simple_order`：按 y0、x0 排序，同基线行（`|Δcy| ≤ 0.45×行高`，行高取两者较大者）并为一行后按 x0 读出；`reading_order_basis` 记 `method: simple_xy`、`columns: 1`。有沟槽时记 `method: column_gutter_xy`（1 条沟，2 栏）或 `multi_column_gutter_xy`（2 条沟，3 栏）、`columns` 与 `gutters`。`mids` 为各沟中心：自上而下扫描，遇到横向跨越任一沟的行（`x0 < g1 − 1` 且 `x1 > g0 + 1`）时先 flush 已累积的栏内带（带内行按中心 x 落入 `mids` 划分的栏，按栏 0→N 依次 `_simple_order`），再输出该通栏行；页尾 flush。跨栏标题/横幅保持自上而下，栏内对齐行式内容按栏读完而不按行交错。无几何信息（如 OCR 行 bbox 为 null）时记 `sequential_no_geometry` 并保持输入顺序。`reading_order_basis` 每页还记 `page` 与 `body_lines`。

**块合并 `layout_document`**：按排序后的行顺序累积成块，以下任一条件满足则另起新块：上一行或当前行属于「单元起始」（caption 起始模式，或长度 ≤ 100 且匹配 `^编号 / 罗马数字 + 空白 + 大写` 的标题模式；`_starts_unit`）；行距 `gap > max(1.5, block_gap_ratio×max(ps,ls))`（0.42×字号）；字号差 `> 0.13×max(ps,ls)`；当前行 x0 比上一行左移 > 6pt；当前行 x0 比上一行右移 > `0.95×max(ps,ls)`（首行缩进或栏间回绕）。块文本用 `join_lines` 连接：行尾 `-` 且前词长度 ≥ 3 且后行小写开头 → 去连字符合并（`dehyphenated`）；行尾 `-` 且后行小写开头（短词）→ 保留连字符紧贴（`tight`）；CJK 相邻 → 直接相连（`tight`）；其余单空格连接。块记录 `id: p{页}-b{页内序号}`、`page`、`order`（全篇递增）、`bbox`（行 bbox 并集）、`text`、`size`（行字号中位数）、`bold`（过半行加粗）、`flags`（行级 flags 与合并 flags 的并集）、`line_count`、`hint`、`role`（初始为 `footnote` 或 `unassigned`）。

## 3. 结构层（rpp_struct.py）

**表格**（两类来源，结果合并进 `tables`，按页码、y0、id 排序）：

1. 文本网格 `extract_text_tables`：先 `_row_rows` 把同基线行（`|Δcy| ≤ max(1.5, 0.35×max(size))`）合成合成行，其 runs 按 x0 排序，间距 `< max(0.9×size, 6.0)` 的 run 合并。对序列位置 i，`_try_table` 要求：首合成行有 2–10 个列锚点（run 的 x0 去重，容差 6pt）、run 数等于锚点数、最大列间隙 ≥ `max(10pt, 1.6×size)`；后续合成行锚点数与首行相同（逐个 `|Δx0| ≤ 7pt`）、与上一行距离 ≤ `max(4pt, 1.9×size)`；至少 2 行、非空单元 ≥ 4、平均单元长度 ≤ 28。若候选表 bbox 落在后端表格 bbox 内的面积比例 ≥ 0.4 则跳过（避免与后端子表重复）；否则消费这些行，生成 `tbl-p{页}-{序号}` 表（`method: text_grid_runs`、`confidence: medium`、`source: layout`、`block_ids` 记录来源块）并新增 `role: table` 的块（文本为 Markdown 表格），原行块只保留未被消费的行。
2. 后端网格 `merge_backend_tables`：逐单元规范化空白、去全空行、右补空串对齐列数；若某个行块 bbox 与表格 bbox 的重叠 ≥ 该块面积的 50%，则删除该行块并累加 `excluded_table_chars`（供字符覆盖率自检）。后端表 `method` 为 `fitz.find_tables` 或 `pdfplumber.find_tables`，`source: backend`。

表记录字段：`id`、`page`、`bbox`、`rows`、`n_rows`、`n_cols`、`label`、`caption`、`header_rows`、`method`、`confidence`、`source`、`block_ids`；在 `parsed.json` 中 `block_id` 为 `id` 把前缀 `tbl` 换成 `tab` 的块号。表注匹配：同页的 Table caption 中，与表 bbox 中心纵向距离 ≤ 240pt 的最近者；`caption_basis: nearest caption on same page`，同时把该 caption 的 `target` 置为 `{kind: table, id, basis}`。

**标题 `title`**：在第 1 页前 10 个 `unassigned` 块中取字号最大者（同字号取 `order` 最小者）。优先级：字号 ≥ `title_ratio`（1.35）× body_size → 选中（`title_basis` 形如 `largest font 1.60x body on page 1`）；否则字号 ≥ 1.15× body、为该页其余块最大字号且文本 ≤ 260 字符 → 选中（`largest page-1 font`）；若前 10 块都没有字号信息 → 取第一个块并追加 `title_basis` 不确定性。其余情况不设标题并记 `title_missing`（抽取文本 > 0 时）。选中标题后，同页 `order` 小于标题的 `unassigned` 块记为 `role: front`，文本按顺序列入 `metadata.front_matter`（如会议横幅、DOI 行），不参与作者/单位判定。

**前置内容**：标题之后、遇到第一个章节标题之前（`front_open`）：匹配 `Abstract/摘要` 的块进入摘要模式（同行剩余文本 ≥ 25 字符则该块整块为 abstract，否则该块作为 heading 并进入摘要模式；摘要模式下后续非标题块均为 abstract）；匹配 `Keywords/关键词:` 的块进入关键词模式（后续非标题、非 caption、非 equation 的块并入关键词）；其余块含单位关键词（universit/institut/department/laborator/college/school/academy/cent(er|re)/faculty 或 大学/学院/研究所/实验室/研究院/系 等）且 ≤ 280 字符 → `affiliation`，否则为 `authors`。输出时作者按逗号与 and 拆分、单位按分号拆分、关键词按分号（单个时再按逗号）拆分。

**章节与标题 `match_heading`**：候选块需 ≤ 120 字符、`line_count ≤ 3`、且不是 caption 或 equation。依次判定：编号 `^N(.N)*.? + 大写/汉字`（`level = 点数 + 1`，上限 4）或罗马数字（level 1）；标题文本（去空白、去尾部冒号与句点）查 `KNOWN_HEADINGS` 表（abstract/introduction/methods/results/discussion/conclusion/references/acknowledgments/keywords/appendix/back_matter 及中文别名），已知标题即使不编号也识别，`kind` 取表中类别；编号模式且整行 ≤ 100 字符、不以句号结尾、≤ 14 词 → `section`（`basis: numbered heading pattern`）；否则字号 ≥ `heading_ratio`（1.12）× body、不以 `.` 或 `;` 结尾、≤ 14 词 → 标题（字号 ≥ 1.28× body 为 level 1，否则 level 2）；否则加粗、≤ 10 词、≤ 80 字符、≤ 2 行、不以 `.` 或 `;` 结尾 → level 3（`bold short line`）。进入 `references` 类章节后（`in_refs`）：仅字号 ≥ heading_ratio × body 的块才允许另起普通新章节，防止参考文献里的编号条目被误判为标题。章节记录：`id: sec-NN`、`number`、`title`、`kind`、`level`（1–4）、`basis`、`parent`（栈式父子关系）、`heading_block`、`page`、`bbox`、`blocks`（块 id 列表）、`children`、`text`（块文本以 LF 连接）。

**图注与图**：`caption_info` 匹配 `Figure / Fig. / Table / Scheme / Chart / Extended Data Fig / Supplementary Table|Figure / 图 / 表` 加编号（可带字母后缀）；若编号后的剩余文本以 shows/lists/summarizes/presents/reports/gives/compares/displays/contains/is/are/was/were 开头，则不当作 caption（正文里引用图表的句子不算）。caption 块 `role: caption`，带 `caption` 与 `target`。`Table` 类归表注，其余归图注。图记录由 figure 类 caption 生成：在同页未用过的后端图片中按 `|Δ中心 y| + 0.25×|Δx0|` 找最近者，距离 ≤ 560 → `nearest image on same page`；若仅有 1 张图且仅 1 个图注 → `only image on page`；匹配成功 `source: caption+image` 并填 `bbox` 与 `image_index`，否则 `source: caption_only`、`bbox: null`、`basis: unmatched`。图记录字段：`id: fig-NN`、`label`、`caption`、`caption_block`、`page`、`bbox`、`image_index`、`source`、`basis`；对应 caption 的 `target` 置为 `{kind: figure, id, basis}`。

**公式**：`equation_info` 处理长度 3–170 字符、≤ 26 词的行。行尾为 `(N)` / `(N.M)` / `(Na)` 且（含 ≥ 1 个数学符号或含 `=`/`≈`/`≤`/`≥`）且 ≤ 22 词 → 带编号公式；无编号但含 ≥ 2 个数学符号、含等号/近似/不等号、≤ 16 词且不以句号结尾 → 无编号公式。数学符号集合 `MATH_CHARS` = 常用希腊字母（α–ω、Α–Ω 子集）与 `±×÷≤≥≠≈∞∑∏∫√∂∇→←↔°′″·−∈∀∃⊂⊆∪∩`。输出：`id: eq-NN`、`block_id`、`page`、`bbox`、`number`、`text`（去掉行尾编号后的表达式）、`raw`（整行原文）、`symbols`（去重排序的数学符号）、`superscripts`/`subscripts`（块 `scripts` 里的上/下标文本，均在 `raw` 中出现）、`section_id`。

**参考文献**：进入 `references` 类章节后，块 `role: reference` 并归属该章节。`parse_references` 先做行级分组 `_ref_groups`：行首匹配 `[n]`、`n.`/`n)` 或作者式行首（`作者, X.`）以及块首行开启新条目，其余行并入当前条目——支持一个块里多条被换行包裹的编号文献（`label` 取 `[n]` 或 `n.`）；单条目时若文本以 `[` 开头且含 ≥ 2 个 `[n]` 标记，回退 `split_reference_text` 按行内标记切分；无标记的作者-年份条目 `label: null`。每条字段：`index`、`label`、`text`、`year`（括号年份或独立 19xx/20xx）、`doi`（`10.xxxx/...`）、`authors`（年份前文本，缺年份时取首个句点前）、`title`（作者/年份之后到第一个「句点+空格+大写字母/数字或结尾」）、`venue`（其余部分去掉 doi/url/arxiv）、`url`、`arxiv`（`arXiv:xxxx.xxxxx` 或 `arxiv.org/abs/...`），并记录 `page`、`block_id`、`bbox`、`section_id`。验证要求非空 `label` 互不重复且 `index` 互不重复（无 label 的作者-年份条目合法）。

**块角色白名单**（`verify_parsed` 的 `reading_order` 检查）：`title`、`authors`、`affiliation`、`abstract`、`keywords`、`heading`、`body`、`caption`、`equation`、`reference`、`table`、`footnote`、`front`、`empty`。

**文档状态**：`extracted_chars == 0` → `failed`；否则有任何不确定性 → `partial`；否则 `success`。不确定性来源：后端 warnings（`backend_warning`）、无文字层页（`no_text_layer`，有 OCR 时注明引擎）、OCR 页（`ocr_text`）、乱码字符（`garbled_font`，列出含 garbled 标志的块 id）、缺标题（`title_missing`）、无字号推断标题（`title_basis`）、PDF 无页（`no_pages`）、有图片且 `0 < 字符数 < 40` 的页（`sparse_text_layer`，可能是部分扫描页）、`--max-pages` 截断（`truncated`，detail 记已读页数与总页数）。`full_text` 由块按 order 拼接，页边界插入 `[[page N]]` 标记。

**`reading.md` 渲染（`render_markdown`）**：`# 标题`、`> source:` 行、元数据表（Authors/Affiliations/DOI/Year/Venue/arXiv/Pages/Structure 计数）、`## Abstract` 与 `Keywords:`、`## Document outline`（按 `level` 缩进，列出编号/标题/页码/章节 id）；正文按页以 `<!-- page N -->` 分隔（HTML 注释，不占用 `#` 标题层级），heading 块输出带编号的 `##`/`###` 标题并附 `[id | heading]` 标签，table 块输出 Markdown 网格，equation 块放入代码围栏，其余块输出 `[id | role] 文本`；已在元数据表/摘要中展示的 title/authors/affiliation/abstract/keywords 前置块与 Abstract 标题不重复渲染。末尾 `## Extracted structure index` 汇总表格、图、公式与结构化参考文献（标签缺失时用 `index.`），随后 `## Uncertainties`。`finalize` 先生成 `reading_markdown` 再解析契约字段，使同名契约键可直接命中。

**表格 `numeric_cols`**：对每张表，取 `header_rows` 之后的数据行（无表头时为全部行），某列非空单元中过半匹配 `^[-+]?[0-9]+([.,][0-9]+)?%?$` 即列入 `numeric_cols`。

**跨页续接 `continued_to`/`continued_from`**：对每对相邻页 (p, p+1)，取第 p 页最后一个 `body` 块 A 与第 p+1 页第一个 `body` 块 C；若同属一个章节、A 的文本不以 `.` `!` `?` `:` `;` `。！？：；` 结尾且 C 以小写字母或 CJK 开头，则 A.`continued_to = C.id`、C.`continued_from = A.id`。`verify_parsed.cross_page_links` 校验互链对称且页码差恰为 1。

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

未进入配置文件的固定阈值：原生行聚类 `|Δyb| ≤ max(1.2, 0.45×size)`；原生行内合并 `−0.55×size ≤ gap ≤ max(1.7×size, 16.0)`；上下标 `size < 0.8×base_size` 且偏移 ≥ 0.145×（上）/0.115×（下）（native）或 0.18×/0.14×（fitz）；多栏第二沟需要页内 ≥ 12 行、子区间 ≥ 6 行且宽 > 40pt；`sparse_text_layer` 阈值 < 40 字符；标题候选只看首页前 10 个未分配块；`scripts` 文本 ≤ 16 字符。

## 5. 确定性与可复核性约定

- 所有排序使用显式键（页码、`order`、坐标、id），不依赖集合遍历顺序；不使用随机数、时间戳、网络或系统语言环境。
- JSON 以 `sort_keys=True, indent=1, ensure_ascii=False` 序列化并追加 LF；文件 UTF-8 无 BOM；同一输入重复运行输出逐字节一致。
- 不同后端因行 bbox 高度不同，`full_text` 的块边界可能相差一个换行；测试对 token 序列与结构化字段断言，而不是对 `full_text` 原文断言。
- `rpp_io.tokens` 与 `rpp_io.lcs_ratio` 仅用于自测评估（`demo` 与测试），不参与解析决策。

## 6. 问答（questions / answers）

- **问题发现**（`extract_questions` / `discover_questions`）：扫描 case 的 `questions`、`question_list`、`question_items`、`qa`、`qa_list`、`queries`、`asks`、`reading_questions`、`answer_questions`、`question_set`、`research_questions` 等键（含嵌套对象）；条目可为字符串、`{id, question}` 对象或 id→文本映射，id 依次取 `id`/`qid`/`question_id`/`key`/`name`/`label`/`code`，缺失时生成 `Q1..Qn`。`required_answers`/`required_answer_ids`/`must_answer` 标出必答 id（大小写不敏感匹配）；answers 类键名（`answers` 等）不会被误当作问题。
- **规则自动作答**（`auto_answer`）：先对象规则后元数据规则，命中即停；每条答案带 `method: rule:<名称>`、`evidence_class` 与逐字证据（`_block_evidence`：`page`、`block_id`、`bbox`、`quote`；必要时加 `locator`，如 `pages 1..2`、`metadata.year`）。
  - 对象规则：`page_count`（问题含多少页；证据取首页首块并标 `locator: pages 1..N`）、`section_count`/`section_list`（排除 table/figure/equation/reference 词）、`table_count`（排除 table of contents）、`figure_count`、`equation_count`、`reference_count`。
  - 元数据规则：通讯作者（文档未给时保持 open，不猜）、`first_author`、`author_count`、`affiliations`、`authors`（排除 conclude/argue 等动词与中文“认为/指出/结论/发现/观点”）、`abstract`（排除 keywords）、`keywords`（含计数变体）、`year`（排除 how many years、years of；`year_basis` 为 arXiv 标识时 `evidence_class: inferred`，`reason: year parsed from: ...`）、`doi`、`arxiv`、`venue`、`title`（排除 table/figure/section/journal 等词，放最后）。
- **未命中问题**（`build_answers`）：生成 `status: open` 条目（`answer: null`，`reason: no automatic rule matched; locate evidence and attach an answer or mark undetermined`）；`open_questions` 列出未解决 id；`finalize` 追加 `qa` change_log，在仍有 open 问题时把 `success` 降为 `partial`，并写入 `state_reason`（`partial extraction: open questions: ...`）与 `handoff`（`kind: open_question`）。
- **证据定位**（`locate_quote` / `locate_blocks`）：`locate --exact` 规范化空白后在块文本中找最短包含块（`block_id`、`page`、`bbox`、`quote`），块内找不到再退回 `full_text`（`locator: full_text`）；`--query` 将查询拆为小写词项（长度 ≥ 2）与 CJK 二元组，按覆盖率（3.0）、整句命中（+4.0，短块 +1.0）、全词命中（+1.5）、词频（每项每次 0.35，上限 3 次）与短块（≤ 300 字符 +0.3）打分，返回带 `matched_terms` 与摘录 `quote` 的块，默认 `top=5`。
- **答案合并与规范化**（`merge_answers` / `_norm_answer_entry` / `_norm_evidence_item`）：接受 `{id: answer}` 映射、答案对象列表或标量；`evidence_class` 别名归一（`quote`/`verbatim`/`exact`→`direct`，`indirect`/`derived`→`inferred`，`unknown`/`insufficient`/`unanswerable`/`none`→`undetermined`）；字符串证据视为逐字引文；证据条目保留 `page`/`block_id`/`bbox`/`quote`/`locator`；`undetermined` 清空 `answer` 并保留 `reason`；未给 `id` 时依次用对象 id 键、标签形态（如 `q3`）或题面文本匹配，否则 `A<n>`。
- **状态与自检**：`attach` 合并 `answers` 后刷新 answers 类契约字段别名（`question_answers`、`answer_list`、`qa_answers`、`answer_map`）、重算 `open_questions`，有缺口或 open 问题时把 `success` 降为 `partial`；全部解决且 `verification.ok` 为真、无缺口时把 `partial` 升回 `success`。`verify_answers`（`verify_result` 第 7 项，仅当 case 含问题或契约字段含 answers 别名时执行）逐条检查：`id` 非空且唯一；answered 的每条证据（`block_id` 必须存在；`page` 为 1..N 的整数且与块页码一致；`quote` 规范化后须为块文本或全文的子串；仅给 `locator` 时需同时给出有效 `page` 或 `block_id`）；`evidence_class` ∈ {None, direct, inferred} 且为 None 时必须写 `reason`；`undetermined` 不得带答案且必须有 `reason`；问题列表中的每个 id 都必须有对应条目；`status: success` 时不得有 open 或缺失问题。
