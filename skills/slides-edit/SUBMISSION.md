# slides-edit — 提交说明

- slug: `slides-edit`
- challenge id: `ppt-6ad93034`
- 题目方向：学术演示文稿生成与编辑（真实母版/版式模板 + 起始 deck 改写 + 逐页证据与数值保真）

## 好任务

真实的学术汇报编辑往往既不是从零排版，也不是简单润色：手里有一份冗长、缺页脚、缺备注、带显式字体和排版溢出的起始 deck，有真实的 `.pptx` 模板（theme/slideMaster/slideLayout），还有固定的听众、时长、页数与密度约束，以及逐页可核对的原文出处要求。`slides-edit` 把这条链路做成离线、确定性、可自检的 skill：输入 `/input/case.json`（来源论文、起始 deck、可选模板、可选编辑计划、`constraints`、`output_contract`），输出可编辑且继承模板样式的 `deck.pptx`、实际执行的 `edit_plan.json`、`outline.json`、`evidence_map.json`、`diff.json`、`versions.json`（含快照目录）、诚实的 `render_record.json` 与预览、`naive_compare.json`、`source_normalized.txt` 和 `result.json`；`verify` 可随时独立重跑 V01–V15，`rollback` 可从任意版本恢复整本或单页并如实重验。

## 好作品

- **结构**：`SKILL.md` + `references/rules.md`（动作/模板/证据/数值/密度/备注/渲染/版本/图片字体隐私/V01–V15/自动计划规则）+ `references/contract.md`（输入发现、输出文件、`result.json` 字段、`output_contract` 映射、Python API、退出码）+ `scripts/` 四个纯标准库脚本（`se_pptx.py` OOXML 解析/适配/改写/差量，`se_plan.py` 输入发现、来源归一化、计划校验与确定性自动计划，`se_check.py` 密度/证据/数值/备注/字体/隐私/渲染/朴素基线与 V01–V15 审计，`slides_edit.py` CLI）+ `assets/` 四个虚构样例（`sample_source.md`、`sample_case.json`、`sample_plan.json`、`sample_deck_spec.json`）+ `SUBMISSION.md` / `GITHUB_URL.txt` / `LICENSE.txt` / `agents/openai.yaml`；测试在 `tests/test_slides_edit_skill.py`。
- **真实模板继承**：`adapt_to_template` 复制模板的 theme/slideMasters/slideLayouts/notesMasters/media，移除旧类部件与 content-types override，按布局名→占位符签名→首版式映射，采用模板页尺寸，清除显式 run 字体/颜色让样式继承模板，媒体重名以 `tpl_k_*` 重命名；V02 用类部件哈希核对模板未被改动，V05 检查显式字体不越界。
- **可编辑与确定性**：只用 `zipfile` + `xml.etree.ElementTree` 编辑真实 OOXML，未改动部件逐字节保留，固定时间戳与排序使重复运行字节一致；`keep` 页保留起始文字（模板适配只换样式），`edit`/`insert`/`delete` 按计划执行并同步版式静态页脚与页码占位符。
- **证据与数值保真**：每页至少一条 evidence，`quote` 必须是归一化来源全文的精确子串；正文/备注中的 `Fig./Table/图/表` 编号必须来源存在且被本页证据覆盖；所有数字须能追溯到来源或未改动基线页，识别并拒绝四舍五入（如 87.3→87）与凭空数字。
- **诚实降级与回滚**：优先调用 LibreOffice 生成 PDF；不可用时只输出带“非 Office 渲染 · HTML fallback”横幅的 `preview.html`，`render_record.json` 标 `is_office_render=false`、`mode=html_fallback`，密度为 OOXML 几何估算；自动计划为确定性抽取式并在 `uncertainty` 披露 `heuristic_plan`，溢出按真实占位符几何迭代裁剪并记 `auto_density_trim`；坏手动计划不会被悄悄采用，而是记 `plan_validation_failed` 回退自动计划；`rollback` 追加 `rollback_slide`/`rollback` 版本、重算 diff/outline/render 并如实验证，恢复后违反约束时状态为 `partial`。
- **契约适配**：保留输入 `case_id` 与 `output_contract.required_fields`，支持别名（`outline`→`slide_outline`、`evidence`→`evidence_map`、`limits`→`limitations` 等），未识别字段置 `null` 并记 `contract_field_unmapped`，V15 检出缺失字段。

## 好效果

以下数字全部来自随附自造虚构样例（`assets/sample_*`，虚构 HPC-2 论文与虚构起始 deck/模板）的实际自测运行，**自造样例，不代表官方评分**。

- **单元测试**：`tests/test_slides_edit_skill.py` 24 个用例全部通过（0 fail / 0 error，约 21 秒），覆盖样例构建确定性与模板哈希保持、`inspect`/`check-plan`/`run`/`verify`/`rollback`/`demo`/`version` CLI、手动与自动计划、无模板运行、坏计划回退披露、缺输入 `blocked`、`output_contract` 别名与未映射字段、数值追溯/四舍五入/粘连编号、压缩与分句、证据引言与图表引用、备注质量、密度溢出、图片与字体守卫、隐私扫描、篡改检测（改 deck/outline/模板/版本/删交付物）、整本与单页回滚。
- **样例演示**：`demo` 退出码 0，`status=ok`，V01–V15 全部通过（15/15，0 error / 0 warning）；5 页可编辑幻灯片（6 页起始稿删除 1 页备份），`keep` 页文字未改仅换模板样式；13 条证据引言全部逐字匹配 `source_normalized.txt`；版本 `v001`（起始快照）/`v002`（模板适配态）/`v003`（最终稿），`deck.pptx` 与最新快照哈希一致，`diff.json` 绑定 baseline/final 哈希；本机无 LibreOffice，渲染记录为 `mode=html_fallback`、`is_office_render=false`，预览 `preview.html` 带横幅，未冒充 Office 渲染。
- **对照朴素基线（同一自造起始 deck、同一约束）**：

| 指标 | 朴素基线 | 本方法 |
| --- | --- | --- |
| 页数（约束 5） | 6 | 5 |
| 总要点数 / 最长要点（字符） | 20 / 318 | 15 / 88 |
| 有备注页数 / 最短备注 | 0 / 0 | 5 / 243 |
| 有页脚页数 / 有页码页数 | 0 / 0 | 5 / 5 |
| 估算溢出页数 / 最大密度比 | 2 / 2.175 | 0 / 0.871 |
| 显式字体页数 | 6（Arial） | 0 |
| 四舍五入或不可追溯数字 | 13 | 0 |
| 可追溯数字 token | 27 | 49 |
| 已验证证据引言 | 0 | 13 |
| 满足约束 | 否（页数/要点数/要点长度/备注/溢出） | 是 |
| 模板已应用 | 否 | 是 |
| 正文总字符 | 2953 | 1173 |

- **边界实测**：无效手动计划（超长要点 + 不在来源中的引言）→ `plan_source=auto`、`status=ok`、`uncertainty` 含 `plan_validation_failed`；自动计划在同一自造样例上通过 V01–V15 且 V06 无溢出；无模板自动运行 `status=ok`、页脚/页码一致；单页回滚到 `v001` 生成 `v004`（`rollback_slide`）并重算 diff/outline/render；整本回滚到 `v001` 生成 `v005`（`rollback`），6 页原稿如实 `status=partial` 并保留全部验证问题；未知契约字段 → `partial` + `contract_field_missing` + `contract_field_unmapped`。

复现：`python3 -B /skills/weekly-skill/scripts/slides_edit.py demo --out /tmp/slides-edit-demo`；或仓库根运行 `python3 -B -m unittest discover -s tests -p "test_slides_edit_skill.py" -v`。

## 已知限制

- 只编辑标题/正文占位符与演讲者备注；图表、SmartArt、动画与自定义形状逐字节保留，不重排也不解析内部数据。
- 溢出与密度是基于 OOXML 占位符几何、声明字号与字符宽度模型的估算（行高 1.22×、内边距 7.2pt/3.6pt），不是像素级渲染测量；替换字体或异常字形可能换行不同。
- 自动计划是确定性抽取式（词干+中文二元组覆盖度、子句边界压缩并以 `…` 标注），不是流畅改写，措辞需人工复核；证据匹配为启发式回溯，需抽查。
- 未安装 LibreOffice/soffice 时仅提供带横幅的 HTML 回退预览（非 Office 渲染）；PDF 文本依赖 `pdftotext`（缺失时报 `pdf_text_tool_missing`）；DOCX 只读取 `word/document.xml` 段落；加密/扫描 PDF 不支持。
- 回滚只用快照恢复整本或单页文字，不恢复原计划映射、证据与备注集合，因此回滚后的 diff 动作与 outline 证据计数会被重置为通用描述并如实标注。
