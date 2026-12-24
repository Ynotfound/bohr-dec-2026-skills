# slides-paper — 提交说明

- slug: `slides-paper`
- challenge id: `ppt-c7b80f0d`
- 题目方向：论文转学术 PPT（组织页面，同时保留证据映射）

## 好任务

学术汇报不是“把论文贴到幻灯片上”：要在有限页数内重组“问题—空白—方法—证据—限制—结论”的主线，控制每页密度，保留原文数字与单位，区分示意图与实验数据，并为每一页留下可复核的原文出处。真实场景里还会遇到固定页数/听众要求、长标题、超长句、特殊字符、缺失章节、多作者、悬空图表引用、补充材料引用、起始模板保留、模板占位符缺口、不安全字体、PDF 文本层过弱以及没有渲染器可用的情况。`slides-paper` 把这些需求落成一个离线、确定性、可自检的 skill：输入 `case.json`（Markdown/LaTeX/文本/JSON/DOCX/PDF 论文或内联文本 + 可选模板/起始 `.pptx` + 约束 + `output_contract`）与 `task.md`，输出可编辑的 `deck.pptx`、页级大纲、证据映射与 Markdown 报告、版本记录、渲染记录、诚实预览与总结果 `result.json`，并且可以随时用 `verify --dir` 独立复核。

## 好作品

- **结构**：`SKILL.md` + `references/rules.md`（抽取/图表/页数约束/密度/模板保留/环境工具/渲染规则）+ `references/contract.md`（命令、字段、V01–V16、契约适配）+ `scripts/` 八个纯标准库脚本（`sp_extract.py` 解析索引、`sp_plan.py` 模板/约束/大纲与证据映射、`sp_pptx.py` 合成 OOXML 生成与 `.pptx` 基线读取、`sp_tpl.py` 模板保留写入、`sp_pdf.py` 内置版式 PDF 渲染与校验、`sp_tools.py` 环境工具发现/转换/栅格化/文本抽取、`sp_check.py` 预览/V01–V16/证据 Markdown/指标/朴素基线、`slides_paper.py` CLI）+ `assets/` 三个自造虚构样例 + `SUBMISSION.md` / `GITHUB_URL.txt` / `LICENSE.txt` / `agents/openai.yaml`。
- **OOXML 与模板保留**：纯 zip + XML 生成 16:9 演示；若提供起始 `.pptx`/`.potx`，优先走 `sp_tpl.py` 模板保留写入，保留母版、版式、主题、媒体、备注母版与未改动部件，克隆版式占位符 `p:ph` 属性，重建幻灯片/备注/关系/内容类型（把 `/ppt/presentation.xml` 规范化回 `presentation.main+xml`，避免 `.potx` 模板类型串入）并固定时间戳；保留失败或不可读时回退合成写入并如实记 `template_preserve_failed` / `template_pptx_fallback`。只给 `.pptx` 模板时从基线占位符派生模板槽位，不误报缺口。
- **证据可追溯**：每个 claim / 要点 / 证据条目都带 `para_id`、`span`、精确 `quote`；证据映射含 `audit` 计数，并额外输出 `evidence_map.md` 逐页出处报告与 `version_record.json` 哈希/版本记录；`verify --dir` 对任意输出目录重跑 V01–V16（含 pptx 包与关系解析、引文精确性、数字+单位回溯、示意图守卫、密度/预算/固定页数与标题规则、模板/主题一致性、隐私扫描、渲染诚实性、版本记录一致性）。
- **题面约束与输入稳健**：解析 `task.md`/case 中的固定/恰好目标页数、页数上限、minutes、听众与语言；固定页数用可回溯的议程/关键数值/讨论/备份页补足，仍不足时明确 `slide_count_target_shortfall` 与 `slide_count_satisfied=false`；支持字段别名与 `input`/`inputs`/`materials`/`files`/`assets` 嵌套输入桶（`paper_file`、`starting_deck`、`template_file`、`paper_content` 等）、内联 `paper_text`、自动发现论文与模板、`.pptx` 作为 `template` 字符串、PDF 文本工具回退、多作者/邮箱段落跳过、特殊字符与超长标题、稀疏论文空值保护；`task.md` 的中文/英文语言说法（`用中文汇报`、`in English`）与“面向…听众”也会规范化为 `zh`/`en` 并记来源 `task_md`。要点优先保留完整子句/整句（跳过续接词片段、半截片段与已在本页 claim 出现的子句；不足时按角色从同章节/摘要+引言上下文补足原句——problem/gap 页排除结果/方法腔句子与回指句，limitations 页偏向局限/未来工作句）；截断/压缩文本始终带 `…` 并剥离尾部悬挂虚词，结论/备份要点不以 `…` 开头；gap 角色线索扩充并降低回指元话语得分，作者行 `姓名 - 期刊` 只保留姓名。DOCX 直接解析 `word/document.xml`；PDF 文本层支持十六进制字符串、`'`/`"` 操作符与 ToUnicode CMap，并在 `text_quality` 偏低时与环境 pdf-text 工具比较取优；`result.json` 的每页含 `notes`/`notes_parts` 全文，`evidence_map` 含逐页 `pages[]`。备注追加下一页预告。
- **环境工具发现与诚实降级**：从 `resources.yaml` 与 PATH 发现 `office-renderer`/LibreOffice/`pdftoppm`/`pdftotext` 等；有 office renderer 时转换真实 `.pptx` 为 `preview.pdf`（`office_pdf`、`is_office_render=true`）；否则用内置纯标准库版式 PDF 渲染器生成 `preview.pdf`（`builtin_pdf`、`is_office_render=false`，明确声明不是 Microsoft Office 渲染），必要时写标注非 Office 渲染的 `preview.html`；`none` 不声称预览。缺角色不建页、缺占位符记 gap 并 `partial`、不安全字体标 `high`、示意图只作方法示意并披露、悬空/补充引用不入证据。
- **契约适配**：保留输入 `case_id` 与 `output_contract`（别名 `contract`/`output_spec`）附加键；支持 `required_fields`/`required`/`must_include`/`required_outputs`/`required_keys`、`fields` 列表或默认值字典、`files`/`required_files`/`artifacts`/`deliverables`/`output_files`/`file_outputs`/`attachments` 类键；支持嵌套 `result`/`output`/`schema` 容器且容器键本身不复制进 result；别名含 `outline`/`slides_outline`→`slide_outline`、`evidence`/`audit`→`evidence_map`、`compare`/`naive`→`naive_comparison`、`versions`→`version_record` 等；未识别字段置 `null` 并记 `contract_field_unmapped`，缺失文件记 `contract_file_missing`，不编造内容；`needs_input` 失败结果同样应用契约并写出 `output_contract_report`。

## 好效果

以下数字全部来自随附自造虚构样例（`assets/sample_paper.md` 等）的实际自测运行，**自造样例，不代表官方评分**。

- **单元测试**：`tests/test_slides_paper_skill.py` 37 个用例全部通过（0 fail / 0 error），覆盖正常流程、pptx zip/XML/关系校验、字节级确定性、证据 span 与引文、示意图守卫、密度/预算/备注、页数截断（`max_slides=6`）、`task.md` 固定 8 页与固定 12 页（含议程/备份页与 `constraint_sources=task_md`）、坏输入（缺 case/paper、空论文、非法 JSON、二进制）与模板缺失回退、LaTeX/纯文本/JSON/中文论文、多作者/邮箱跳过/特殊字符/超长标题、模板缺口+不安全字体、`.pptx` 基线适配与模板保留（主题字节保持一致）、模板写入失败回退、内联论文与自动发现、内置 PDF 预览/HTML 兜底/none 三种模式、伪装 office renderer 环境发现、`output_contract` 别名/默认字段/要求文件、跨 cwd CLI、空节/无效模板 JSON 退化输入、输出隐私扫描与 CLI 子命令、篡改检测（破坏 pptx → V01 fail；篡改引文 → V05 fail；篡改 version_record 哈希 → V15 fail）、`task.md` 中文语言/听众/分钟解析与 `needs_input` 时契约报告、输入别名与嵌套契约容器、`analysis.json` 章节非空、要点不取续接片段、下一页预告备注、gap 角色不回指/作者前缀裁剪、要点边界（不以省略号开头/trimmed 必有省略号/无尾部悬挂虚词/不重复 claim/问题页无结果腔句）、`result.json` 备注与证据映射逐页对齐、PDF 十六进制+ToUnicode CMap 抽取与 `text_quality`、DOCX 抽取、`.potx` 内容类型规范化、安全字体与资源命令键扩展。
- **样例演示（10 分钟，预算 10 页）**：`status=complete`，10 页，V01–V16 全部 pass（16/16）；`deck.pptx` 42,202 字节、10 页幻灯片 + 10 页备注，字号估算无溢出；`mainline` 六角色全覆盖；`evidence_map.md` 5,589 字节、`version_record.json` 2,598 字节；指标：`evidence_refs=10`、`quotes_linked=27`、数字可追溯 39/39（`trace_rate=1.0`）、`density_violations=0`、`notes_missing=0`、`notes_duplicate=0`、备注总长 4,609 字符、`schematic_misuse=0`；`uncertainty` 4 条（内置 PDF 预览、Office 转换不可用、示意图披露、补充引用）；`changes` 3 类（长标题缩短、要点压缩、主张压缩）。
- **预览诚实性**：测试环境无 LibreOffice/office renderer，`render_record.mode=builtin_pdf`、`is_office_render=false`、`office_available=false`，生成 20,214 字节的版式级 `preview.pdf` 并声明“不是 Microsoft Office 渲染”；若环境提供 office renderer（测试用伪 renderer 验证）则 `mode=office_pdf`、`is_office_render=true` 且 V14 校验 PDF 页数一致；强制 `html` 时生成带非 Office 横幅的 `preview.html`。
- **对照朴素基线（同一分析器）**：朴素段落搬运基线 9 页、`density_violations=14`、`notes_duplicate=9`、`evidence_refs=0`、`quotes_linked=0`、`trace_rate=0.0`，对比本方法 0 / 0 / 10 / 27 / 1.0。
- **边界样例**：固定 8 页任务 → 恰好 8 页、`slide_count_satisfied=true`、来源 `task_md`；固定 12 页任务（完整样例论文）→ 恰好 12 页；稀疏论文缺角色 → 不崩溃、`partial` 且记录 `mainline_gaps`；越界约束 `max_slides=6` → 页数 ≤ 6、记录 `dropped_pages` 与 `slide_budget_truncation` 且自检仍通过；模板缺 footer 占位符 + Comic Sans MS → `partial`、`font_substitution_risk=high` 且 V11/V12 仍一致；损坏的 `.pptx` 基线 → `template_pptx_fallback` 后正常产出；起始 `.pptx` 模板 → `template_mode=preserved`、主题/版式部件保留；中文自造论文 → `language=zh`、自检通过；`task.md` 写“请用中文汇报，听众：本科生，时长 6 分钟，固定为 8 页” → 英文论文也产出中文备注的 8 页 `zh` 大纲，`minutes=6.0`、听众含“本科”、来源均为 `task_md`。

复现：`python3 -B /skills/weekly-skill/scripts/slides_paper.py demo --out /tmp/slides-demo`；或在仓库根运行 `python3 -B -X utf8 -m unittest discover -s tests -p test_slides_paper_skill.py -v`（按仓库布局）。

## 已知限制

- 主线/主张/要点为确定性抽取式启发式，不是语义证明；压缩只删除子句并以 `…` 标注；固定页数不足时不会伪造实验内容。
- 不抽取或嵌入论文图片与字体；版式溢出是字号估算，最终排版需在 Office 中复核。
- 内置 PDF 预览是版式级文本/区块渲染，不是 Microsoft Office 像素级还原；PNG 栅格化依赖环境工具。
- PDF 文本层支持 `(...)`/`<hex>` 字符串、`Tj/'/"`、`[]TJ` 与 ToUnicode CMap，复杂公式/多栏版式仍可能不准确，可回退环境 pdf-text 工具；加密、扫描或纯图片 PDF 返回 `needs_input`。DOCX 只抽取段落与标题层级，不解析表格与图片。
