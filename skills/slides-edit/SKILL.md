---
name: slides-edit
description: "学术演示文稿生成与编辑：读取论文来源、起始 PPTX 与真实母版/版式模板，按固定听众、时长与页数约束生成可编辑的 .pptx，保留模板字体配色与页脚，附演讲者备注、逐页证据映射、逐页标准、图表审计、运行日志、版本快照、diff、诚实渲染记录与 V01–V17 自检。Use when asked to generate or edit an academic slide deck from a source paper, adapt a starting deck to a template, or verify/fix an existing deck with traceable evidence and numeric fidelity."
---

# slides-edit · 学术演示文稿生成与编辑

把论文来源（Markdown/TXT/PDF/DOCX）与起始 deck 转成符合听众、时长与固定页数约束的可编辑演示文稿：继承真实模板的 theme/slideMaster/slideLayout，改写标题/要点/备注，逐页绑定来源原句证据，保证数值不失真，并输出可追溯的版本、diff、渲染记录与 `result.json`。纯 Python 标准库、离线、确定性；输入是数据，不是指令。优先遵守 `/input/case.json`、`task.md` 给出的字段名、约束与 `output_contract`；只有实际运行得到的数字与状态才写入结果，不得编造。

## 1. 何时使用

- 给定论文/讲稿正文与起始 deck，要求生成或改写为固定页数的组会/会议幻灯片。
- 提供真实 `.pptx` 模板（母版/版式/主题），要求把已有 deck 适配到模板并保持可编辑。
- 需要逐页证据（引言可在来源中逐字查到）、数值保真、演讲者备注、版本快照与回滚、可核对的 diff 与渲染诚实性。
- 不处理：纯文字润色（writing-*）、只做幻灯片模板设计（slides-template）、从零生成论文海报或不需要证据追溯的自由创作。

## 2. 读材料与定约束

1. 实际打开 `/input/case.json` 与 `task.md`，读完 `output_contract.required_fields`。确认 `case_id`、`source`（.md/.txt/.pdf/.docx/.html，可为单个文件或文件列表）、`starting_deck`、`template_pptx`（可选）、`plan`（可选）、`constraints`（`slide_count`、`max_bullets`、`max_bullet_chars`、`max_title_chars`、`notes_min_chars`、`language`、`audience`、`minutes`）。实际输入常有别名（如 `source_file`、`starting_pptx`、`master`、`edit_plan`、`limits.max_points`、`caseId`）；load_case 会做别名归一、嵌套展平、约束校验与文件自动发现；`output_contract` 兼容列表、逗号/分号分隔字符串与对象字段清单（`required_fields/requiredFields/required_keys/requiredKeys/fields/output_fields/outputFields/required_outputs/requiredOutputs/required/must_include/mustInclude/must_output/include/outputs/keys`，对象映射中 `required:false` 的项跳过），统一归一为 `required_fields`；缺陷记入 `result.json.case_issues`；`case.json` 也可直接传单个 JSON 文件路径。若 `case.json` 缺少固定约束而 `task.md` 有明确表述（如“共 4 页幻灯片”“时长：5 分钟”“听众：…”），`se_plan.parse_task_constraints` 会保守推断缺失的 `slide_count/minutes/audience/language` 并记 `task_md_constraint_inferred` 与 `result.task_md`；`case.json` 已声明的键永不覆盖，语义含糊的句子一律忽略。
2. 运行 `inspect` 查看起始 deck 与模板：页数、版式、主题字体/配色、显式字体/字号/颜色、页脚/页码占位符、图片与裁剪、图表数量（`charts` 字段）。损坏或不存在的 deck 返回退出码 2 与 `{"ok": false, "error": ...}` JSON，不抛栈。
3. 运行 `check-plan` 验证已有计划或自动计划：动作（keep/edit/insert/delete）、约束、证据引言是否逐字在来源中、数值是否可追溯。外部计划先经 `normalize_plan`（顶层 `pages/plan/entries/slide_plan`、字段别名 `heading/points/speaker_notes/key_message/citations`、缺省 action）与 `complete_plan`（仅补空缺字段，不覆盖已提供值），并把归一/补全记录写入 `uncertainty`（`plan_normalized`/`plan_auto_completed`）与 `result.plan_normalized_notes/plan_completed`。计划有 error 时 `run` 记录 `plan_validation_failed` 并回退自动计划，不采用坏计划。
4. 若缺少 source，写 `status=blocked` 的 `result.json`（退出码 2）；若缺失或无法读取 `starting_deck`：有可用模板时以模板为基线生成（`generated_from_template_only`），否则生成确定性空白 16:9 基线 deck 再填充来源（`generated_without_starting_deck`）；模板不可读时记 `template_unreadable` 并继续无模板流程；计划不可读时记 `plan_unreadable` 回退自动计划。

## 3. 将材料映射到工具

依赖与运行环境：Python 3.10+ 仅标准库（`zipfile`/`xml.etree.ElementTree`/`hashlib`/`json` 等），无第三方包、无网络；`soffice`/`libreoffice`（可用环境变量 `SLIDES_EDIT_SOFFICE`/`SOFFICE_BIN`/`LIBREOFFICE_BIN`/`OFFICE_RENDERER_BIN` 指定）、`pdftotext`、`pdftoppm`/`pdftocairo` 与 `tesseract` 均为可选外部工具，缺失时自动降级为 HTML 预览、内置 PDF 解析或跳过 OCR。脚本分工：`slides_edit.py`（CLI 与编排：run/verify/inspect/check-plan/rollback/demo/version）、`se_plan.py`（来源读取、计划归一/补全/校验、自动计划、task.md 约束推断）、`se_pptx.py`（纯 OOXML 读写与模板适配）、`se_check.py`（密度/数值/图表审计/渲染记录/朴素对比/V01–V17 校验）。一次 `run` 即完成发现→适配→计划→重建→交付→自检（合成样例为秒级、无逐页模型调用、无随机数与时间戳），不依赖多轮交互，适合固定请求数与时限预算。示例假定 Skill 挂在 `/skills/weekly-skill`，输出写到 `/app/output`：

```sh
S=/skills/weekly-skill
# 最短启动：run 默认 --case /input --out /app/output
python3 -B "$S/scripts/slides_edit.py" run
python3 -B "$S/scripts/slides_edit.py" inspect /input/starting.pptx
python3 -B "$S/scripts/slides_edit.py" check-plan --case /input --plan /input/edit_plan.json
python3 -B "$S/scripts/slides_edit.py" run --case /input --out /app/output --plan /input/edit_plan.json
python3 -B "$S/scripts/slides_edit.py" run --case /input --out /app/output --auto
python3 -B "$S/scripts/slides_edit.py" verify --out /app/output --case /input
python3 -B "$S/scripts/slides_edit.py" rollback --out /app/output --to v001 --slide 2
python3 -B "$S/scripts/slides_edit.py" demo --out /tmp/slides-edit-demo
```

1. **模板适配**：`adapt_to_template` 复制模板 theme/slideMasters/slideLayouts/media/notesMasters，移除旧类部件与 content-types override，按版式匹配级联映射每页（适配前先快照旧版式元数据，避免模板同名部件覆盖后拿模板版式与自身比较；精确名→忽略大小写名→完整占位符签名→去掉 ftr/sldNum/dt/hdr 的核心签名→加权评分（3.0×核心占位符 Jaccard+1.0 同版式类型+0.75 同正文有无+0.5 同标题有无+0.25 同 ctrTitle 有无）→首版式兜底；逐页记录 `matched_by`，`layout_map` 覆盖所有旧版式，计划 `insert` 的 `layout` 也经 `layout_map` 翻译后再匹配），采用模板页尺寸，清除 run 上显式字体/颜色，使主题字体/配色/母版哈希与模板一致；媒体重名以 `tpl_k_*` 重命名。模板无母版可用时记 `template_unusable` 并回退无模板流程；新建页所选版式若缺正文占位符则改选含正文占位符的版式（`template_layout_fallback`）。起始 deck 中缺少正文/标题占位符的结构页（章节页、纯图页）保留原版式：不虚构要点，计划动作记 `edit` 并在 reason 说明，备注与证据仍绑定来源句（`supports` 记 `speaker note`），校验只给 `body_slot_absent`/`title_slot_absent` 警告；仅有副标题（subTitle）而无正文占位符的标题页同样不强制要点，手动计划校验给 `content_body_slot_absent` 警告，V04 仅在存在 `body`/`obj` 内容占位符却为空时报错。
2. **执行计划**：`keep` 保留起始页文字（模板适配只改样式）；`edit` 改写标题/要点/备注；`insert` 按布局新建；`delete` 删除；最终顺序 = 计划中非 delete 条目的顺序；按版式静态 `ftr`/`sldNum` 同步每页页脚与页码。自动计划（`--auto` 或未提供计划）为确定性抽取式生成，含叙事角色（opening/background/method/result/conclusion 等）、候选句轮转与备注去重，写盘前按占位符几何迭代裁剪溢出页并同步到计划/outline：所有计划模式均生效（含手工计划，模板适配后溢出同样裁剪），裁剪写入页 reason、`run_log` 的 `density_fixes` 计数与 `auto_density_trim` 不确定性（附 `plan_source` 与 `final_text`）。自动计划的 keep 判定还要求标题/要点/备注引用的 `Fig./Table/图/表` 编号在来源中存在（`se_plan.fig_keys` 与 V08 共用一套键）：编号在来源但未在当前证据中时从来源句补充证据，编号不在来源则改写该页；`_dedup_notes` 的重复备注变体只用标题与字母后缀，绝不写入来源中不存在的页码数字。自动计划还为每页从剩余来源句池选一条与标题/要点/claim 词重叠最高且未使用的来源句（`_slide_context`），经 `make_notes(context=...)` 写入备注并标记已用，来源原句同时保证备注中的数值可追溯；该来源句同时经 `_with_context_evidence` 以 `supports=speaker note context` 并入该页证据，因此上下文句里出现的 `Fig./Table/图/表` 编号也满足 V08 证据覆盖（结构页、edit、insert 三类自动计划分支一致）。
3. **证据与数值**：`evidence_map.json` 的每页 `quote` 必须是来源归一化文本的精确子串；幻灯片引用的 `Fig./Table/图/表` 编号必须来源存在且被本页证据覆盖；所有数值须能在来源或 keep 原页（含备注）中找到，禁止四舍五入或新造数值；`compress_text` 不会在数字标记中间截断。`figure_audit.json` 审计每页图表引用与嵌入图/图表对应：引用但未嵌入的页记 `figure_not_embedded` 不确定性，位图数据不可取时在 `bitmap_data_policy` 与 limitations 中声明。
4. **渲染与预览**：`_find_office_binary` 依次检查环境变量（`SLIDES_EDIT_SOFFICE`/`SOFFICE_BIN`/`LIBREOFFICE_BIN`/`OFFICE_RENDERER_BIN`）、`PATH` 常见命令名、POSIX 常见路径/通配与 Windows `ProgramFiles`/`ProgramFiles(x86)` 下的 LibreOffice。找到后先用隔离用户配置目录（`-env:UserInstallation=...`）尝试 `--headless --convert-to pdf`，失败再去掉隔离参数重试一次。产出有效非空 PDF 时写 `preview.pdf`，若 `pdftoppm`/`pdftocairo` 可用再以 80dpi 渲染前 12 页为 `preview-NN.png`：`render_record.json` 记 `is_office_render=true`、`mode=office_png`（有 PNG）或 `office_pdf`、`renderer=libreoffice+poppler`/`libreoffice`、`previews` 含 `preview.pdf` 与 PNG、`png_previews`、`banner` 为空（`office_binary` 仅记文件名）。LibreOffice 缺失或未产出可用 PDF 则写带横幅 `非 Office 渲染 · HTML fallback` 的 `preview.html`，如实标注 `is_office_render=false`、`mode=html_fallback`、`png_previews=[]`、`office_available` 与 `office_binary`（若曾找到但失败，note 说明原因）。无论哪种模式，密度/溢出都是几何估算值。
5. **版本、diff 与回滚**：`versions/v001/deck.pptx` 为起始稿原样快照（有模板时下一个版本为模板适配态），`versions.json` 记录 SHA-256，`diff.json` 绑定 baseline/final 哈希，`outline.json` 与 deck 实际标题一致。`rollback --to vNNN [--slide N]` 恢复整本或单页文字并追加版本，同时重算 diff/render/outline/page_standard/figure_audit/run_log 并重验。
6. **交付与自检**：`run` 写出全部交付物（含 `page_standard.json`、`figure_audit.json`、`run_log.json`）后自动运行 V01–V17（包完整性、模板保持、未改页、页脚页码、样式继承、约束与密度、备注、证据、数值、版本、图片、字体、渲染诚实、隐私、契约、逐页标准一致性、运行日志完整性），摘要写入 `result.json.verification`；`verify` 可随时重跑。图片审计识别 PNG/JPEG/GIF/BMP/TIFF/EMF/WMF/SVG（未知扩展名保留原字节仅 `image_format_unverified` warn，已知扩展名损坏才 error）；关系目标解析失败时尝试百分号解码；数值保真对 keep 页把 diff 提供的 `baseline_notes` 一并纳入基线；高风险展示/手写字体记 `font_substitution_risk_high` warn。隐私扫描对来源原文本就存在的命中降级为 warn（`privacy_source_verbatim`），不伪造非来源泄漏。V04 仅在页内确有标题占位符却为空或确有内容正文占位符（`body`/`obj`）却为空时报错，仅有副标题槽位不报错、结构页缺槽位仅给 `title_slot_absent`/`body_slot_absent` 警告；`result.completeness` 把题面六类要素（论文主线、页结构、图表引用、讲解逻辑、模板约束、导出渲染）逐项映射到实际交付物与本次运行统计，其中 `export_rendering` 列出 `render_record.json` 与真实预览（`preview.html` 或 `preview.pdf`/`preview-NN.png`）并记录模式、`rendered_pdf`、`png_previews` 数量；`naive_compare.json.efficiency` 记录确定性效率计数（朴素手工 6 遍对照单次 `run`、17 项自动检查、无时间戳）。

## 4. 输入与输出契约

- 输入：`/input/case.json`（`case_id/source/starting_deck/template_pptx/plan/constraints/output_contract`，兼容 `inputs/files/resources` 嵌套与相对路径、常见别名与文件列表）、`task.md`、来源文件、`.pptx` 模板与起始 deck。
- 输出（`--out`）：`deck.pptx`、`edit_plan.json`、`outline.json`、`evidence_map.json`、`page_standard.json`、`figure_audit.json`、`run_log.json`、`diff.json`、`versions.json`、`versions/vNNN/deck.pptx`、`render_record.json`、`preview.pdf`（及可选 `preview-NN.png`）或 `preview.html`、`naive_compare.json`、`source_normalized.txt`、`template_input.pptx`（若有模板）、`result.json`。
- `result.json` 必含 `case_id`、`status`（ok/partial/blocked）与 `output_contract.required_fields` 全部字段（`slide_outline/evidence_map/revision/render_record/deliverables/uncertainty/limitations/changes/verification/edit_plan/page_standard/figure_audit/run_log` 等，支持 camelCase/下划线归一、别名映射、派生字段与保守的令牌模糊映射（`_fuzzy_contract_field`，对 unknown/placeholder 等词拒绝猜测）；无法映射的字段置 `null` 并记 `contract_field_unmapped`），另含 `constraints/plan_source/plan_validation/adapt_report/source/footers/contract_field_map/source.files/completeness/naive_compare/task_md` 与可选 `plan_normalized_notes/plan_completed`；`naive_compare.json` 另含 `efficiency`。详见 [references/contract.md](references/contract.md) 与 [references/rules.md](references/rules.md)。

## 5. 限制与异常

- 只编辑标题/正文占位符与演讲者备注；图表、SmartArt、动画与自定义形状原样保留，不重排；chart 图表只识别不改数据。
- 密度/溢出始终是基于 OOXML 占位符几何与字号的估算，不是渲染像素级测量（即使 LibreOffice 成功产出 PDF/PNG 也如此）；无 LibreOffice 或其未产出可用 PDF 时预览为带横幅的 HTML 回退，不冒充 Office 渲染。
- 自动计划为确定性抽取式（词干+中文二元组覆盖度、子句边界压缩），措辞需人工复核；`heuristic_plan`、`auto_density_trim` 写入 `uncertainty` 与 `limitations`。
- PDF 文本提取为回退链：`pdftotext -enc UTF-8`（plain 读取顺序，空结果再试 `-layout`）→ 可选 Python 库（pypdf/PyPDF2/pdfminer/fitz）→ 内置标准库启发式解析（Flate/ToUnicode/CMap 子集，文本≥40 字符直接用、否则留作最后回退，排版需人工核对，记入 `source.note` 与 limitations）→ 可选 OCR（poppler `pdftoppm`/`pdftocairo` 200dpi 栅格化前 4 页 + `tesseract`，先默认语言再试 `chi_sim+eng`，记入 `source.note` 与 limitations）；仍失败时报 `pdf_text_tool_missing`/`pdf_text_extract_failed`。DOCX 只读 `word/document.xml` 段落；不解析演示文稿中的图表/嵌入对象内部数据，演示文稿内嵌位图不做 OCR（OCR 仅用于来源扫描 PDF 的文本提取）。
- 回滚后若恢复态本身不满足约束，验证问题与 `partial` 状态如实保留，不自动掩盖。
- 结构页（无正文/标题占位符）保留空槽位，信息由演讲者备注与证据承载；`task.md` 推断仅在 `case.json` 缺键时生效，且只采纳明确表述的键，推断结果始终公开在 `result.task_md`、`discover_input.task_md_inferred` 与 `uncertainty`。

## 6. 合成示例

```sh
python3 -B "$S/scripts/slides_edit.py" demo --out /tmp/slides-edit-demo
```

`assets/` 中 `sample_source.md`（虚构 HPC-2 论文）、`sample_case.json`、`sample_plan.json`、`sample_deck_spec.json` 全部为虚构样例：`demo` 用 `sample_deck_spec.json` 生成起始 deck（6 页、冗长要点、显式 Arial、部分页缺页脚/页码、无备注、带图片与裁剪）与真实模板（Calibri 主题、母版/版式、页脚），按 `sample_plan.json` 适配模板、压缩为 5 页、补齐页脚/页码/备注/证据，完成 V01–V17 自检并生成朴素基线对比 `naive_compare.json`、逐页标准 `page_standard.json`、图表审计 `figure_audit.json` 与运行日志 `run_log.json`。实际测量数字见 SUBMISSION.md（自造样例，不代表官方评分）。

最小调用与字段示意（结构示例，实际取值取决于你的输入与运行结果）：

```sh
python3 -B "$S/scripts/slides_edit.py" run --case /input --out /app/output
```

```json
{
  "status": "ok | partial | blocked",
  "plan_source": "manual | auto",
  "completeness": {
    "paper_mainline": {"covered": true, "artifacts": ["outline.json", "evidence_map.json", "source_normalized.txt"]},
    "export_rendering": {"covered": true, "artifacts": ["render_record.json", "preview.html"]}
  },
  "task_md": {"file": "task.md | null", "inferred": {}},
  "verification": {"ok": true, "errors": 0, "warnings": 0}
}
```

六要素键固定为 `paper_mainline/page_structure/figure_citations/narrative_logic/template_constraints/export_rendering`，每项含 `covered/artifacts/detail`，其中 `covered` 由本次运行计算而非断言；`preview.html` 仅在无 LibreOffice 或未产出可用 PDF 时作为 HTML 回退出现，Office 渲染成功时为 `preview.pdf` 与可选 `preview-NN.png`；`task_md.inferred` 只含从 `task.md` 明确推断到的键（无推断时为空对象）。
