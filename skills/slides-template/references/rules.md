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

- 得分并列时取模板中靠前的版式；全部得分 ≤0 记为 `fallback_used=true`，写入 `layout_report.json` 的 `placeholder_gaps`。
- 版式找不到所需占位符时，用模板几何回退：标题缺失 → `x=margin, y=0.35, w=W-2m, h=0.95`；正文缺失 → 标题下方到页脚上方的整块区域。回退几何同样写入 `placeholder_gaps` 且 `fallback=true`。
- 页脚/页码回退盒取模板中第一个 `ftr`/`sldNum` 占位符的几何；模板没有时使用 `y=H-0.42, h=0.3`、页脚 `w=0.6W`、页码 `w=1.0`（右对齐）。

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

估算口径（`st_fit.char_em`）：CJK 1.0em，大写 0.64，数字 0.56，空格与标点 0.28，`mwMW` 0.85，其余小写 0.52。这是启发式估算，不读取真实字体度量，因此 `limitations` 中提示在 PowerPoint/WPS 中复核换行。

## 3. 图片与表格

- 图片一律 `contain`：保持宽高比缩放进单元格（扣除 0.44in 图注条），`aspect_error ≤ 0.02` 视为不变形。
- 多图按网格排布：1 张整行；2–4 张按区域宽高比决定 1 或 2 列；≥5 张 3 列。
- 有效分辨率 `ppi = 像素宽 / 放置宽度(in)`；低于 `min_ppi`（默认 120）在 `figure_report.json` 标记 `low_ppi=true`，不伪造数据，不替换原图。
- 渲染高度低于 `min_figure_height`（默认 2.0in）标记 `small=true`。
- 表格逐格适配字号（下限 10），按行高上限 0.72in 排布；表格右侧或左侧有要点时，要点占 36% 宽，表格占余下宽度。
- 图注格式 `标签 · 说明 (来源)`；标签缺省按出现顺序补 `Fig. N`，表格补 `Table N`。正文中的 `Fig. N` / `Table N` / `图 N` / `表 N` 引用若找不到对应编号，记入 `figure_report.json#dangling_refs`。

## 4. 页脚、页码与模板继承

- 页码字段（`a:fld type="slidenum"`）在每一页输出：版式有 `sldNum` 占位符则继承（无 xfrm），否则用显式回退盒但仍是真实页码字段。
- 页脚输出在内容类页面（content/figure/table/summary/outline/two-col）：版式有 `ftr` 占位符则继承，否则显式回退盒。
- 模板为 `.pptx` 时，版式部件从模板逐字节复制，`template_report.json#inheritance` 比对每个版式的 sha256；模板为 `.json` 时由同一 `layout_xml` 生成并计算 sha256。`verify` 的 V03 会再次独立比对。
- 占位符继承只指“幻灯片形状写 `<p:ph>` 且不带 xfrm”，几何来自版式；分析器按 `idx`（非 0）或 `type` 查表解析。

## 5. 证据与数字可追溯

- `evidence_map.json` 每页至少一条证据：优先使用源 deck 提供的 locator/quote；缺失时用 paper 章节与标题/要点词重叠度自动匹配，并取该章节首句。
- quote 必须在 `material.txt`（去换行归一化后的材料全文）中逐字出现，否则不写入 quote 并记 `unverified_quote` 不确定性。
- `material.txt` 存在时，outline 文本（标题+要点+图注）中“数字+单位”逐个到材料里查找：命中记 `traced`，未命中记 `untraced` 列表；无材料时 `numbers.traced = null`。

## 6. 朴素基线（naive_deck.pptx）

同一模板、同一内容另生成一份“粗心版”用于对比：标题固定 28pt 不缩短、正文固定 18pt 全量、图片拉伸填满（`stretch`）、不使用占位符继承（全部显式文本框）、页脚与页码只放前 3 页、全部使用 Calibri 字体、无备注。两份文件由同一个 `st_check.analyze_pptx` 测量，指标写入 `naive_comparison.json`，V16 会重算校验。

## 7. 隐私与诚实性

- 所有输出路径使用相对文件名；报告只记录输入文件名与 sha256，不写绝对路径。
- 若系统没有 LibreOffice/soffice，`render_record.json` 记 `mode=html_fallback, is_office_render=false`，`preview.html` 顶部带“非 Office 渲染 · HTML fallback”横幅；不允许把 HTML 预览标成 Office 渲染。
- `verify` 共 16 项（V01–V16）：包完整性、结构/备注、模板版式继承、占位符覆盖、文本适配与下限、图片不变形与分辨率、编号交叉引用、批次一致性、证据映射、数字可追溯、主题字体/对比度、隐私扫描、渲染诚实、输出契约、指标重算一致、朴素基线可重算。任一不过时 `status` 降为 `partial` 并在 `uncertainty` 记录失败项。
