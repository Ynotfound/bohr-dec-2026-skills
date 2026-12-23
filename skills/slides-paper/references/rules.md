# 规则与边界（slides-paper）

本文件描述脚本实际执行的确定性规则。全部为可复算的启发式，不调用外部模型或网络，不补造论文未写的事实。

## 1. 输入读取与解析

- `case.json` 字段见 `contract.md`。`paper` 路径解析顺序：相对 case 所在目录 → cwd → 绝对路径。
- `load_paper_source` 处理顺序：空文件 → `paper_empty`；`%PDF-` 或 `.pdf` → 纯标准库 FlateDecode 文本流抽取（`parse_mode=pdf_naive`），遇 `/Encrypt` → `pdf_encrypted`，可读文本不足 80 字符 → `pdf_text_unavailable`；前 4KB 含 NUL 的非 PDF → `binary_input`；`.json` 取 `text/paper/content/body/full_text` 字段，失败给 `paper_json_invalid` / `paper_json_no_text`；其余按 UTF-8（含 BOM）→ UTF-16（BOM）→ GB18030 → latin-1 解码。
- 归一化：`\r\n`→`\n`、不间断/窄空格→普通空格、Unicode 减号与短横→`-`。所有 `span`/`quote` 均指向归一化文本，并写出 `paper_normalized.txt` 供 `verify --dir` 复算。
- 解析模式：`markdown` / `latex` / `text` / `json` / `pdf_naive`。

## 2. 主线提取（问题 → 空白 → 方法 → 证据 → 限制 → 结论）

- 章节识别：Markdown 标题、LaTeX `\section{}`、编号标题、中英文常见节名（摘要/引言/前言/背景/方法/材料与方法/结果/讨论/局限/结论/参考文献/致谢 等）。
- 句子切分保留偏移；`Fig.`、`et al.`、`e.g.`、`vs.` 等缩写不切句；中文按 `。！？` 切句。
- 六个角色按中英文线索词 + 章节加权打分，选取最高分且未被占用的句子；`evidence` 偏好带图表引用或数字的句子，按 `(key, panel)` 去重并按原文顺序排页。
- `problem` 与 `gap` 落到同一句时 `gap` 置 `null`；角色缺失时保持 `null`，写入 `mainline.gaps`、`outline.mainline_gaps` 与 `uncertainty`（`mainline_role_missing`），不生成该页、不编造内容。

## 3. 图表、示意图与引用完整性

- 图注/表注只在块首识别 `Figure 2.` / `Fig. 2:` / `Table 1.` / `图2 …` / `表1 …` 形式（英文必须有分隔标点，避免把正文 `Figure 2 presents ...` 误判为图注）；`Fig. S2` / `表 S1` 归入 `supplementary_refs`，不能冒充主文图表。
- 规范化键 `fig:<n>` / `table:<n>`；显示标签按语言给 `Fig. 2` / `图 2`、`Table 1` / `表 1`。
- 类型：表 = `data`；图注含 schematic / 示意 / illustration / not experimental data / 流程 / 原理 → `schematic`；含 measured / data / curve / retention / performance / 曲线 / 测量 / 性能 等 → `data`；否则按是否含数字暂定 `data`，否则 `unknown`。
- `schematic` 与 `unknown` 不得作为主张页或数值证据页的主证据：只能以 `method_illustration` 角色挂在方法页并产生 `warnings: schematic_illustration:<key>` 与 `uncertainty(schematic_illustration)`；备份页仅以 `index` 角色列出。
- 正文提及支持 `Fig. 2a`、`Figs. 2 and 3`、`图 2`、`表 1`；panel 字母必须出现在图注的 `(a)(b)…` 列表中，否则丢弃字母并记录 `mention_warnings`。
- 正文提及但清单中不存在的图表 → `dangling_refs`；绝不作为证据，记入 `uncertainty(dangling_reference)` 并在备份页如实列出。
- 每个证据条目同时保存 `caption_quote/span` 与 `mention_quote/span`（正文引用原句），`verify` 逐条核对为归一化原文的精确子串。

## 4. 页结构、密度与长标题

- 页序：`title → problem → gap(可选) → method → evidence×N → limitations(可选) → conclusion → backup(有余量预算时)`。
- 预算 `budget = max_slides`（若给出），否则 `clamp(round(minutes*0.9)+1, 5, 16)`；证据页数受预算余量约束。预算不足时按 `evidence → limitations → gap → method → conclusion → problem → title` 的次序舍弃并记录 `dropped_pages` 与 `warnings(slide_budget_truncation)`，同时写入 `uncertainty`；缺失证据条目用 `evidence_pages_omitted_due_to_budget` 记录。
- 默认密度（可由模板 `density` 覆盖）：标题 ≤ 68 显示单位，主张 ≤ 150，每条要点 ≤ 92，每页要点 ≤ 4 条，`notes` ≥ 30 字符，`notes` 与页面文字三元组重合率 ≤ 0.30。显示单位：CJK 字符记 2，其余非空白字符记 1。
- 长标题超限：保留完整词/从句并加 `…`，原文完整标题写入 `title_full`，记录 `title_shortened`；`verify` 检查缩短后不超限。
- 主张与要点是**抽取式压缩**：按 `; ； ,` 切子句后选取不超限的连续子句窗口，优先保留含数字的子句，删去的部分用 `…` 标注；不改写数字、单位或符号；结果记录为 `condensed_claim` / `condensed_bullet`。
- 备注三段式 `notes_parts{transition, explain, qa}`，`notes = transition + explain + qa`；`notes_stats{chars, trigram_dup}`；页脚按模板 `footer_format`（默认 `{paper} | {page}/{total}`），`paper` 为论文短标题。

## 5. 模板、字体与版式

- 模板 JSON：`name/slide_width_emu/slide_height_emu/fonts{title,body,latin,ea}/colors{accent,text,muted,panel}/placeholders{slot:{x,y,w,h,size_pt,min_pt}}/density/footer_format/required_placeholders`（默认 `title/body/footer`）。
- 占位符缺口：必需槽不在 `placeholders` → `gaps[{code:"placeholder_missing", slot}]`，几何用默认值兜底，写入 `uncertainty`，`status=partial`，不静默通过。
- 起始 `.pptx` 基线：`read_pptx_baseline` 读取 zip+XML 的页面尺寸、主题字体（majorFont/minorFont latin+ea）与 accent1、版式名与占位符槽位；不可读抛 `BaselineError(code)` 并回退（`uncertainty` + `changes: template_pptx_fallback`）；成功则覆盖几何/字体/配色并记录 `changes: template_pptx_adapted`；基线缺槽记 `baseline_gaps`。
- 字体不嵌入（纯标准库无法子集化）。不在安全清单（Arial、Calibri、Times New Roman、Georgia、Cambria、Verdana、Tahoma、Segoe UI、SimSun、Microsoft YaHei、Noto Sans CJK SC、Source Han Sans SC、PingFang SC 等）→ `font_risky` 列出、`font_substitution_risk=high` 并记 `uncertainty`；否则 `low`。
- 版式：`compute_geometry` 按占位符框推导标题/正文/主张区/要点区/证据侧栏/页脚/页码；字形按字号估算（CJK=字号，拉丁≈0.52–0.56×字号，行距 1.24），`fit_pt` 从模板字号以 0.5pt 步长试排到 `min_pt`；仍溢出记 `overflow_slots` → `uncertainty(possible_text_overflow)`。

## 6. 渲染、诚实性与状态

- `render_previews`：`renderer=auto/office/pdf` 时探测 `soffice`（PATH、常见安装目录、unix 常见目录）；成功则 `soffice --headless --convert-to pdf` + `pdftoppm` 生成 `preview.pdf`/`preview-*.png`（`mode=office_pdf`、`is_office_render=true`）；失败或不可用则写 `preview.html`（`mode=html_fallback`、`is_office_render=false`，顶部横幅注明非 Office 渲染）；`renderer=none` 则 `mode=none`。
- `status`：`complete` = 自检全部通过且无降级项；`partial` = 自检通过但存在降级项（`template_gaps` / `baseline_gaps` / `baseline_error` / `mainline_gaps`）；`needs_input` = 输入缺失或不可读（`case_missing` / `case_invalid_json` / `paper_missing` / `paper_empty` / `paper_json_*` / `pdf_encrypted` / `pdf_text_unavailable` / `binary_input` / `template_missing` / `template_invalid_json` 等）；`failed` 预留。自检失败也会把状态降为 `partial` 并在 `status_detail.verification_failed` 列出失败项。
- 预览不可用（`html_fallback`）不是降级项：写入 `uncertainty(office_preview_unavailable)`，`status` 仍可为 `complete`。
- V01–V15 检查项的名称与判定要点见 `contract.md`。

## 7. 异常处置速查

| 情况 | 处置 |
|-|-|
| PDF 加密 | `needs_input` + `pdf_encrypted`，提示先解密或提供文本 |
| PDF 无文本层/公式为图片 | `needs_input` + `pdf_text_unavailable`，提示用环境 pdf-text-tool / ocr-tool 转文本 |
| 输入为空或二进制 | `needs_input` + `paper_empty` / `binary_input` |
| case/paper/template 缺失或 JSON 无效 | `needs_input` + 对应 `*_missing` / `*_invalid_json`，仍写出完整骨架 `result.json` |
| 正文提到不存在的图表 | 记 `dangling_refs`，不入证据，备份页与 `uncertainty` 明示 |
| 示意图被正文当结果提及 | 禁止作数值证据页，仅作方法示意图并加注 |
| 论文缺少 limitations 等角色 | 不建页，记 `mainline_gaps` + `uncertainty` |
| 模板缺必需占位符 | 默认几何兜底 + `gaps` + `uncertainty` + `status=partial` |
| 模板/基线字体不在安全清单 | `font_substitution_risk=high`，写入 `uncertainty` 与 `render_record` |
| 页数上限小于计划页数 | 按优先级舍弃并记 `dropped_pages` + `uncertainty(slide_budget_truncation)` |
| 渲染器缺失或失败 | `html_fallback` 预览 + 原因（`uncertainty`），`is_office_render=false` |

## 8. 对照口径

`naive_outline` 构造朴素基线：把论文段落按顺序整段搬上页（每页若干整段作为要点，不压缩、不抽 claim、不建证据映射、备注复读页面文字，页数同样受预算约束），与本方法在同一分析器（`measure`，数字统计跳过 title/backup 页）下得到 `metrics`，写入 `naive_compare.json`（`ours` / `naive` / `notes`）与 `result.naive_comparison`。基线只用于自测对照，不代表官方基线或官方评分。
