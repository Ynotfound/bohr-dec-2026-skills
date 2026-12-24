# slides-template 提交说明

> 本文件中的全部运行数字均来自 `python scripts/slides_template.py demo --out <tmp>` 与同版本 CLI 在本地测试机上的真实运行；样例内容为**自造样例，不代表官方评分**。

## 好任务

- 对应赛题：`ppt-710fbc72` Academic Presentation Template and Layout Adaptation（学术演示模板与版式适配）。
- 痛点真实：学术报告换模板时，常见结果是标题被 32/28pt 硬编码后溢出、要点在 18pt 下溢出、图片被拉扁、页脚/页码只在前几页、字体被换成 Calibri、东亚文字丢字体、图表编号引用断链、证据找不到出处；这些都需要“换模板后仍可编辑、可验证”的确定性流水线，而不是再写一堆 PPT 文案。
- 任务边界清晰：输入 = 模板（`.pptx` 或 JSON 版式）+ 源内容（`.pptx`/JSON/内联 slides/`.md`/`.txt`/`.pdf`/`.docx` 论文或 `paper_text`）+ 约束（支持从 `task.md` 解析页数/受众/页脚）+ 输出契约；未显式声明输入时按文件名自动发现模板/源 deck/论文；输出 = 可编辑 pptx + 版式/模板/图表/证据/来源覆盖报告 + 确定性预览（HTML + 矢量 PDF）+ 朴素基线对比 + 独立校验。

## 好作品

- 结构：`SKILL.md`（YAML frontmatter + 触发条件/工作流/调用示例/输出要点/限制/Keywords）、`references/rules.md`（版式匹配、字号阶梯与截断/移入备注/拆续页规则、图片/表格/编号/证据/来源覆盖/自动发现与论文成稿/隐私/渲染规则）、`references/contract.md`（case 字段与输出文件契约、别名与异常降级）、`agents/openai.yaml`、`LICENSE.txt`、`GITHUB_URL.txt`。
- 纯 Python 标准库确定性实现（`scripts/`）：`st_core.py`（OOXML 解析、模板/源 deck 读取（含组合形状遍历）、版式打分、PDF/DOCX/文本材料抽取、文本清洗与标题识别、PDF 图像/图注配对、隐私脱敏、合成章节）、`st_fit.py`（em 宽度、换行、字号阶梯、要点块截断/移入备注、contain 图片适配、WCAG 对比度）、`st_build.py`（确定性 zip 写入、主题/母版/版式/幻灯片/备注/页码字段、`<a:ea>` 东亚字体、HTML 回退预览）、`st_render.py`（手写 PDF 1.4 确定性矢量预览：Helvetica + STSong-Light CID、PNG/JPEG 嵌入、非 Office 横幅）、`st_plan.py`（规划、论文自动成稿、占位符继承与回退、拆续页、朴素基线、字体/配色计划）、`st_check.py`（独立分析器 + V01–V16 校验）、`slides_template.py`（CLI：run/verify/inspect/demo/version）、`st_demo.py`（虚构样例资产）。
- 关键设计：
  - 模板 `.pptx` 的版式部件逐字节复制，`template_report.json#inheritance` 与 V03 用 sha256 二次比对，并逐页核对 `inherited_placeholders` 与独立分析器计数完全一致；空白版式走显式盒并登记 `placeholder_gaps`。
  - 文本适配按字号阶梯从大到小试排，到下限仍溢出时按分句边界截断（保留数字、加 `…`），要点可整条移入演讲者备注，图页只保留一行 claim；有 `max_slides` 余量时整页要点对半拆成 `(cont.)` 续页（`split_slides`），避免截断。
  - 图片 `contain` 保比 + 有效 PPI 检查（低于 `min_ppi` 如实标 `low_ppi`，不伪造、不替换原图）；表格逐格适配；图注统一 `标签 · 说明 (来源)` 并检测悬空引用。
  - 证据逐元素：`evidence_map.json` 每页有 slide 级证据与 `elements[]`（title/subtitle/claim/bullet/figure/table 各带 locator），能逐字在材料中找到的附 `quote` 与 `quote_verified=true`；材料可按 UTF-8→GB18030→UTF-16→Latin-1 解码，或从 `.pdf` 内容流/ToUnicode CMap（另抽 DCT JPEG / 8-bit Flate RGB·Gray 图像并与 `Fig. N`/`Figure N:` 图注配对）、`.docx` `w:t` 抽取；抽取文本先清洗连字/断词/页码行并启发式识别章节标题与论文标题/副标题（`headings_detected`），无标题时切合成章节（`synthetic_sections=true`）；邮箱、令牌、凭据赋值与盘符路径在抽取阶段脱敏；不可解析材料记 `material_unparsed`，缺文件记 `input_missing`，均降级为 `partial` 而非崩溃。
  - 论文自动成稿与来源覆盖：无 deck/slides 时 `deck_from_paper` 按章节与 `slide_count`/`max_slides` 预算打分选节，支持结果类章节加权、长章节拆 `(cont.)` 续页、备份要点页、`slide_count < 6` 不生成目录页、已知图号形成图页并沿用抽取图注；`source_coverage.json` 按章节（`paper_section`）或源 deck 页（`source_slide`）输出 covered/partial/uncovered/excluded 与句子统计，`result.json#source_coverage` 回显汇总，未覆盖/部分覆盖记 `source_uncovered`/`source_partial`（不降级），V09 重算校验计数与单元列表。
  - 输入自动发现与任务约束：case 未声明 template/deck/paper 时按文件名规则在 case 目录与 `assets/`、`input/`、`/input/` 发现（结果记 `auto_discovered`）；`task.md` 中的页数/时长/受众/页脚/语言解析后写入约束（`parsed_task_constraints`，显式字段优先；页数只认指向交付物的明确表述，描述源 deck/模板的 `has N slides`、`N-page excerpt`、`N slide layouts`、`add/remove up to N slides` 等不再误当页数预算，避免误截断）；`output_contract` 未知字段先查别名表再按子串模糊映射；LibreOffice 转换使用独立临时配置目录隔离，失败回退预览模式。
  - 稳健性增强：主题色解析 `sysClr` 优先 6 位 `lastClr` 并由 `lt1`/`dk1` 回填 `bg1`/`tx1`，对比度以模板背景为基准；`.pptx`/`.potx` 模板保留原 `[Content_Types].xml` Default 声明并补齐 EMF/WMF/TIFF/WDP/ICO/WebP/BIN/MP4，版式占位符缺 xfrm 时按母版几何回退，`subTitle`/`body`/`obj` 占位符类型写出时原样保留；PDF 支持 `ASCII85Decode`/`A85`、`ASCIIHexDecode`/`AHx`、`FlateDecode`/`Fl`、`RunLengthDecode`/`RL`、`LZWDecode`/`LZW` 层叠过滤链与 DCT/Flate 图像、`图 N：` 图注，跳过含 `BT`/`Tj` 的二进制流并按 cp1252 回退；源 deck 解析跳过 `ftr`/`sldNum`/`dt`/`hdr` 占位符、页脚/页码/日期命名形状与小于 24px 的小图标，并配对命名/段落图注；`output_contract` 接受说明式字典、对象列表与顶层字段回退，别名/模糊映射扩展；`task.md` 支持 `10-minute`、`no more than`/`exactly`/`N-slide deck`、中文页数、`Audience is` 与 `Footer: none`；图页优先取 `pic` 占位符几何；抽取文本会清洗非法 XML 控制字符与孤立代理项；本轮补充：任意未登记内容类型扩展名回退 `application/octet-stream` 并覆盖音频/视频类型，分析器判定 WCAG 大字号对比度（字号 ≥18pt 或粗体 ≥14pt 用 3.0，其余 4.5，16pt 粗体 claim 用强调色可通过 V11），论文自动成稿过滤/改写未知图号与表号引用（备份页改写为 `the study`）避免 `dangling_refs` 触发 V07。
  - 字体与配色：主题 East Asian 字体写入 `<a:ea>`（缺省 Microsoft YaHei），`font_plan` 记录；主题色按 WCAG 对比度检查（正文/次要 ≥ 4.5，强调 ≥ 3.0），不达标自动换安全色并在 `color_plan.adjusted` 标记、`declared` 保留原值。
  - 渲染诚实：本机无 LibreOffice/soffice，生成 `preview.html` 与逐字节可复现的 `preview.pdf`，记 `mode=preview_pdf, is_office_render=false`，横幅写明“非 Office 渲染 · HTML fallback preview”，PDF 每页底部带 `non-Office preview | slide i/N` 标注；V13 校验 sha256/横幅/页数，不允许把预览标成 Office 渲染。
  - 朴素基线：同一模板/内容生成“粗心版”（固定 28pt 标题、18pt 全量正文、图片拉伸、无占位符继承、页脚页码仅前 3 页、Calibri 字体），用同一个分析器测量，V16 重新计算校验。

## 好效果

虚构样例端到端运行（7 页：封面/目录/要点×2/图页/表页/总结；模板 `Lumen Academic 16:9 (fictional sample)`，源 deck JSON + 虚构论文 + 合成 PNG 960×540 与 520×300）；本轮稳健性增强不改变虚构 demo 的产物字节与实测指标（下列数字与 sha256 为当前版本重跑结果）：

- `status = complete`，V01–V16 全部通过（16/16），`deck.pptx` 34,735 字节，sha256 `251a6a8562973399e954035b5d17d6e313bd9cb7c0a204d6bc405ca66d6c1cde`；`preview.pdf` 30,335 字节（7 页，sha256 `0815db64868d2604edbb9afda48853a92945788d4de5abe16fc114b4d8dec274`），`preview.html` 32,591 字节；重复运行上述产物与各 JSON 报告均逐字节一致。
- 适配版实测：继承占位符 22，文本溢出盒 0，低于字号下限 0，图片变形 0，低 PPI 图片 1（如实标记），小图 0，页脚缺失 0，页码缺失 0，备注缺失 0，字体不匹配 0，截断文本 1 处，移入备注 2 条；outline 中带单位数字 17 个全部在材料中命中（17/17）；evidence 覆盖 7 页 34 个元素，其中 4 条 quote 逐字核验通过。
- 演示覆盖报告（同一次运行）：`source_coverage.json` 统计 7 个源 deck 页单元，6 covered / 1 partial / 0 uncovered，31 句全部进入幻灯片或备注（29 句上屏、31 句入备注，备注覆盖率 1.0），`uncertainty` 仅 `render_non_office`；输出文件新增 `source_coverage.json`，其余产物与 sha256 不变。
- 朴素基线实测（同一分析器）：继承占位符 0，溢出盒 2，变形图片 2，页脚缺失 4，备注缺失 7，字体不匹配 40，低 PPI 1，低于下限 0。
- 其他场景实测（同版本 CLI）：`.pptx` 模板 + `.pptx` 源 deck 迁移（7 页，complete，16/16，继承 22，数字 17/17，34,749 字节，覆盖 7/7）；仅内联 2 页（complete，16/16，继承 6，17,680 字节）；仅论文自动成稿（5 页，complete，16/16，继承 12，数字 7/7，25,410 字节，覆盖 8 单元：3 covered/1 partial/3 uncovered/1 excluded，uncertainty 含 `source_uncovered`）；PDF 论文标题识别 + Flate 图像 + `Fig. 1` 图注（6 页，complete，16/16，继承 17，1 张图，覆盖 4 单元：2 covered/1 partial/1 uncovered）；自动发现模板/源 deck/论文并解析 `task.md` 页数/受众/页脚（4 页，complete，16/16，继承 12，3 页预算删页，覆盖 `source_slide` 7 单元：4 covered/3 uncovered）；缺图 + 失实引用 + 预算删页的边界例（16/16 通过但 `status=partial`，uncertainty 列出 `missing_figure`、`unverified_quote`、`slide_dropped_by_budget`）。
- 回归测试：`tests/test_slides_template_skill.py` 共 50 个 unittest 用例全部通过（覆盖 demo、PDF/DOCX 材料、PDF 标题识别/Flate 图像/图注、文本清洗与标题识别、仅论文自动成稿与来源覆盖、自动发现与 `task.md` 约束、V09 覆盖篡改检测、空白版式、淡色主题调整、东亚字体、拆续页、CLI 缺 case、inspect 相对路径、V13 篡改检测、确定性重跑；并新增主题 `sysClr`/母版几何回退、ASCII85+Flate 流与图像抽取、二进制流防误抽/防卡死、XML 控制字符清洗、内容类型默认声明保留与自定义媒体、说明式契约/别名/顶层回退、`task.md` 中英文约束变体、`.potx` 与占位符类型往返、`pic` 占位符区域优先、源 deck 页脚跳过与图注配对、`task.md` 描述性页数不会误截断源 deck、16pt 粗体 claim 的大字号对比度、论文未知 `Table`/`Fig.` 引用过滤与备份页改写、音频视频与未知扩展名内容类型回退等用例）。
