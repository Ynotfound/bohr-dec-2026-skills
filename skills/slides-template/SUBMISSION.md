# slides-template 提交说明

> 本文件中的全部运行数字均来自 `python scripts/slides_template.py demo --out <tmp>` 与同版本 CLI 在本地测试机上的真实运行；样例内容为**自造样例，不代表官方评分**。

## 好任务

- 对应赛题：`ppt-710fbc72` Academic Presentation Template and Layout Adaptation（学术演示模板与版式适配）。
- 痛点真实：学术报告换模板时，常见结果是标题被 32/28pt 硬编码后溢出、要点在 18pt 下溢出、图片被拉扁、页脚/页码只在前几页、字体被换成 Calibri、东亚文字丢字体、图表编号引用断链、证据找不到出处；这些都需要“换模板后仍可编辑、可验证”的确定性流水线，而不是再写一堆 PPT 文案。
- 任务边界清晰：输入 = 模板（`.pptx` 或 JSON 版式）+ 源内容（`.pptx`/JSON/内联 slides/`.md`/`.txt`/`.pdf`/`.docx` 论文或 `paper_text`）+ 约束 + 输出契约；输出 = 可编辑 pptx + 版式/模板/图表/证据报告 + 确定性预览（HTML + 矢量 PDF）+ 朴素基线对比 + 独立校验。

## 好作品

- 结构：`SKILL.md`（YAML frontmatter + 触发条件/工作流/调用示例/输出要点/限制/Keywords）、`references/rules.md`（版式匹配、字号阶梯与截断/移入备注/拆续页规则、图片/表格/编号/证据/隐私/渲染规则）、`references/contract.md`（case 字段与输出文件契约、别名与异常降级）、`agents/openai.yaml`、`LICENSE.txt`、`GITHUB_URL.txt`。
- 纯 Python 标准库确定性实现（`scripts/`）：`st_core.py`（OOXML 解析、模板/源 deck 读取、版式打分、PDF/DOCX/文本材料抽取、合成章节）、`st_fit.py`（em 宽度、换行、字号阶梯、要点块截断/移入备注、contain 图片适配、WCAG 对比度）、`st_build.py`（确定性 zip 写入、主题/母版/版式/幻灯片/备注/页码字段、`<a:ea>` 东亚字体、HTML 回退预览）、`st_render.py`（手写 PDF 1.4 确定性矢量预览：Helvetica + STSong-Light CID、PNG/JPEG 嵌入、非 Office 横幅）、`st_plan.py`（规划、占位符继承与回退、拆续页、朴素基线、字体/配色计划）、`st_check.py`（独立分析器 + V01–V16 校验）、`slides_template.py`（CLI：run/verify/inspect/demo/version）、`st_demo.py`（虚构样例资产）。
- 关键设计：
  - 模板 `.pptx` 的版式部件逐字节复制，`template_report.json#inheritance` 与 V03 用 sha256 二次比对，并逐页核对 `inherited_placeholders` 与独立分析器计数完全一致；空白版式走显式盒并登记 `placeholder_gaps`。
  - 文本适配按字号阶梯从大到小试排，到下限仍溢出时按分句边界截断（保留数字、加 `…`），要点可整条移入演讲者备注，图页只保留一行 claim；有 `max_slides` 余量时整页要点对半拆成 `(cont.)` 续页（`split_slides`），避免截断。
  - 图片 `contain` 保比 + 有效 PPI 检查（低于 `min_ppi` 如实标 `low_ppi`，不伪造、不替换原图）；表格逐格适配；图注统一 `标签 · 说明 (来源)` 并检测悬空引用。
  - 证据逐元素：`evidence_map.json` 每页有 slide 级证据与 `elements[]`（title/subtitle/claim/bullet/figure/table 各带 locator），能逐字在材料中找到的附 `quote` 与 `quote_verified=true`；材料可按 UTF-8→GB18030→UTF-16→Latin-1 解码，或从 `.pdf` 内容流/ToUnicode CMap、`.docx` `w:t` 抽取；无二级标题自动切合成章节（`synthetic_sections=true`）；不可解析材料记 `material_unparsed`，缺文件记 `input_missing`，均降级为 `partial` 而非崩溃。
  - 字体与配色：主题 East Asian 字体写入 `<a:ea>`（缺省 Microsoft YaHei），`font_plan` 记录；主题色按 WCAG 对比度检查（正文/次要 ≥ 4.5，强调 ≥ 3.0），不达标自动换安全色并在 `color_plan.adjusted` 标记、`declared` 保留原值。
  - 渲染诚实：本机无 LibreOffice/soffice，生成 `preview.html` 与逐字节可复现的 `preview.pdf`，记 `mode=preview_pdf, is_office_render=false`，横幅写明“非 Office 渲染 · HTML fallback preview”，PDF 每页底部带 `non-Office preview | slide i/N` 标注；V13 校验 sha256/横幅/页数，不允许把预览标成 Office 渲染。
  - 朴素基线：同一模板/内容生成“粗心版”（固定 28pt 标题、18pt 全量正文、图片拉伸、无占位符继承、页脚页码仅前 3 页、Calibri 字体），用同一个分析器测量，V16 重新计算校验。

## 好效果

虚构样例端到端运行（7 页：封面/目录/要点×2/图页/表页/总结；模板 `Lumen Academic 16:9 (fictional sample)`，源 deck JSON + 虚构论文 + 合成 PNG 960×540 与 520×300）：

- `status = complete`，V01–V16 全部通过（16/16），`deck.pptx` 34,735 字节，sha256 `251a6a8562973399e954035b5d17d6e313bd9cb7c0a204d6bc405ca66d6c1cde`；`preview.pdf` 30,335 字节（7 页，sha256 `0815db64868d2604edbb9afda48853a92945788d4de5abe16fc114b4d8dec274`），`preview.html` 32,591 字节；重复运行上述产物与各 JSON 报告均逐字节一致。
- 适配版实测：继承占位符 22，文本溢出盒 0，低于字号下限 0，图片变形 0，低 PPI 图片 1（如实标记），小图 0，页脚缺失 0，页码缺失 0，备注缺失 0，字体不匹配 0，截断文本 1 处，移入备注 2 条；outline 中带单位数字 17 个全部在材料中命中（17/17）；evidence 覆盖 7 页 34 个元素，其中 4 条 quote 逐字核验通过。
- 朴素基线实测（同一分析器）：继承占位符 0，溢出盒 2，变形图片 2，页脚缺失 4，备注缺失 7，字体不匹配 40，低 PPI 1，低于下限 0。
- 其他场景实测（同版本 CLI）：`.pptx` 模板 + `.pptx` 源 deck 迁移（7 页，complete，16/16，继承 22，数字 17/17，34,797 字节）；仅内联 2 页（complete，16/16，继承 6，17,661 字节）；仅论文自动成稿（7 页，complete，16/16，继承 19，数字 10/10，30,425 字节）；缺图 + 失实引用 + 预算删页的边界例（16/16 通过但 `status=partial`，uncertainty 列出 `missing_figure`、`unverified_quote`、`slide_dropped_by_budget`）。
- 回归测试：`tests/test_slides_template_skill.py` 共 32 个 unittest 用例全部通过（覆盖 demo、PDF/DOCX 材料、空白版式、淡色主题调整、东亚字体、拆续页、CLI 缺 case、inspect 相对路径、V13 篡改检测、确定性重跑等）。
