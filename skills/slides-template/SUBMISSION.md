# slides-template 提交说明

> 本文件中的全部运行数字均来自 `python scripts/slides_template.py demo --out <tmp>` 在本地测试机上的真实运行；样例内容为**自造样例，不代表官方评分**。

## 好任务

- 对应赛题：`ppt-710fbc72` Academic Presentation Template and Layout Adaptation（学术演示模板与版式适配）。
- 痛点真实：学术报告换模板时，常见结果是标题被 32/28pt 硬编码后溢出、要点在 18pt 下溢出、图片被拉扁、页脚/页码只在前几页、字体被换成 Calibri、图表编号引用断链、证据找不到出处；这些都需要“换模板后仍可编辑、可验证”的确定性流水线，而不是再写一堆 PPT 文案。
- 任务边界清晰：输入 = 模板（`.pptx` 或 JSON 版式）+ 源内容（`.pptx`/JSON/内联 slides/`.md` 论文）+ 约束 + 输出契约；输出 = 可编辑 pptx + 版式/模板/图表/证据报告 + 渲染记录 + 朴素基线对比 + 独立校验。

## 好作品

- 结构：`SKILL.md`（YAML frontmatter + 触发条件/工作流/调用示例/限制/Keywords）、`references/rules.md`（版式匹配、字号阶梯与截断/移入备注规则、图片/表格/编号/证据/隐私规则）、`references/contract.md`（case 字段与 13 个输出文件契约）、`agents/openai.yaml`、`LICENSE.txt`、`GITHUB_URL.txt`。
- 纯 Python 标准库确定性实现（`scripts/`）：`st_core.py`（OOXML 解析、模板/源 deck 读取、版式打分）、`st_fit.py`（em 宽度、换行、字号阶梯、要点块截断/移入备注、contain 图片适配、对比度）、`st_build.py`（确定性 zip 写入、主题/母版/版式/幻灯片/备注/页码字段、HTML 回退预览、虚构 PNG 生成）、`st_plan.py`（规划、占位符继承与回退、朴素基线）、`st_check.py`（独立分析器 + V01–V16 校验）、`slides_template.py`（CLI：run/verify/inspect/demo/version）、`st_demo.py`（虚构样例资产：论文/源 deck/模板/两张合成 PNG）。
- 关键设计：
  - 模板 `.pptx` 的版式部件逐字节复制，`template_report.json#inheritance` 与 V03 用 sha256 二次比对；幻灯片以 `<p:ph>` 无 xfrm 继承版式几何。
  - 文本适配按字号阶梯从大到小试排，到下限仍溢出时按分句边界截断（保留数字、加 `…`），要点可整条移入演讲者备注，图页只保留一行 claim。
  - 图片 `contain` 保比 + 有效 PPI 检查（低于 `min_ppi` 如实标 `low_ppi`，不伪造、不替换原图）；表格逐格适配；图注统一 `标签 · 说明 (来源)` 并检测悬空引用。
  - 证据引用必须在材料全文中逐字出现，否则不写入 quote 并记 `unverified_quote`；outline 中“数字+单位”逐个回查材料，未命中列 `untraced`。
  - 渲染诚实：本机无 LibreOffice/soffice，只生成 `preview.html` 并记 `mode=html_fallback, is_office_render=false`，横幅写明“非 Office 渲染 · HTML fallback preview”。
  - 朴素基线：同一模板/内容生成“粗心版”（固定 28pt 标题、18pt 全量正文、图片拉伸、无占位符继承、页脚页码仅前 3 页、Calibri 字体），用同一个分析器测量，V16 重新计算校验。

## 好效果

虚构样例端到端运行（7 页：封面/目录/要点×2/图页/表页/总结；模板 `Lumen Academic 16:9 (fictional sample)`，源 deck JSON + 虚构论文 + 合成 PNG 960×540 与 520×300）：

- `status = complete`，V01–V16 全部通过（16/16），`deck.pptx` 34,607 字节，sha256 `5b5fd36e6aea21551faeafa23515f90c7c5aec532909baa59b983ed137de482f`。
- 适配版实测：继承占位符 22，文本溢出盒 0，低于字号下限 0，图片变形 0，低 PPI 图片 1（如实标记），小图 0，页脚缺失 0，页码缺失 0，备注缺失 0，字体不匹配 0，截断文本 1 处，移入备注 2 条；outline 中带单位数字 17 个全部在材料中命中（17/17）。
- 朴素基线实测（同一分析器）：继承占位符 0，溢出盒 2，变形图片 2，页脚缺失 4，备注缺失 7，字体不匹配 40，低 PPI 1，低于下限 0。
- 其他场景实测：`.pptx` 模板 + `.pptx` 源 deck 迁移（7 页，complete，16/16，继承占位符 22，数字 17/17，34,590 字节）；仅内联 2 页（complete，16/16）；仅论文自动成稿（5 页，complete，16/16，数字 8/8，预算删页 2 页记入 uncertainty）；缺图 + 失实引用 + 预算删页的边界例（16/16 通过但 `status=partial`，uncertainty 列出 `missing_figure` 与 `slide_dropped_by_budget`）。
