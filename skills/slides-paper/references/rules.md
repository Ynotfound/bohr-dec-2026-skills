# 规则与边界（slides-paper）

本文件描述脚本实际执行的确定性规则。全部为可复算的启发式，不调用外部模型或网络，不补造论文未写的事实。

## 1. 输入读取与解析

- `case.json` 字段见 `contract.md`。`paper` 路径解析顺序：相对 case 所在目录 → cwd → 绝对路径；缺失 `paper` 时自动发现 case 目录中唯一合理的 `.md/.txt/.tex/.pdf/.docx/.json`（排除输出名、`case.json`、`task.md`、`template.json`，优先 paper/manuscript/source 命名）并记 `paper_auto_discovered`；也支持内联 `paper_text`（记 `paper_inline_text_used`）。起始模板同理可自动发现唯一 `.pptx/.potx`。字段别名：论文 `paper`/`paper_path`/`paper_file`/`paper_pdf`/`manuscript`/`pdf`/`article`/`source`，内联 `paper_text`/`paper_markdown`/`paper_content`/`paper_inline`/`paper_md`/`manuscript_text`，模板 `template`/`template_path`/`template_json`/`template_file`/`template_spec`，起始 `.pptx` 用 `template_pptx`/`pptx_template`/`starting_deck`/`starting_slides`/`starter_pptx`/`starter_deck`/`base_pptx`/`template_deck`/`deck_template`，任务文本 `task_md`/`task_text`/`task`/`task_description`/`instructions`/`brief`；这些字段可放在 case 顶层或 `input`/`inputs`/`case_input`/`materials`/`files`/`assets` 子对象中（顶层优先）。
- `load_paper_source` 处理顺序：空文件 → `paper_empty`；`%PDF-` 或 `.pdf` → 纯标准库 FlateDecode 文本流抽取（`parse_mode=pdf_naive`），支持 `(...)` 与 `<hex>` 字符串、`[]TJ` 数组、`Tj/'/"` 文本操作符与 `T*/ET/Td/TD/Tm` 布局换行，并解析 ToUnicode CMap（`beginbfchar`/`beginbfrange`）解码 CID 十六进制文本；遇 `/Encrypt` → `pdf_encrypted`，可读文本不足 80 字符 → `pdf_text_unavailable`，`text_quality` 过低（< 0.4）→ `pdf_naive_weak`；`.docx` → 纯标准库读取 zip 内 `word/document.xml`，把 Title/Heading N 样式转为 Markdown 标题、解码 XML 实体并输出段落（`parse_mode=docx_markdown`），损坏给 `docx_unreadable`；前 4KB 含 NUL 的非 PDF/DOCX → `binary_input`；`.json` 取 `text/paper/content/body/full_text` 字段，失败给 `paper_json_invalid` / `paper_json_no_text`；其余按 UTF-8（含 BOM）→ UTF-16（BOM）→ GB18030 → latin-1 解码。
- PDF 回退与比较：当朴素 PDF 抽取失败、无文本层或 `text_quality` 过低时，`discover_environment` 从环境 `resources.yaml` 与 PATH 发现 `pdf-text-tool`/`pdftotext`（命令键识别 `command/cmd/usage/entry/bin/path/script/run/invocation/invoke/call/cli/program/binary/location/exec/exe` 等）并尝试抽取，成功记 `parse_mode=pdf_tool` 与 `pdf_text_tool_used`；即使朴素抽取成功，只要 `text_quality < 0.65` 且工具文本质量高出 0.05 以上也改用工具文本并记 `pdf_text_tool_used`；仍失败才 `needs_input`。
- 归一化：`\r\n`→`\n`、不间断/窄空格→普通空格、Unicode 减号与短横→`-`。所有 `span`/`quote` 均指向归一化文本，并写出 `paper_normalized.txt` 供 `verify --dir` 复算。
- 解析模式：`markdown` / `latex` / `text` / `json` / `docx_markdown` / `pdf_naive` / `pdf_tool`。
- 作者识别：标题块后最多扫描 3 个非空段落，跳过标题/邮箱/摘要/关键词类段落，接受机构关键词、拉丁多作者列表或中文顿号/逗号多姓名列表，保存 `authors`/`authors_span`/`authors_quote`；若作者行形如 `A. Example, B. Sample - Journal ...` 且破折号/连字符/竖线前的前缀与拉丁或中文姓名列表匹配，只保留姓名本身为 `authors`/`span`/`quote`，不把期刊与卷页混入；无法确认则保持 `null`，不猜测。

## 2. 主线提取（问题 → 空白 → 方法 → 证据 → 限制 → 结论）

- 章节识别：Markdown 标题、LaTeX `\section{}`、编号标题、中英文常见节名（摘要/引言/前言/背景/方法/材料与方法/结果/讨论/局限/结论/参考文献/致谢 等）。
- 句子切分保留偏移；`Fig.`、`et al.`、`e.g.`、`vs.` 等缩写不切句；中文按 `。！？` 切句。
- 六个角色按中英文线索词 + 章节加权打分，选取最高分且未被占用的句子；`evidence` 偏好带图表引用或数字的句子，按 `(key, panel)` 去重并按原文顺序排页。
- `gap` 线索覆盖 `remains poorly understood`、`unknown`、`unclear`、`open question`、`whether`、`lack`、`no consensus` 等；以指代词开头的回指句（`This gap hinders ...`、`上述空白 ...`）在同分时被扣分，避免选中缺少信息量的元话语；`problem` 与 `gap` 落到同一句时 `gap` 置 `null`；角色缺失时保持 `null`，写入 `mainline.gaps`、`outline.mainline_gaps` 与 `uncertainty`（`mainline_role_missing`），不生成该页、不编造内容；构建页面对缺失角色做空值保护，不会因稀疏论文崩溃。

## 3. 图表、示意图与引用完整性

- 图注/表注只在块首识别 `Figure 2.` / `Fig. 2:` / `Table 1.` / `图2 …` / `表1 …` 形式（英文必须有分隔标点，避免把正文 `Figure 2 presents ...` 误判为图注）；`Fig. S2` / `表 S1` 归入 `supplementary_refs`，不能冒充主文图表。
- 规范化键 `fig:<n>` / `table:<n>`；显示标签按语言给 `Fig. 2` / `图 2`、`Table 1` / `表 1`。
- 类型：表 = `data`；图注含 schematic / 示意 / illustration / not experimental data / 流程 / 原理 → `schematic`；含 measured / data / curve / retention / performance / 曲线 / 测量 / 性能 等 → `data`；否则按是否含数字暂定 `data`，否则 `unknown`。
- `schematic` 与 `unknown` 不得作为主张页或数值证据页的主证据：只能以 `method_illustration` 角色挂在方法页并产生 `warnings: schematic_illustration:<key>` 与 `uncertainty(schematic_illustration)`；备份页仅以 `index` 角色列出。
- 正文提及支持 `Fig. 2a`、`Figs. 2 and 3`、`图 2`、`表 1`；panel 字母必须出现在图注的 `(a)(b)…` 列表中，否则丢弃字母并记录 `mention_warnings`。
- 正文提及但清单中不存在的图表 → `dangling_refs`；绝不作为证据，记入 `uncertainty(dangling_reference)` 并在备份页如实列出。
- 每个证据条目同时保存 `caption_quote/span` 与 `mention_quote/span`（正文引用原句），`verify` 逐条核对为归一化原文的精确子串。

## 4. 页结构、页数约束、密度与长标题

- 默认页序：`title → problem → gap(可选) → method → evidence×N → limitations(可选) → conclusion → backup(有余量预算时)`；若存在固定目标页数，可依次加入 `agenda`（议程）、`quantities`（关键数值）、`discussion`（讨论/展望）、`backup`（备份/参考）补足；`quantities`/`discussion` 先取未用过的句子，不足 3 句时允许回退复用已引用过的原句（都在原文有 span 可复核），并按 `title/agenda/problem/gap/method/evidence/quantities/discussion/limitations/conclusion/backup` 稳定排序后重编号与页脚。
- 预算：若设置 `target_slides`（来自 case、override 或 `task.md` 的“固定为/恰好/exactly N 页/slides”）则 `budget=target_slides` 且必须精确达到；否则 `budget=max_slides`；否则 `clamp(round(minutes*0.9)+1, 5, 16)`。预算不足时按 `evidence → limitations → gap → method → conclusion → problem → title` 的次序舍弃并记录 `dropped_pages` 与 `warnings(slide_budget_truncation)`；固定目标仍无法补足时记 `warnings(slide_count_target_shortfall)` 与 `constraint.slide_count_satisfied=false`，不编造页面充数。
- 默认密度（可由模板 `density` 覆盖）：标题 ≤ 68 显示单位，主张 ≤ 150，每条要点 ≤ 92，每页要点 ≤ 4 条，`notes` ≥ 30 字符，`notes` 与页面文字三元组重合率 ≤ 0.30。显示单位：CJK 字符记 2，其余非空白字符记 1。
- 长标题超限：保留完整词/从句并加 `…`，原文完整标题写入 `title_full`，记录 `title_shortened`；`verify` 检查缩短后不超限。
- 主张与要点是**抽取式压缩**：按 `; ； ,` 切子句后选取不超限的连续子句窗口，优先保留含数字的子句，删去的部分用 `…` 标注；不改写数字、单位或符号；结果记录为 `condensed_claim` / `condensed_bullet`。
- 要点筛选：拆出的子句若以小写英文连词（and/or/but/which/that…）或中文续接词（但/而/且/并/因此/其中…）开头、或以逗号/分号/顿号/右括号开头、子句本身被压缩截断、或子句文字已出现在本页 claim 中，则不单独成条；可用要点不足两条时，从同一章节（problem/gap 页允许摘要与引言上下文）挑选未在主线或其他页用过的完整原句补足：problem/gap 页排除结果/方法腔句子（delivered/achieved/retained/these results/here we 等）且非 gap 页跳过回指句，limitations 页优先局限/未来工作线索，角色线索词加分；整句超限先跳过，仍不足才允许压缩句。压缩或截断文本在删减处用 `…` 标注（删前端/后端均保留，超出限长前重试），英文截断后循环剥离尾部悬挂虚词（a/an/the/and/of/to/in/at/for/after/because/…）；结论页与备份页的压缩要点若以 `…` 开头，改为从原文开头截取并尾部加 `…`；全部记录真实 `para_id`/`span`/`quote`。
- 备注三段式 `notes_parts{transition, explain, qa}`，`notes = transition + explain + qa`；`notes_stats{chars, trigram_dup}`；除末页外每页 `transition` 末尾追加下一页标题预告（`Next slide: "…".` / `下一页：「…」。`）并重算 `notes_stats`；页脚按模板 `footer_format`（默认 `{paper} | {page}/{total}`），`paper` 为论文短标题。

## 5. 模板、字体与版式

- 模板 JSON：`name/slide_width_emu/slide_height_emu/fonts{title,body,latin,ea}/colors{accent,text,muted,panel}/placeholders{slot:{x,y,w,h,size_pt,min_pt}}/density/footer_format/required_placeholders`（默认 `title/body/footer`）。
- 占位符缺口：必需槽不在 `placeholders` → `gaps[{code:"placeholder_missing", slot}]`，几何用默认值兜底，写入 `uncertainty`，`status=partial`，不静默通过。只提供起始 `.pptx` 时从基线母版/版式占位符派生模板槽位，不因未给 JSON 模板而误报缺口。
- 起始 `.pptx` 基线：`read_pptx_baseline` 读取 zip+XML 的页面尺寸、主题字体（majorFont/minorFont latin+ea）与主题配色、版式名与占位符槽位；版式选择按“非竖排版式优先 → 含真实 body/obj 内容占位符优先 → 名称匹配 content/body/text/正文/内容/标题和优先”排序取最靠前者，避免误选竖排版式或仅含母版继承框的版式；占位符优先取版式框，缺失时继承母版框；`_ph_scan` 记录 `orient` 属性；不可读抛 `BaselineError(code)` 并回退（`uncertainty` + `changes: template_pptx_fallback`）；成功则覆盖几何/字体/配色并记录 `changes: template_pptx_adapted`；基线缺槽记 `baseline_gaps`。
- 模板保留写入：`sp_tpl.build_from_template` 以起始 `.pptx` 为包基础，保留母版、版式、主题、媒体、备注母版及未改动部件，克隆版式占位符 `p:ph` 属性，重建 `presentation.xml` 幻灯片列表、演示关系、备注页与内容类型（把 `/ppt/presentation.xml` 的 Override 规范化为 `presentation.main+xml`，`.potx` 的 `template.main+xml` 不会带入输出包），固定 zip 时间戳保证确定性；每个占位符 `p:sp` 写入显式 `<a:xfrm>`（而非空 `<p:spPr/>`），使正文/证据栏位置不依赖渲染器回退继承；选版式跳过竖排版式（`type` 以 `vert` 开头、名称含 Vertical/竖排/纵排/竖向/垂直 或任一槽位 `orient='vert'`）；起始 deck 无 `notesMaster` 时自动补建 `notesMasters/notesMaster1.xml` 并写 `notesMasters/notesMaster1.xml` 相对关系（不带悬空 `../`），旧备注母版关系与引用一并清理；`_content_geometry` 在版式/基线几何下若正文与证据栏重叠即收窄正文并右移/下移证据栏（记 `evidence_panel_repositioned_for_template_layout` 或 `evidence_panel_below_body_for_template_layout`）；失败抛 `TemplateError` 由管线回退合成写入并记录 `template_preserve_failed` + `template_pptx_fallback(reason=preserve_failed:...)`，不伪装保留成功。`render_record.pptx` 记录 `template_mode`（`preserved`/`synthetic`）、`pptx_writer`、`preserved_theme`、`layout_parts_count`、`preserved_parts/media`。
- 字体不嵌入（纯标准库无法子集化）。不在安全清单（Arial/Arial Black/Arial Narrow、Calibri/Calibri Light、Aptos/Aptos Display/Aptos Narrow、Times New Roman、Georgia、Cambria、Garamond、Palatino Linotype、Book Antiqua、Trebuchet MS、Verdana、Tahoma、Segoe UI（含 Semibold/Light）、Consolas、Courier New、Franklin Gothic Book、SimSun、Microsoft YaHei、Microsoft JhengHei、DengXian、KaiTi、FangSong、Noto Sans/Serif CJK SC、Source Han Sans SC、PingFang SC 等）→ `font_risky` 列出、`font_substitution_risk=high` 并记 `uncertainty`；否则 `low`。
- 版式：`compute_geometry` 按占位符框推导标题/正文/主张区/要点区/证据侧栏/页脚/页码；标题与正文纵向重叠时先下移正文（`title_body_overlap_fixed`）；正文与证据栏重叠时，正文宽 > 3,048,000 EMU 则收窄到 62% 并把证据栏右移（`evidence_panel_repositioned_for_body_overlap`），否则把证据栏下移到正文下方（`evidence_panel_below_body_for_overlap`）；内置 PDF 预览、合成写入与基线几何共用同一守卫。字形按字号估算（CJK=字号，拉丁≈0.52–0.56×字号，行距 1.24），`fit_pt` 从模板字号以 0.5pt 步长试排到 `min_pt`；仍溢出记 `overflow_slots` → `uncertainty(possible_text_overflow)`。

## 6. 环境工具发现、预览、诚实性与状态

- `sp_tools.discover_environment` 读取 `SLIDES_PAPER_RESOURCES`、`/input/environment/resources.yaml`、`/input/resources.yaml`、`/app/work/environment/resources.yaml`、case 目录 `environment/resources.yaml`/`resources.yaml` 与 cwd 同名文件，解析常见工具声明中的命令模板（`{input}/{pptx}/{output}/{output_dir}/{outdir}/{format}` 或 `<...>`）与路径，再结合 PATH 探测 `soffice`/`libreoffice`/`office-renderer`/`pdftoppm`/`pdftocairo`/`pdftotext`/`gs` 等，输出 `declared_tools/resolved/commands`。
- `render_previews`：`auto/office/pdf` 先尝试 office renderer 转换真实 `.pptx`（命令模板或常见 CLI）→ 校验 PDF 后 `mode=office_pdf`、`is_office_render=true`；失败时 `auto/pdf` 用 `sp_pdf.build_pdf` 生成内置纯标准库版式 PDF（`mode=builtin_pdf`、`is_office_render=false`、notes 声明“不是 Microsoft Office 渲染”）；`builtin` 强制内置 PDF；`auto/html` 在内置也失败或请求 `html` 时写 `preview.html`（`mode=html_fallback`、`is_office_render=false`，顶部横幅注明非 Office 渲染）；`office` 请求失败记 `mode=none` 且不声称预览；`none` 关闭预览。若环境提供栅格化工具则从 `preview.pdf` 生成 `preview-*.png`。
- `status`：`complete` = 自检全部通过且无降级项；`partial` = 自检通过但存在降级项（`template_gaps` / `baseline_gaps` / `baseline_error` / `mainline_gaps` / `template_preserve_fallback` / 固定页数不足等）；`needs_input` = 输入缺失或不可读（`case_missing` / `case_invalid_json` / `paper_missing` / `paper_empty` / `paper_json_*` / `pdf_encrypted` / `pdf_text_unavailable` / `binary_input` 等）；`failed` 预留。模板 JSON 缺失/无效或 `.pptx` 模板不可用时回退默认并记 `uncertainty`，不直接 fatal；只有确实没有可用模板且没有可用起始 `.pptx` 基线时才记 `template_defaulted`（仅给 `template_pptx`/`starting_deck` 或自动发现起始 deck 时不误报）；自检失败也会把状态降为 `partial` 并在 `status_detail.verification_failed` 列出失败项。
- 预览降级（`builtin_pdf`/`html_fallback`/`none`）写入 `uncertainty`（`builtin_pdf_preview`/`office_convert_error`/`html_fallback` 等），但本身不强制 `partial`；V14 强制检查记录与实际产物一致且内置/HTML 不得冒充 Office 渲染。
- 证据报告与版本记录：`evidence_map.md` 为确定性 Markdown（页表、要点出处、图表/悬空/补充引用、审计计数，不写本机论文路径）；`version_record.json` 记录 `slides-paper.version-record/1`、工具版本、`render_mode/template_mode`、源文件与模板哈希、各产物 sha256/bytes、`changes`、`uncertainty_codes`，V15 复核其与 `deck.pptx`/渲染记录一致性。
- V01–V16 检查项的名称与判定要点见 `contract.md`。

## 7. 异常处置速查

| 情况 | 处置 |
|-|-|
| PDF 加密 | `needs_input` + `pdf_encrypted`，提示先解密或提供文本 |
| PDF 无文本层/公式为图片 | 先尝试环境 pdf-text 工具；仍失败 `needs_input` + `pdf_text_unavailable` |
| PDF 文本层解码质量过低 | `pdf_naive_weak` → 尝试环境 pdf-text 工具并比较 `text_quality`；仍失败 `needs_input` |
| DOCX 损坏或无段落文本 | `needs_input` + `docx_unreadable` / `paper_empty` |
| 输入为空或二进制 | `needs_input` + `paper_empty` / `binary_input` |
| case 缺失/非法 JSON | `needs_input` + 对应错误，仍写出完整骨架 `result.json` |
| 论文缺失但提供内联文本/唯一候选文件 | 使用内联 `paper_text` 或自动发现并记对应 `changes`/`uncertainty` |
| 模板 JSON 缺失/无效 | 回退默认模板并记 `template_missing`/`template_invalid_json` 与 `changes`，继续产出 |
| 起始 `.pptx` 不可读/保留写入失败 | 回退合成写入并记 `template_preserve_failed`/`template_pptx_fallback`，自检仍可独立复核 |
| 起始 deck 缺备注母版/主题 `ea` 为空/含竖排版式 | 自动补建备注母版并写正确相对关系；空主题字体视为未指定（V11 不误判）；选版式跳过竖排，保留写入成功 |
| 起始 deck 版式 body 框过宽与证据栏重叠 | 收窄正文并右移/下移证据栏并记 warning，预览与写入一致 |
| 正文提到不存在的图表 | 记 `dangling_refs`，不入证据，备份页与 `uncertainty` 明示 |
| 示意图被正文当结果提及 | 禁止作数值证据页，仅作方法示意图并加注 |
| 论文缺少 limitations 等角色 | 不建页，记 `mainline_gaps` + `uncertainty`，不崩溃 |
| 模板缺必需占位符 | 默认几何兜底 + `gaps` + `uncertainty` + `status=partial` |
| 模板/基线字体不在安全清单 | `font_substitution_risk=high`，写入 `uncertainty` 与 `render_record` |
| 页数上限小于计划页数 | 按优先级舍弃并记 `dropped_pages` + `uncertainty(slide_budget_truncation)` |
| 固定目标页数内容不足以补足 | 补议程/数值/讨论/备份可回溯页；仍不足记 `slide_count_target_shortfall` 且 `slide_count_satisfied=false` |
| 渲染器缺失或失败 | 内置版式 PDF（声明非 Office 渲染）或 HTML 兜底 + 原因（`uncertainty`），`is_office_render=false` |
| 输出契约要求字段未识别/文件缺失 | 置 `null` 或记 `missing_files` + `uncertainty`，不编造文件 |
| `needs_input`（论文缺失/为空等）但输入带 `output_contract` | 失败结果同样应用 `output_contract`：映射/保留字段与 `output_contract_report`、`contract_file_missing` 照常给出 |

## 8. 对照口径

`naive_outline` 构造朴素基线：把论文段落按顺序整段搬上页（每页若干整段作为要点，不压缩、不抽 claim、不建证据映射、备注复读页面文字，页数同样受预算约束），与本方法在同一分析器（`measure`，数字统计跳过 title/backup 页）下得到 `metrics`，写入 `naive_compare.json`（`ours` / `naive` / `notes`）与 `result.naive_comparison`。基线只用于自测对照，不代表官方基线或官方评分。
