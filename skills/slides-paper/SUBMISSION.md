# slides-paper — 提交说明

- slug: `slides-paper`
- challenge id: `ppt-c7b80f0d`
- 题目方向：论文转学术 PPT（组织页面，同时保留证据映射）

## 好任务

学术汇报不是“把论文贴到幻灯片上”：要在有限页数内重组“问题—空白—方法—证据—限制—结论”的主线，控制每页密度，保留原文数字与单位，区分示意图与实验数据，并为每一页留下可复核的原文出处。真实场景里还会遇到长标题、超长句、缺失章节、悬空图表引用、补充材料引用、模板占位符缺口、不安全字体以及没有渲染器可用的情况。`slides-paper` 把这些需求落成一个离线、确定性、可自检的 skill：输入 `case.json`（论文 + 可选模板/模板 pptx + 约束 + `output_contract`），输出可编辑的 `deck.pptx`、页级大纲、证据映射、解析索引、渲染记录、非 Office 兜底预览与总结果 `result.json`，并且可以随时用 `verify --dir` 独立复核。

## 好作品

- **结构**：`SKILL.md` + `references/rules.md`（抽取/图表/密度/模板/渲染规则）+ `references/contract.md`（命令、字段、V01–V15、契约适配）+ `scripts/` 五个纯标准库脚本（`sp_extract.py` 解析索引、`sp_plan.py` 模板/约束/大纲与证据映射、`sp_pptx.py` OOXML 生成与 `.pptx` 基线读取、`sp_check.py` 预览/V01–V15/指标/朴素基线、`slides_paper.py` CLI）+ `assets/` 三个自造虚构样例 + `SUBMISSION.md` / `GITHUB_URL.txt` / `LICENSE.txt` / `agents/openai.yaml`。
- **OOXML**：直接用 zip + XML 生成 16:9 演示（主题、母版、两种版式、每页幻灯片与独立备注页），版式继承标题/正文/页脚/页码占位符，另加 Claim 区与证据侧栏；固定时间戳与单引号属性，重复运行字节一致；也可读取起始 `.pptx` 的主题字体、配色、版式与占位符槽位做适配。
- **证据可追溯**：每个 claim / 要点 / 证据条目都带 `para_id`、`span`、精确 `quote`；证据映射含 `audit` 计数；`verify --dir` 对任意输出目录重跑 V01–V15（含 pptx 包与关系解析、引文精确性、数字+单位回溯、示意图守卫、密度与预算、模板/字体一致性、隐私扫描、渲染诚实性）。
- **诚实降级**：缺角色不建页、缺占位符记 gap 并 `partial`、不安全字体标 `high`、示意图只作方法示意并披露、悬空/补充引用不入证据、无 LibreOffice 时只给标注“非 Office 渲染”的 `preview.html` 并记 `is_office_render=false`；所有边界写入 `uncertainty` 与 `limitations`。
- **契约适配**：保留输入 `case_id` 与 `output_contract` 附加键；`required_fields` 支持别名 `outline`→`slide_outline`、`compare`→`naive_comparison`，未识别字段置 `null` 并记 `contract_field_unmapped`，不编造内容。

## 好效果

以下数字全部来自随附自造虚构样例（`assets/sample_paper.md` 等）的实际自测运行，**自造样例，不代表官方评分**。

- **单元测试**：`tests/test_slides_paper_skill.py` 21 个用例全部通过（0 fail / 0 error），覆盖正常流程、pptx zip/XML/关系校验、字节级确定性、证据 span 与引文、示意图守卫、密度/预算/备注、页数截断（`max_slides=6`）、坏输入（缺 case/paper/template、空论文、非法 JSON、二进制）、LaTeX/纯文本/JSON/中文论文、模板缺口+不安全字体、`.pptx` 基线适配与坏基线回退、篡改检测（破坏 pptx → V01 fail；篡改引文 → V05 fail）、`output_contract` 别名与未映射字段、输出隐私扫描与 CLI 子命令。
- **样例演示（10 分钟，预算 10 页）**：`status=complete`，10 页，V01–V15 全部 pass（15/15），`deck.pptx` 41,816 字节、10 页幻灯片 + 10 页备注，字号估算无溢出；`mainline` 六角色全覆盖；指标：`evidence_refs=10`、`quotes_linked=28`、数字可追溯 40/40（`trace_rate=1.0`）、`density_violations=0`、`notes_missing=0`、`notes_duplicate=0`、备注总长 4,326 字符、`schematic_misuse=0`；`uncertainty` 3 条（无 Office 预览、示意图披露、补充引用）；`changes` 3 类（长标题缩短、要点压缩、主张压缩）。
- **对照朴素基线（同一分析器）**：朴素段落搬运基线 9 页、`density_violations=14`、`notes_duplicate=9`、`evidence_refs=0`、`quotes_linked=0`、`trace_rate=0.0`，对比本方法 0 / 0 / 10 / 28 / 1.0。
- **边界样例**：缺 limitations 类角色 → `partial` 且记录 `mainline_gaps`；越界约束 `max_slides=6` → 页数 ≤ 6、记录 `dropped_pages` 与 `slide_budget_truncation` 且自检仍通过；模板缺 footer 占位符 + Comic Sans MS → `partial`、`font_substitution_risk=high` 且 V11/V12 仍一致；损坏的 `.pptx` 基线 → `template_pptx_fallback` 后正常产出；中文自造论文 → `language=zh`、自检通过。
- **渲染诚实性**：测试环境无 LibreOffice，`render_record.mode=html_fallback`、`is_office_render=false`、`office_available=false`，只产出 12,344 字节的 `preview.html`（顶部横幅注明非 Office 渲染），未冒充 PDF/PNG 渲染。

复现：`python3 -B /skills/weekly-skill/scripts/slides_paper.py demo --out /tmp/slides-demo`；或在仓库根运行 `python3 -B -m unittest tests.test_slides_paper_skill`（模块路径按仓库布局）。

## 已知限制

- 主线/主张/要点为确定性抽取式启发式，不是语义证明；压缩只删除子句并以 `…` 标注。
- 不抽取或嵌入论文图片与字体；版式溢出是字号估算，最终排版需在 Office 中复核。
- PDF 仅支持文本层朴素抽取；加密、扫描或纯图片 PDF 返回 `needs_input`。
- 未安装 LibreOffice 时只有 HTML 兜底预览（非像素级渲染）。
