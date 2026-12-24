# slides-template 规则参考（版式适配与验证口径）

本文件是 `scripts/slides_template.py` 行为的文字说明，供人工复核与二次开发生成时对照。所有规则均为确定性算法，不依赖随机数或网络。

## 1. 角色与版式匹配

每页内容先归入一个角色（role），再在新模板的版式中按得分选一个（`st_core.choose_layout`）：

| 角色 | 含义 | 版式偏好 | 典型占位符 |
| --- | --- | --- | --- |
| title | 封面 | 居中标题版式（ctrTitle） | ctrTitle + subTitle |
| outline | 目录/大纲 | 单正文版式 | title + body |
| section | 章节过渡 | 仅标题版式 | title |
| content | 普通要点页 | 单正文版式 | title + body |
| two-col | 双栏要点页 | 双正文版式 | title + body×2 |
| figure | 图页 | 标题+图片或单正文版式 | title + pic（或 body 作图片区） |
| table | 表页 | 单正文版式 | title + body（或显式表格区） |
| summary | 总结页 | 单正文版式 | title + body |
| closing | 结束页 | 无正文/仅标题版式 | ctrTitle |

- 图页区域优先取版式 `pic` 占位符几何；没有 `pic` 时才退回 `body` 占位符区域，避免组合图片版式把图压进窄正文占位符。
- 得分并列时取模板中靠前的版式；全部得分 ≤0 记为 `fallback_used=true`，写入 `layout_report.json` 的 `placeholder_gaps`。
- 版式找不到所需占位符时，用模板几何回退：标题缺失 → `x=margin, y=0.35, w=W-2m, h=0.95`；正文缺失 → 标题下方到页脚上方的整块区域。回退几何同样写入 `placeholder_gaps` 且 `fallback=true`。
- 页脚/页码回退盒取模板中第一个 `ftr`/`sldNum` 占位符的几何；模板没有时使用 `y=H-0.42, h=0.3`、页脚 `w=0.6W`、页码 `w=1.0`（右对齐）。
- 纯空白版式（或某角色找不到任何可用占位符）时所有形状用显式盒：`placeholder_gaps` 逐项记录 `layout_fallback`/`title_placeholder_missing`/`body_placeholder_missing`/`footer_placeholder_missing`/`slidenum_placeholder_missing`（均 `fallback=true`），V04 核对缺口均已登记；V03 在模板占位符总数为 0 时允许 `inherited_placeholders=0`。

## 2. 文本适配（字号阶梯 + 槽位）

默认字号阶梯可用模板 `ladder` 与 case `constraints` 覆盖：

- title `[40,36,32,30,28,26,24]`（下限 `min_title`，默认 24）
- claim `[24,22,20,18,16]`（下限 `max(min_body,16)`）
- body `[24,22,20,18,16,14,12]`（下限 `min_body`，默认 12）
- caption `[14,12,10]`，table `[14,12,10]`（下限 10）

适配算法：
1. 在阶梯内从大到小选第一个能让文本在盒内放下的字号（固定行距 `line_spacing`，默认 1.18）。
2. 到达下限仍放不下时，按分句边界（`；;。，,、` 与后半段空格）生成截断候选，保留数字不切断，截断处加 `…`，完整文本写入该页备注与 `layout_report.json#shortened_texts`。
3. 要点块（bullets）统一字号；仍放不下时先按条截断，再从末尾整条移到演讲者备注（`moved_to_notes`）。
4. 图页只保留一行 `claim`，原要点整体移入备注。
5. claim 条高度 = 适配后文本高度 + 0.12in（上限 0.85in），下方画一条 0.03in 强调线；正文区从 claim 条下方开始。
6. 拆续页：`constraints.max_slides`（或 `slide_count`）还有空余页、角色为 content/outline/summary/two-col、至少 2 条要点且无图无表时，若整页要点在最小字号下会被截断或移入备注，则把要点对半拆成两页：前半保留原标题与 claim，续页标题加 ` (cont.)`、claim 为空、备注为空，两页正常走版式选择与字号适配；只有两半都能在最小字号下完整放下（不截断、不移出）才拆，记录 `split_slides` 与 `changes[kind=slide_split_for_fit]`。未触发时行为与单页完全一致。

估算口径（`st_fit.char_em`）：CJK 1.0em，大写 0.64，数字 0.56，空格与标点 0.28，`mwMW` 0.85，其余小写 0.52。这是启发式估算，不读取真实字体度量，因此 `limitations` 中提示在 PowerPoint/WPS 中复核换行。

## 3. 图片与表格

- 图片一律 `contain`：保持宽高比缩放进单元格（扣除 0.44in 图注条），`aspect_error ≤ 0.02` 视为不变形。
- 多图按网格排布：1 张整行；2–4 张按区域宽高比决定 1 或 2 列；≥5 张 3 列。
- 有效分辨率 `ppi = 像素宽 / 放置宽度(in)`；低于 `min_ppi`（默认 120）在 `figure_report.json` 标记 `low_ppi=true`，不伪造数据，不替换原图。
- 渲染高度低于 `min_figure_height`（默认 2.0in）标记 `small=true`。
- 表格逐格适配字号（下限 10），按行高上限 0.72in 排布；表格右侧或左侧有要点时，要点占 36% 宽，表格占余下宽度。
- 图注格式 `标签 · 说明 (来源)`；标签缺省按出现顺序补 `Fig. N`，表格补 `Table N`。正文中的 `Fig. N` / `Table N` / `图 N` / `表 N` 引用若找不到对应编号，记入 `figure_report.json#dangling_refs`；论文自动成稿不把引用未知图号/表号的句子放入要点或备份页，备份页中的此类引用改写为 `the study`，避免产生悬空引用。

## 4. 页脚、页码与模板继承

- 页码字段（`a:fld type="slidenum"`）在每一页输出：版式有 `sldNum` 占位符则继承（无 xfrm），否则用显式回退盒但仍是真实页码字段。
- 页脚输出在内容类页面（content/figure/table/summary/outline/two-col）：版式有 `ftr` 占位符则继承，否则显式回退盒。
- 模板为 `.pptx` 时，版式部件从模板逐字节复制，`template_report.json#inheritance` 比对每个版式的 sha256；模板为 `.json` 时由同一 `layout_xml` 生成并计算 sha256。`verify` 的 V03 会再次独立比对。
- 占位符继承只指“幻灯片形状写 `<p:ph>` 且不带 xfrm”，几何来自版式；分析器按 `idx`（非 0）或 `type` 查表解析。
- V03 除比对版式 sha256 外，还要求 `layout_report.json` 中每页 `inherited_placeholders` 与独立分析器重算的逐页继承计数完全相等（`exact_match=true`）；`inherited_refs` 列出每页继承的占位符（`title:0`、`body:1`、`ftr:0`、`sldNum:0` 等）。显式盒不计入继承数。
- 主题字体与配色：模板主题的 East Asian 字体写入 `<a:ea>`（缺省 Microsoft YaHei），`font_plan` 记录字体及 `*_safe` 标记；主题色解析兼容 `sysClr`（优先 6 位 `lastClr`，否则取 `val`），`bg1`/`tx1` 由 `lt1`/`dk1` 回填；对比度检查以模板背景色 `bg1` 为基准（正文/次要 ≥ 4.5，强调 ≥ 3.0），不达标的候选会被安全色替换并在 `color_plan.adjusted` 标记，`declared` 保留模板声明值。分析器判定对比度阈值按 WCAG 大字号规则：字号 ≥18pt 或粗体 ≥14pt 的文本适用 3.0，其余文本 4.5（因此 16pt 粗体 claim 配 ≥3.0 的强调色可通过 V11）。
- 模板包保真：`.pptx`/`.potx` 模板保留原 `[Content_Types].xml` 的 Default 声明，并为 EMF/WMF/TIFF/TIF/WDP/ICO/WebP/BIN/MP4 补默认内容类型，避免继承模板媒体后 V01 报缺失内容类型；版式占位符缺 xfrm 时按 `type`/`idx` 从母版占位符几何回退并记 `geo_from_master=true`；`subTitle`、`body`/`obj` 占位符类型在写出幻灯片时原样保留。媒体类型表另补音频/视频（wav/mp3/m4a/wma/avi/wmv/mov/mpeg 等），任何未登记的扩展名回退 `application/octet-stream`，继承任意模板媒体时 V01 都不会缺失内容类型。

## 5. 证据与数字可追溯

- 材料来源：`.md`/`.txt` 按 UTF-8→GB18030→UTF-16（需 BOM）→Latin-1 顺序解码，含 NUL 或大量控制字符的二进制内容判为不可解析；`.pdf` 支持流过滤链 `ASCII85Decode/A85`、`ASCIIHexDecode/AHx`、`FlateDecode/Fl`、`RunLengthDecode/RL`、`LZWDecode/LZW`（含层叠过滤链）解码，按 ToUnicode CMap（bfchar/bfrange）与 `Tj/TJ/'/"`、`Td/TD/T*/Tm` 定位抽取文本（CID 字体走 2 字节编码，多字节解码不成立时回退 cp1252/latin-1；含 `BT`/`Tj` 但可打印比例低于 85% 的二进制流按保护规则跳过，避免误抽或死循环），同时解析 `/Subtype /Image` 图像（DCTDecode 原始 JPEG 或 8-bit FlateDecode RGB/Gray，支持 PNG 行滤波还原）并按文档顺序与 `Fig. N`/`Figure N:`/`图 N：` 形态的图注配对（要求编号后有 `.`/`:`/`：`/`-` 分隔符，避免把正文 “Figure 1 shows…” 误当图注）；`.docx` 读取 `word/document.xml` 中的 `w:t` 段落。抽取文本中的非法 XML 1.0 控制字符/孤立代理项会先清洗。解析文本不足 40 字符视为 `material_unparsed`：不写 `material.txt`、`status=partial` 并记 `uncertainty.kind=material_unparsed`。
- 已有 `.pptx` 源 deck 读取：跳过 `ftr`/`sldNum`/`dt`/`hdr` 占位符与页脚/页码/日期命名的形状，忽略小于 24px 的小图标；命名 `Figure Caption` 形状支持 `Fig. N · 说明 (来源)` 拆出标签、说明与来源；正文中符合 `Fig. N`/`图 N` + 分隔符的图注段落在存在图片时从要点中剥离，并与未命名图注按顺序配对。
- 文本清洗与标题识别：抽取文本先归一化连字（`ﬁ`/`ﬂ` 等）、合并跨行断词（行尾连字符加换行）、折叠空白并丢弃纯页码行；纯文本/PDF 材料用启发式识别标题（Abstract/Introduction/Results/Conclusion/References 等常见章节名、`1.`/`2.1` 编号标题、短大写行），识别到至少两个标题时以前言第一行作标题、下一行作副标题并写入 `paper` 的 `title`/`subtitle`/`headings_detected=true`；否则回退 `ensure_paper_sections` 合成章节（`synthetic_sections=true`）。从材料抽取的邮箱、`ghp_`/`sk-` 令牌、`TOKEN`/`PASSWORD` 类环境变量赋值与盘符路径会脱敏为 `[email]`/`[token]`/`[redacted]`/`[path]`，`material.redacted` 标记是否改动。
- `material.txt` 是归一化后的材料全文；无二级标题时 `ensure_paper_sections` 生成合成章节锚点，`evidence_map.json#material.locator_scheme` 说明 `paper.md#<section-id>` 的含义（`material.format/method/chars/sections/synthetic_sections` 记录抽取方式）。
- `evidence_map.json` 每页至少一条 slide 级证据：优先使用源 deck 提供的 locator/quote；缺失时用 paper 章节与标题/要点词重叠度自动匹配，并取该章节首句。每页另有 `elements[]`（title/subtitle/claim/bullet/figure/table 逐元素），每个元素都有非空 locator，能逐字在材料中找到的文本附带 `quote` 与 `quote_verified=true`；V09 核对 slide 级证据齐全、逐元素 locator 非空、元素 quote 均在材料中。 同时核对 `source_coverage.json` 汇总由 `units[]` 重算一致、与 `result.json#source_coverage` 一致。
- quote 必须在 `material.txt`（去换行归一化后的材料全文）中逐字出现，否则不写入 quote 并记 `unverified_quote` 不确定性。
- `material.txt` 存在时，outline 文本（标题+要点+图注）中“数字+单位”逐个到材料里查找：命中记 `traced`，未命中记 `untraced` 列表；无材料时 `numbers.traced = null`。

### 5.1 来源覆盖（source_coverage.json）

- 论文材料分支 `unit_kind=paper_section`：以每个章节（含标题与正文）为单元，按句切分（`。！？` 或 `.?!` 后需空白，避免把 `21.4` 这类小数切开），将 outline/notes/图注中的规范化句子（去 `Fig. N` 前缀）与单元句子做 60 字符前缀字面匹配；章节标题匹配合并忽略类正则（References/Acknowledg/Funding/Conflict/Appendix）或正文为空时记 `excluded`；有句子全部出现在幻灯片或备注记 `covered`，部分出现在备注或与关联幻灯片标题匹配记 `partial`，否则 `uncovered`；无句子的章节仅在标题被关联幻灯片命中时 `covered`，否则有链接为 `partial`、无链接为 `uncovered`。
- 源 deck 分支 `unit_kind=source_slide`：以源 deck 每页文本为单元，通过 `source_index` 映射到输出页 evidence locator 与文本，统计覆盖/部分/未覆盖。
- `summary` 含 `units_total/covered/partial/uncovered/excluded/sentences_total/sentences_on_slides/sentences_in_notes/sentences_uncovered/sentence_coverage_ratio/note_coverage_ratio/uncovered_units/partial_units`；`result.json#source_coverage` 回显 `{file, unit_kind, summary}`；V09 重算计数并核对单元列表与 result 一致；存在未覆盖句子/单元时记 `uncertainty.kind=source_uncovered`，仅有部分覆盖时记 `source_partial`（只记录，不降级 `status`）。

## 6. 朴素基线（naive_deck.pptx）

同一模板、同一内容另生成一份“粗心版”用于对比：标题固定 28pt 不缩短、正文固定 18pt 全量、图片拉伸填满（`stretch`）、不使用占位符继承（全部显式文本框）、页脚与页码只放前 3 页、全部使用 Calibri 字体、无备注。两份文件由同一个 `st_check.analyze_pptx` 测量，指标写入 `naive_comparison.json`，V16 会重算校验。

## 7. 隐私与诚实性

- 所有输出路径使用相对文件名；报告只记录输入文件名与 sha256，不写绝对路径；材料抽取阶段对邮箱、令牌、凭据赋值与盘符路径脱敏后再写入 `material.txt`/`evidence_map.json`/`source_coverage.json`。
- `--renderer auto`/`soffice` 调用 LibreOffice 时使用独立临时用户配置目录（`st_lo_profile_<pid>`）隔离并发/全局配置，运行后清理；调用失败回退预览模式。
- 若系统没有 LibreOffice/soffice，`render_record.json` 记 `mode=preview_pdf, is_office_render=false`：`preview.html` 顶部带“非 Office 渲染 · HTML fallback”横幅；`preview.pdf` 为手写 PDF 1.4 矢量预览（每页底部 18pt 横幅 `non-Office preview | slide i/N | vector layout approximation...` 与 `page i/N`，CJK 使用 STSong-Light CID 字体而非 Office 字体嵌入，固定 Info 日期 `D:20260101000000Z` 保证逐字节可复现）。不允许把 HTML 预览或 `preview.pdf` 标成 Office 渲染；`pdf.office_render` 恒为 `false`，`office_render=true` 仅用于 soffice 实际导出的 `office_pdf`。
- V13 渲染诚实校验：`preview_pdf` 要求 `preview.pdf` 存在、sha256 与 `render_record.json` 一致、含 `non-Office preview` 横幅、`/Type /Page` 数量等于幻灯片数；`office_pdf` 要求 Office 导出 PDF 存在且 sha256 一致；`html_fallback` 不得带 pdf 记录。
- `verify` 共 16 项（V01–V16）：包完整性、结构/备注、模板版式继承、占位符覆盖、文本适配与下限、图片不变形与分辨率、编号交叉引用、批次一致性、证据映射（含 `source_coverage.json` 计数与单元校验）、数字可追溯、主题字体/对比度、隐私扫描、渲染诚实、输出契约、指标重算一致、朴素基线可重算。任一不过时 `status` 降为 `partial` 并在 `uncertainty` 记录失败项。

## 8. 自动发现、任务约束与论文自动成稿

- 未显式声明 template/deck/paper 时按文件名自动发现（规则见 `contract.md`），仅在该槽位未声明时触发并记入 `result.json#auto_discovered`；同目录 `task.md`/`TASK.md`/`brief.md`/`/input/task.md` 解析页数/时长/受众/页脚/语言为约束，显式字段优先，结果记 `result.json#parsed_task_constraints`。
- `deck_from_paper`：标题取论文标题/副标题；章节取 level>=2（过滤 References/Acknowledg/Funding/Conflict/Appendix），按 `slide_count`/`max_slides`（缺省 12）预算，评分 = 关键词章节 2 + 结果类词 1 + 有图 1；页数有余时把长章节按句对半拆续页（标题加 `(cont.)`），仍不足补 `Backup: source details (N)` 页；`slide_count < 6` 不生成目录页；含已知图号 `Fig. N` 引用的章节生成图页，未知图号引用句被过滤（全被过滤时把引用替换为 `the study`）。
- 输出契约字段映射：`output_contract` 接受 `{required_fields:[...]}` 及 `fields`/`required` 等别名、纯字段名列表、逗号/空格分隔字符串、`{field/name/key/id}` 列表或说明式字典（未出现在元键集合中的标识符键按声明顺序推断为字段；顶层 `required_fields`/`output_fields`/`result_fields`/`output_contract_fields`/`result_contract`/`contract` 可回退）；先按别名表（含 `main_result`/`primary_result`/`result_summary`→outline、`evidence`/`citations`/`sources`→evidence_map、`uncertainties`→uncertainty、`naive`→naive_comparison、`preview_pdf`、`render_record_file`、`evidence_map_file`、`source_coverage_file` 等）；未知字段按子串模糊匹配 `coverage`→`source_coverage`、`evidence`/`citation`/`quote`/`source_locator`→`evidence_map`、`preview`/`pdf`/`html`/`presentation`/`pptx`、`render`、`slides`/`outline`/`main`/`summary`、`template`、`font`/`color`/`palette`、`verification`、`notes`/`script` 等类别，仍无则置 null。
- `task.md` 约束解析补充：支持 `no more than`/`up to`/`not exceed`/`N-slide deck`/`deck of N slides`、中文 `不超过`/`恰好`/`固定`/`共 N 页`，分钟支持 `10-minute`/`10 mins`/`10 分钟`，受众支持 `Audience:` 与 `Audience is/will be`，`Footer: none/off/no/n/a` 不设置页脚。模板/源 deck/论文自动发现兼容 `.potx` 模板键与更多别名，并扩展论文排除词表（brief/rubric/instruction/guide/prompt/constraint/evaluation/checklist/environment/grader/manifest/requirements/changelog/notice）。页数只接受指向交付物的明确表述（exactly/fixed/deck of|with|should have N slides/keep|trim the deck (at|to) N slides/N-slide deck/中文 恰好/固定/共 N 页），描述源 deck 或模板的 `has N slides`、`N-page excerpt`、`N slide layouts`、`at most N slide layouts`、`add/remove up to N slides` 不再计入，并取消泛化的 `N-page` 与裸 `N slides` 匹配，避免把源材料页数误当输出页数预算。受众/页脚/语言也接受 `=` 分隔。
