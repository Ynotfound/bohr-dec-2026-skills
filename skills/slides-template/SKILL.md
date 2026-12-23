---
name: slides-template
description: 学术演示模板与版式适配（slides-template）。当用户提供新的 PPT 模板（.pptx 或 JSON 版式描述）并要求把已有演示文稿、大纲或论文内容迁移到该模板，统一标题/正文/页脚/页码版式，消除文字溢出与图片拉伸，保持占位符可编辑继承并输出校验报告时使用；触发词：换模板、模板迁移、版式适配、统一幻灯片版式、pptx 模板套用、deck template migration、layout adaptation。
---

# Academic Presentation Template and Layout Adaptation（学术演示模板与版式适配）

把任意来源的学术内容（已有 `.pptx`、JSON slides、或 `.md` 论文）适配到指定演示模板：版式按角色匹配，文字按字号阶梯与槽位确定性适配，图片保比缩放并按有效 PPI 标注风险，表格/图注/编号/证据/数字可追溯性逐项落盘，最后用独立分析器做 V01–V16 校验并给出真实可复算的“朴素基线 vs 适配结果”对比。

## 触发条件

- 用户给出新模板文件（`.pptx` 或模板 JSON）并要求把旧 deck / 大纲 / 论文迁移过去，或抱怨“换了模板后文字溢出、图片变形、页脚页码丢失”。
- 需要批量统一学术报告的版式：标题字号阶梯、要点行数控制、双栏/图页/表页/目录页/结束页映射、页脚与真实页码字段。
- 需要可审计的交付：版式是否沿用模板原版（sha256 级比对）、哪些文本被缩短或移入备注、图片是否低分辨率、引用数字是否能在材料中找到。
- 不适用：从零设计全新视觉风格、生成位图插画、或对成品做像素级 Office 渲染（无 LibreOffice 时只给 HTML 回退预览）。

## 工作流

1. **读取输入**：`run --case /input/case.json --out /app/output`。`case.json` 支持 `template_pptx`/`template`（.pptx 或 JSON）、`source_deck`/`slides`（.pptx / JSON / 内联数组）、`paper`（.md）、`footer_text`、`constraints`、`output_contract`。先写一份 `status=partial` 的 `result.json`，保证中途失败也有最小交付。
2. **解析模板**：`.pptx` 解析主题字体/配色与母版/版式占位符几何；JSON 模板用内置生成器补全版式；缺省用内置 6 版式。版式在写出时逐字节保留（.pptx）或由同一函数生成（JSON），并记录 sha256。
3. **规划版式**：按角色（title/outline/section/content/two-col/figure/table/summary/closing）用打分选版式；缺占位符时回退到显式盒并记入 `placeholder_gaps`。
4. **文本适配**：字号阶梯从大到小试排；到下限仍溢出则按分句边界截断（加 `…`，保留数字），要点块可整条移入演讲者备注；图页只留一行 claim，其余进备注。
5. **图表适配**：图片 `contain` 保比、多图网格、有效 PPI 低于阈值打 `low_ppi` 标记、小图打 `small` 标记；表格逐格适配字号；图注统一 `标签 · 说明 (来源)` 并检测悬空引用。
6. **落盘交付**：`deck.pptx`（占位符继承 + 备注 + 真实页码字段）、`naive_deck.pptx`、`outline.json`、`layout_report.json`、`template_report.json`、`figure_report.json`、`evidence_map.json`、`material.txt`、`media/`、`render_record.json`、`preview.html`、`naive_comparison.json`、`result.json`。
7. **渲染记录**：有 `soffice`/`libreoffice` 则转 PDF 记 `office_pdf`；否则只给 HTML 回退预览并显著标注“非 Office 渲染”。
8. **独立校验**：`verify --dir <输出目录>` 跑 V01–V16（包完整性、结构备注、模板继承、占位符覆盖、文本适配、图片不变形与 PPI、编号引用、批次一致性、证据映射、数字可追溯、主题字体/对比度、隐私扫描、渲染诚实、输出契约、指标重算、朴素基线可重算）。有失败项则 `status` 降为 `partial` 并把失败项写进 `uncertainty`。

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

- `result.json` 顶层保留原始 `case_id`、`status`（complete/partial/needs_input）、`metrics`、`deliverables`、`uncertainty`、`changes`、`limitations`、`verification`，并映射 `output_contract.required_fields`。
- `template_report.json#inheritance` 与 `verification` 的 V03 独立比对版式 sha256；`figure_report.json` 记录每张图的放置盒、`aspect_error`、`ppi`、`low_ppi`、`small`。
- `naive_comparison.json` 用同一分析器测量“粗心版”（固定 28pt 标题、18pt 全量正文、图片拉伸、无占位符继承、页脚页码仅前 3 页、Calibri 字体）与适配版，所有差值可重算。
- 详细规则见 `references/rules.md`，输入输出字段与文件表见 `references/contract.md`。

## 限制

- 纯 Python 标准库、离线、确定性；文本适配用字符宽 em 启发式估算而非真实字体度量，最终换行请在 PowerPoint/WPS 中快速复核。
- 无 LibreOffice/soffice 时只生成 HTML 回退预览，不宣称像素级 Office 渲染；`render_record.json` 如实记录 `is_office_render=false`。
- `.pptx` 模板中既无版式 xfrm 又无母版 xfrm 的占位符，按模板几何回退到显式盒并在 `placeholder_gaps` 记录。
- 图片仅支持 PNG/JPEG/GIF，其他格式跳过并记入 `uncertainty`；不修改图片内容、不生成新图。
- 迁移由本技能生成的 `.pptx` 时可识别 `Claim / Figure Caption / Table Cell` 约定并还原主张、图注与表格；外部 PowerPoint 文本表格会被当作普通要点处理。

## Keywords

slides template migration, pptx layout adaptation, academic presentation, placeholder inheritance, text overflow fit, figure aspect ratio PPI, evidence traceability, deterministic OOXML, verification V01-V16
