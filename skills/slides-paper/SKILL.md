---
name: slides-paper
description: 把学术论文（Markdown / LaTeX / 纯文本 / JSON / DOCX / PDF 文本层）转成可编辑的学术汇报 PPT：确定性抽取“问题—空白—方法—证据—限制—结论”主线，按页数目标/预算与密度上限规划页面，优先保留起始模板的母版、版式、主题与媒体，用纯标准库生成 OOXML .pptx（含独立备注页与证据侧栏），并保留逐页证据映射（原文 span、精确引文、图表与 panel 定位）、Markdown 证据报告与版本记录；对示意图、悬空引用、补充引用、字体替换风险与预览降级如实披露。
keywords: [slides-paper, paper-to-slides, academic-presentation, pptx, ooxml, evidence-map, citation-traceability, speaker-notes, deterministic, offline, template-preserving]
---

# slides-paper

把一篇论文变成可提交的学术汇报演示，同时给出“每一页从论文哪里来”的逐页证据映射。全程纯 Python 标准库、离线、确定性（同一输入重复运行字节一致），并可通过 `verify --dir` 独立复核。

## 何时使用

- 需要把论文/预印本整理成组会或会议汇报幻灯片（可编辑 `.pptx`），并希望每页要点、主张、数字都能回溯到原文。
- 已有起始 `.pptx`/模板，需要在保留其母版、版式、主题与媒体/备注母版的前提下替换正文内容。
- 需要严格遵守题面或 `task.md` 的固定页数、页数上限、听众与语言约束，并控制密度（标题/主张/要点长度、每页要点数）。
- 需要诚实区分示意图与实验数据图、处理悬空引用与补充材料引用、评估模板占位符缺口与字体替换风险，并如实披露预览方式。

## 快速开始

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/slides_paper.py" demo --out /tmp/slides-demo
python3 -B "$S/scripts/slides_paper.py" inspect --paper /input/paper.md
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output --renderer builtin --task /input/task.md --target-slides 8
python3 -B "$S/scripts/slides_paper.py" verify --dir /app/output
python3 -B "$S/scripts/slides_paper.py" version
```

`run` 可选参数：`--renderer auto|office|pdf|builtin|html|none`、`--template-pptx deck.pptx`、`--task <path-or-text>`、`--minutes N`、`--max-slides N`、`--target-slides N`、`--audience "..."`、`--language auto|zh|en`。不带子命令且 `/input/case.json` 存在时默认运行 `run --case /input/case.json --out /app/output`。

## 输入与输出

- 输入：`case.json`（`case_id`、`paper` 或内联 `paper_text`；`paper` 缺失时自动发现 case 目录中唯一合理的 `.md/.txt/.tex/.pdf/.json`；可选 `template` 为 JSON 路径/对象或 `.pptx/.potx` 路径、`template_pptx`、`constraints`、`output_contract`）；任务约束还可来自 `task.md`（固定/恰好 N 页、页数上限、minutes、audience、language）与命令行覆盖。输入字段支持别名与嵌套桶：论文可用 `paper`/`paper_path`/`paper_file`/`manuscript`（或内联 `paper_text`/`paper_content`），模板可用 `template`/`template_path`/`template_json`，起始 `.pptx` 可用 `template_pptx`/`starting_deck`/`starter_pptx`，这些字段也可放在 `input`/`inputs`/`case_input`/`materials`/`files`/`assets` 子对象中；契约可用 `output_contract`/`contract`。
- 论文支持 `.md`、`.tex`、`.txt`、`.json`（`text` 字段）、`.docx`（纯标准库读取 `word/document.xml`，保留 Title/Heading 标题层级）、`.pdf`（纯标准库文本层抽取，支持十六进制字符串、`'`/`"` 文本操作符与 ToUnicode CMap；文本不足或 `text_quality` 偏低时尝试环境 pdf-text 工具并比较质量，否则 `needs_input`）；起始模板支持 JSON 版式说明或 `.pptx`/`.potx` 基线。
- 输出目录：`deck.pptx`、`outline.json`、`evidence_map.json`、`evidence_map.md`（逐页出处报告）、`paper_index.json`、`paper_normalized.txt`、`analysis.json`、`naive_compare.json`、`render_record.json`、`version_record.json`（确定性哈希与版本记录）、`preview.pdf`（Office 渲染或内置版式 PDF；无渲染器且指定 builtin/auto 时生成）、可选 `preview-*.png`、`preview.html`（HTML 兜底）、`result.json`。
- `result.json` 保留 `case_id`，并包含 `status`（`complete` / `partial` / `needs_input`）、`mainline`、`slide_outline`（含 `target_slides`、`max_slides`、`slide_count_satisfied`、`constraint_sources`；`pages[]` 每页含 `notes` 全文与 `notes_parts{transition,explain,qa}`）、`evidence_map`（含 `markdown` 与逐页 `pages[]` 映射）、`render_record`、`deck`（`{file, editable, slide_count, notes_count, sha256, size_bytes, template_mode, layouts}`）、`version_record`、`deliverables`、`uncertainty`、`limitations`、`changes`、`verification`（V01–V16 自检）、`metrics`、`naive_comparison` 与 `output_contract_report`。

## 质量与诚实性

- 16 项自检 V01–V16：pptx 包完整性、页与备注结构、备注质量、密度上限、引文精确性、数字+单位可追溯、证据映射一致、示意图/数据守卫、悬空与补充引用、预算/固定页数与标题规则、模板/主题一致、字体替换风险一致、输出隐私、渲染记录诚实性、版本记录一致性、总检。
- 模板保留：提供起始 `.pptx` 时优先走 `sp_tpl` 模板保留写入（保留母版、版式、主题、媒体与备注母版，克隆版式占位符 `p:ph` 属性并为每个占位符 `p:sp` 写入显式 `a:xfrm`，重写 slide/notes 与关系/内容类型）；起始 deck 缺备注母版时自动补建并写正确相对关系（`notesMasters/notesMaster1.xml`，不残留悬空 `../` 目标）；选版式跳过竖排版式（`type` 以 `vert` 开头、`orient='vert'` 或名称含 Vertical/竖排/纵排等）；只读 `.pptx` 基线时按“非竖排 + 真实 body/obj 内容占位符 + 名称匹配”排序选版式并取版式/母版框；模板版式或基线几何中正文与证据栏重叠时自动收窄正文并右移或下移证据栏并记 warning（内置预览与合成/模板写入采用一致的几何守卫）；保留失败或不可用时回退合成写入并记 `template_preserve_failed` / `template_pptx_fallback`，不伪装成功。
- 预览诚实：优先调用环境发现的 `office-renderer`/LibreOffice 转换；不可用时用内置纯标准库版式 PDF 渲染器生成 `preview.pdf`，明确记录 `is_office_render=false` 与“非 Microsoft Office 渲染”声明；HTML 兜底同样标注非 Office 渲染；`--renderer none` 不声称任何预览。
- 不编造：固定页数优先用议程/关键数值/讨论/备份页补足，仍不足时记录 `slide_count_target_shortfall` 并置 `slide_count_satisfied=false`；主张/要点优先取完整子句或整句，跳过以小写连词或标点开头的续接片段、截断片段以及已出现在本页 claim 中的子句，碎片不足两条时从同章节（problem/gap 页允许摘要与引言上下文）未被占用的完整原句补足：problem/gap 页排除结果/方法腔句子与非 gap 页回指句，limitations 页偏向局限/未来工作句（保留真实 span）；截断/压缩文本始终以 `…` 标注删减并剥离尾部悬挂英文虚词，结论页/备份页压缩要点不以 `…` 开头；备注 `transition` 追加下一页标题预告；角色缺失、占位符缺口、悬空引用、无法渲染都写入 `uncertainty` 并体现为 `partial` 或 `needs_input`；`verify --dir` 可对输出目录重新独立复核。

## 目录结构

- `scripts/slides_paper.py`：CLI 与管线编排；`sp_extract.py` 解析与索引；`sp_plan.py` 模板/约束/大纲与证据映射；`sp_pptx.py` 合成 OOXML 生成与基线读取；`sp_tpl.py` 模板保留写入；`sp_pdf.py` 内置版式 PDF 渲染/校验；`sp_tools.py` 环境工具发现与 PDF 转换/栅格化/文本抽取；`sp_check.py` 预览、V01–V16、证据 Markdown、指标与朴素基线对照。
- `references/rules.md`：抽取、图表、密度、模板、渲染与状态规则；`references/contract.md`：命令、输入输出字段、V01–V16 与 `output_contract` 适配。
- `assets/`：自造虚构样例（`sample_paper.md`、`sample_case.json`、`sample_template.json`），仅用于演示与自测，不代表任何真实论文或官方评分。
- `../tests/test_slides_paper_skill.py`（仓库 `tests/`）：39 个 unittest 用例（全部为自造虚构输入）。

## 已知限制

- 主线、主张与要点由确定性抽取式启发式选出，不是语义证明；压缩只删子句并用 `…` 标注，不改写数字与单位。
- 不抽取或重绘论文图片，不嵌入字体；版式溢出为字号估算，最终排版请在 Office 中复核。
- 内置 PDF 预览是版式级文本/区块渲染，不是 Microsoft Office 的像素级还原；PNG 栅格化需要环境提供 `pdftoppm`/`pdftocairo`/`gs` 等工具。
- PDF 文本层依赖纯标准库抽取（含十六进制字符串与 ToUnicode CMap，复杂公式/多栏排版精度有限）或环境发现的 pdf-text 工具；扫描件或公式为图片的 PDF 会返回 `needs_input`，需先转文本。DOCX 仅抽取段落文字与标题层级，不解析表格、图片与批注。
- 模板保留以起始 deck 的首个母版与主题为基础重写全部幻灯片（正文页跳过竖排版式），不迁移原幻灯片的动画、切换、批注与跨页超链接；模板几何冲突按固定比例收窄/右移或下移规则处理，不做像素级排版。
