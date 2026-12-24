---
name: slides-template
description: 学术演示模板与版式适配（slides-template）。当用户提供新的 PPT 模板（.pptx 或 JSON 版式描述）并要求把已有演示文稿、大纲或论文内容迁移到该模板，统一标题/正文/页脚/页码版式，消除文字溢出与图片拉伸，保持占位符可编辑继承并输出校验报告时使用；触发词：换模板、模板迁移、版式适配、统一幻灯片版式、pptx 模板套用、deck template migration、layout adaptation。
---

# Academic Presentation Template and Layout Adaptation（学术演示模板与版式适配）

把任意来源的学术内容（已有 `.pptx`、JSON slides、或 `.md`/`.txt`/`.pdf`/`.docx` 论文）适配到指定演示模板：版式按角色匹配，文字按字号阶梯与槽位确定性适配，图片保比缩放并按有效 PPI 标注风险，表格/图注/编号/证据/数字可追溯性逐项落盘，生成逐节/逐页来源覆盖报告，最后用独立分析器做 V01–V16 校验并给出真实可复算的“朴素基线 vs 适配结果”对比。

## 触发条件

- 用户给出新模板文件（`.pptx` 或模板 JSON）并要求把旧 deck / 大纲 / 论文迁移过去，或抱怨“换了模板后文字溢出、图片变形、页脚页码丢失”。
- 需要批量统一学术报告的版式：标题字号阶梯、要点行数控制、双栏/图页/表页/目录页/结束页映射、页脚与真实页码字段。
- 需要可审计的交付：版式是否沿用模板原版（sha256 级比对）、哪些文本被缩短或移入备注、图片是否低分辨率、引用数字是否能在材料中找到。
- 不适用：从零设计全新视觉风格、生成位图插画、或对成品做像素级 Office 渲染（无 LibreOffice 时只给确定性的 HTML 与矢量 `preview.pdf` 近似预览，并明确标注“非 Office 渲染”）。

## 工作流

1. **读取输入**：`run --case /input/case.json --out /app/output`。`case.json` 支持 `template_pptx`/`template`（.pptx 或 JSON）、`source_deck`/`slides`（.pptx / JSON / 内联数组）、`paper`（.md/.txt/.pdf/.docx）、`footer_text`、`constraints`、`output_contract`（对象、字段名列表，或 `fields`/`required` 别名均可）。先写一份 `status=partial` 的 `result.json`，保证中途失败也有最小交付；声明了但找不到的输入回退到内置默认并记入 `uncertainty.kind=input_missing`。输入解析容错：相对路径依次尝试 case 目录、`assets/`、`input/`、`/input/`，并支持大小写不敏感的同名文件回退；`source` 为字符串时按扩展名路由（`.pptx`/`.json` 作源 deck，其余作论文）。若 case 未显式声明 template/deck/paper，会按文件名规则在 case 目录与 `assets/`、`input/`、`inputs/`、`/input/` 自动发现（`template`/`templ`/`tpl`/`master`/`theme`/`layout` 类 `.pptx`/`.potx` 作模板；`deck`/`start`/`old`/`draft`/`origin`/`source`/`edit`/`adapt` 类 `.pptx` 作源 deck；`paper`/`manuscript`/`article`/`material`/`report`/`study`/`abstract`/`research` 类材料作论文，PDF/DOCX 优先；排除 task/readme/license/skill/submission/case/brief/rubric/instruction/guide/prompt/constraint/evaluation/checklist/environment/grader/manifest/requirements/changelog/notice 开头文件）并写入 `result.json#auto_discovered`；同目录 `task.md`/`TASK.md`/`brief.md`/`/input/task.md` 中的页数（`at most`/`no more than`/`exactly`/`keep the deck at N slides`/`trim ... to N slides`/`N-slide deck` 及中文 `不超过/恰好/固定 N 页` 等）、时长（含 `10-minute` 连字符写法）、受众（`Audience:`/`Audience =`/`Audience is`）、页脚（`none/off` 视为不设）与语言会解析为约束并在 `result.json#parsed_task_constraints` 回显，显式 case/constraints 字段优先；页数只认针对交付物的明确表述，描述源 deck/模板的 `has 6 slides`、`3-page excerpt`、`3 slide layouts`、`add up to N slides` 等不计入，避免误改页数预算；`output_contract` 还接受说明式字典（键名即字段列表，自动忽略 `description`/`notes`/`schema_version` 等元键）、`{field/name/key/id}` 列表、逗号/空格分隔字符串，并从顶层 `required_fields`/`output_fields`/`result_fields`/`output_contract_fields`/`result_contract`/`contract` 回退。读取已有 `.pptx` 源 deck 时跳过 `ftr`/`sldNum`/`dt`/`hdr` 占位符与页脚/页码/日期命名形状、忽略小于 24px 的小图标，识别命名 `Claim`/`Figure Caption`/`Table Cell` 形状，并把正文中的 `Fig. N`/`图 N` 图注段落在存在图片时从要点剥离后与图片配对。
2. **解析模板**：`.pptx`/`.potx` 解析主题字体（含 East Asian 字体）/配色与母版/版式占位符几何（`sysClr` 优先取 6 位 `lastClr` 再取 `val`，`bg1`/`tx1` 由 `lt1`/`dk1` 回填；版式占位符缺 xfrm 时按 `type/idx` 从母版几何回退并记 `geo_from_master`；保留模板 `[Content_Types].xml` 的 Default 声明并补齐 EMF/WMF/TIFF/WDP/ICO/WebP/BIN/MP4 及音频/视频等媒体类型，未知扩展名回退 `application/octet-stream`）；JSON 模板用内置生成器补全版式（`slide_size` 支持 `16:9`/`4:3` 字符串或 `{w,h}`，`theme` 支持 `major_ea`/`minor_ea`/`ea_font`）；缺省用内置 6 版式。版式在写出时逐字节保留（.pptx）或由同一函数生成（JSON），并记录 sha256；主题色经 WCAG 对比度检查生成 `color_plan`（低对比度强调色/次要色自动换成安全色并记 `adjusted`），主题字体生成 `font_plan`，CJK run 写入 `<a:ea>`（缺省 Microsoft YaHei）。
3. **规划版式**：按角色（title/outline/section/content/two-col/figure/table/summary/closing）用打分选版式；图页区域优先使用版式 `pic` 占位符几何，其次才用 `body` 占位符区域；缺占位符时回退到显式盒并记入 `placeholder_gaps`。既无 deck 也无 slides 但给了论文时按章节自动成稿：标题取论文标题/副标题，按 `slide_count`/`max_slides` 预算优先选关键词章节、结果类章节与图片引用，句子过长时拆续页，不足时补备份要点页；`slide_count < 6` 不生成目录页，含已知 `Fig. N` 引用的章节生成图页；引用未知图号/表号的句子不进入自动要点与备份页（整节只剩此类句子时把引用改写为 `the study`），避免自动成稿产生悬空引用。
4. **文本适配**：字号阶梯从大到小试排；到下限仍溢出则按分句边界截断（加 `…`，保留数字），要点块可整条移入演讲者备注；若 `max_slides` 还有空余页且某个要点页在最小字号下仍会被截断或移出备注，则把要点对半拆到续页（标题加 ` (cont.)`，记 `split_slides` 与 `slide_split_for_fit`）；图页只留一行 claim，其余进备注。
5. **图表适配**：图片 `contain` 保比、多图网格、有效 PPI 低于阈值打 `low_ppi` 标记、小图打 `small` 标记；表格逐格适配字号；图注统一 `标签 · 说明 (来源)` 并检测悬空引用。
6. **落盘交付**：`deck.pptx`（占位符继承 + 备注 + 真实页码字段）、`naive_deck.pptx`、`outline.json`、`layout_report.json`、`template_report.json`、`figure_report.json`、`evidence_map.json`、`source_coverage.json`、`material.txt`、`media/`、`render_record.json`、`preview.html`、`preview.pdf`、`naive_comparison.json`、`result.json`。材料支持文本、`.pdf`（流过滤链 `ASCII85Decode/A85`、`ASCIIHexDecode/AHx`、`FlateDecode/Fl`、`RunLengthDecode/RL`、`LZWDecode/LZW` 解码后按内容流 + ToUnicode CMap 启发式抽取，跳过含 `BT`/`Tj` 但可打印比例过低的二进制流防止误抽或卡死，文本回退 cp1252/latin-1；并抽取 DCT JPEG / 8-bit Flate RGB·Gray 图像与 `Fig. N`/`Figure N:`/`图 N：` 图注配对）与 `.docx`（`word/document.xml`）；纯文本/PDF 抽取文本先清洗（连字归一、跨行断词合并、去页码行）再启发式识别标题（常见章节名、编号标题、大写短行），识别到标题时生成标题/副标题与章节；无标题材料按段落生成合成章节（`sec-N`，`synthetic_sections=true`）；抽取到的邮箱、令牌与盘符路径脱敏为 `[email]`/`[token]`/`[path]`；抽取失败如实记 `material_unparsed` 且不写 `material.txt`。
7. **渲染记录**：有 `soffice`/`libreoffice` 则转 PDF 记 `office_pdf`；否则 `mode=preview_pdf`，同时给出 `preview.html` 与手写 PDF 1.4 矢量预览 `preview.pdf`（固定元数据日期、页底 “non-Office preview” 横幅与页码、CJK 用 STSong-Light CID 字体），`is_office_render=false` 并显著标注；V13 会核对 `preview.pdf` 的 sha256、横幅与页数。
8. **独立校验**：`verify --dir <输出目录>` 跑 V01–V16（包完整性、结构备注、模板继承（逐页继承占位符计数与独立重算值精确相等）、占位符覆盖、文本适配、图片不变形与 PPI、编号引用、批次一致性、证据映射（逐页证据 + 逐元素 locator/quote + `source_coverage.json` 汇总/单元与 `result.json` 一致性）、数字可追溯、主题字体/对比度（WCAG 大字号：≥18pt 或粗体 ≥14pt 用 3.0 阈值，其余 4.5）、隐私扫描、渲染诚实（`preview.pdf` sha256/横幅/页数）、输出契约、指标重算、朴素基线可重算）。有失败项则 `status` 降为 `partial` 并把失败项写进 `uncertainty`。

## 调用示例

```bash
# 演示：生成虚构样例（模板/源 deck/论文/图表）并端到端运行 + 自检
python scripts/slides_template.py demo --out /tmp/slides-demo

# 正式运行（Harbor 运行时）
python scripts/slides_template.py run --case /input/case.json --out /app/output

# 只校验已有输出
python scripts/slides_template.py verify --dir /app/output

# 查看模板/源 deck/案例摘要
python scripts/slides_template.py inspect --case /input/case.json --template template.pptx --deck old.pptx
```

`case.json` 最小示例：

```json
{"case_id": "demo-001", "template": "template.json", "source_deck": "deck.json",
 "paper": "paper.md", "footer_text": "Group Meeting 2026",
 "constraints": {"min_body": 12, "min_title": 24, "min_ppi": 120, "slide_count": 10},
 "output_contract": {"required_fields": ["case_id", "status", "deliverables", "metrics", "uncertainty"]}}
```

## 输出要点

- `result.json` 顶层保留原始 `case_id`、`status`（complete/partial/needs_input）、`metrics`、`material`、`render`、`font_plan`、`color_plan`、`deliverables`、`uncertainty`、`changes`、`limitations`、`verification`、`source_coverage`（以及自动发现/任务约束存在时的 `auto_discovered`、`parsed_task_constraints`），并映射 `output_contract.required_fields`（别名表含 `outline`、`slides`、`source_coverage`、`speaker_notes`/`notes`、`layout_report`、`template_report`、`figure_report`、`evidence_map`、`render_record`、`material`、`font_plan`、`color_plan`、`preview`、`deck_pptx`、`naive_comparison_file`、`naive_comparison_full`、`template_layouts` 等；未知字段再按子串模糊匹配 `coverage`/`evidence`/`preview`/`render`/`slides`/`template`/`font`/`color`/`verification` 等类别，仍无则置 null）。

`result.json` 节选（虚构演示样例，字段值仅作结构示例）：

```json
{"case_id": "demo-001", "status": "complete",
 "render": {"mode": "preview_pdf", "is_office_render": false, "html": "preview.html",
            "pdf": "preview.pdf", "pdf_office_render": false},
 "material": {"format": "text", "method": "decode:utf-8-sig", "chars": 1461, "sections": 8, "synthetic_sections": false},
 "color_plan": {"accent": "0F5C8C", "accent_contrast": 7.168, "adjusted": {"text": false, "muted": false, "accent": false}},
 "uncertainty": [{"kind": "render_non_office", "detail": "..."}],
 "verification": {"passed": 16, "failed": 0, "all_pass": true}}
```
- `template_report.json#inheritance` 与 `verification` 的 V03 独立比对版式 sha256；`figure_report.json` 记录每张图的放置盒、`aspect_error`、`ppi`、`low_ppi`、`small`。
- `source_coverage.json`：`unit_kind` 为 `paper_section` 或 `source_slide`，逐单元记录 `status`（covered/partial/uncovered/excluded）、关联 `slides` 与句子统计；`summary` 给出覆盖计数、比例与 `uncovered_units`/`partial_units`；未覆盖或部分覆盖时分别记 `uncertainty.kind=source_uncovered`/`source_partial`（不降级 `status`）。
- `naive_comparison.json` 用同一分析器测量“粗心版”（固定 28pt 标题、18pt 全量正文、图片拉伸、无占位符继承、页脚页码仅前 3 页、Calibri 字体）与适配版，所有差值可重算。
- 详细规则见 `references/rules.md`，输入输出字段与文件表见 `references/contract.md`。

## 限制

- 纯 Python 标准库、离线、确定性；文本适配用字符宽 em 启发式估算而非真实字体度量，最终换行请在 PowerPoint/WPS 中快速复核。
- 无 LibreOffice/soffice 时不宣称像素级 Office 渲染：`preview.html` 与 `preview.pdf` 是本技能生成的确定性版式近似（`preview.pdf` 为手写 PDF 1.4 矢量预览，页底带 “non-Office preview” 横幅），`render_record.json` 如实记录 `is_office_render=false`；`--renderer soffice` 才会尝试 Office 导出。
- `.pptx` 模板中既无版式 xfrm 又无母版 xfrm 的占位符，按模板几何回退到显式盒并在 `placeholder_gaps` 记录；纯空白版式（无任何占位符）全部走显式盒，V03 以 `template_placeholders=0` 放行、V04 核对缺口均已登记。
- 图片仅支持 PNG/JPEG/GIF，其他格式跳过并记入 `uncertainty`；不修改图片内容、不生成新图。
- 论文材料支持 .md/.txt/.pdf/.docx；PDF/DOCX 抽取为启发式（内容流 + ToUnicode，支持 ASCII85/ASCIIHex/Flate/RunLength/LZW 过滤链与 DCT/Flate 图像，二进制流按可打印比例过滤），扫描件、加密或纯图片 PDF 或仅含未支持过滤链的 PDF 会记 `material_unparsed`（`status=partial`、不写 `material.txt`，引用回退到源 deck 或 `source_deck#slide-N`）。
- 纯文本/PDF 标题识别、PDF 图像/图注配对与来源覆盖均为启发式：标题依赖常见章节名/编号/大写短行；PDF 仅抽取可解码的 DCT JPEG 或 8-bit Flate RGB/Gray 图像，图注需符合 `Fig./Figure/图` + 编号 + 分隔符形态；覆盖按句归一化后的字面包含判定，同义改写可能记为未覆盖；识别不到标题时回退合成章节。
- CJK 文本 run 写入 `<a:ea>`（模板 East Asian 字体，缺省 Microsoft YaHei）；`preview.pdf` 中 CJK 以 STSong-Light CID 字体绘制，字形度量与 PowerPoint 略有差异。
- 迁移由本技能生成的 `.pptx` 时可识别 `Claim / Figure Caption / Table Cell` 约定并还原主张、图注与表格；外部 PowerPoint 文本表格会被当作普通要点处理。

## Keywords

slides template migration, pptx layout adaptation, academic presentation, placeholder inheritance, text overflow fit, figure aspect ratio PPI, evidence traceability, deterministic OOXML, deterministic vector PDF preview, PDF/DOCX material extraction, PDF figure and caption extraction, source coverage report, auto discovery, task constraints, verification V01-V16
