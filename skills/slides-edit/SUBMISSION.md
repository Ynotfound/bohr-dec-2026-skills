# slides-edit — 提交说明

- slug: `slides-edit`
- challenge id: `ppt-6ad93034`
- 题目方向：学术演示文稿生成与编辑（真实母版/版式模板 + 起始 deck 改写 + 逐页证据与数值保真）

## 好任务

真实的学术汇报编辑往往既不是从零排版，也不是简单润色：手里有一份冗长、缺页脚、缺备注、带显式字体和排版溢出的起始 deck，有真实的 `.pptx` 模板（theme/slideMaster/slideLayout），还有固定的听众、时长、页数与密度约束，以及逐页可核对的原文出处要求。`slides-edit` 把这条链路做成离线、确定性、可自检的 skill：输入 `/input/case.json`（来源论文、起始 deck、可选模板、可选编辑计划、`constraints`、`output_contract`），输出可编辑且继承模板样式的 `deck.pptx`、实际执行的 `edit_plan.json`、`outline.json`、`evidence_map.json`、`page_standard.json`（逐页标准与文本哈希）、`figure_audit.json`（图表引用/嵌入审计）、`run_log.json`（步骤与工件哈希）、`diff.json`、`versions.json`（含快照目录）、诚实的 `render_record.json` 与预览、`naive_compare.json`、`source_normalized.txt` 和 `result.json`；`verify` 可随时独立重跑 V01–V17，`rollback` 可从任意版本恢复整本或单页并如实重算与重验。

## 好作品

- **结构**：`SKILL.md` + `references/rules.md`（动作/模板/证据/数值/密度/备注/渲染/版本/图片字体隐私/V01–V17/自动计划/新增可核验交付物规则）+ `references/contract.md`（输入发现与别名容错、输出文件、`result.json` 字段、`output_contract` 别名与派生映射、PDF 回退链、Python API、退出码）+ `scripts/` 四个纯标准库脚本（`se_pptx.py` OOXML 解析/适配/改写/差量（含 chart 识别），`se_plan.py` 输入发现/别名容错、多来源与 PDF 回退链、计划归一化/补全/校验与确定性自动计划（含结构页分支、图表引用覆盖）、叙事角色、`task.md` 约束推断（`parse_task_constraints`）与图表引用键（`fig_keys`），`se_check.py` 密度/证据/数值/备注/字体/隐私（来源原文降级）/渲染/图表审计/朴素基线与效率计数/V01–V17 审计（V04 结构页感知），`slides_edit.py` CLI（默认 `--case /input --out /app/output`，阻塞与异常均写诚实的 `result.json`；`inspect` 对坏 deck 返回 JSON 不抛栈并报告 `charts`））+ `assets/` 四个虚构样例（`sample_source.md`、`sample_case.json`、`sample_plan.json`、`sample_deck_spec.json`）+ `SUBMISSION.md` / `GITHUB_URL.txt` / `LICENSE.txt` / `agents/openai.yaml`；测试在 `tests/test_slides_edit_skill.py`。
- **真实模板继承**：`adapt_to_template` 复制模板的 theme/slideMasters/slideLayouts/notesMasters/media，移除旧类部件与 content-types override，按布局名→占位符签名→首版式映射，采用模板页尺寸，清除显式 run 字体/颜色让样式继承模板，媒体重名以 `tpl_k_*` 重命名；V02 用类部件哈希核对模板未被改动，V05 检查显式字体不越界。模板不可读/无可用母版分别记 `template_unreadable`/`template_unusable` 并回退无模板流程；新建页版式无正文占位符时改选含正文占位符的版式并记 `template_layout_fallback`。
- **可编辑与确定性**：只用 `zipfile` + `xml.etree.ElementTree` 编辑真实 OOXML，未改动部件逐字节保留，固定时间戳与排序使重复运行字节一致；`keep` 页保留起始文字（模板适配只换样式），`edit`/`insert`/`delete` 按计划执行并同步版式静态页脚与页码占位符；自动计划推断每页叙事角色 `role`，`outline.json`/`page_standard.json` 记录每页 `role` 与下一页 `transition`；`inspect` 额外识别 chart/graphicFrame 图表数量。
- **证据与数值保真**：每页至少一条 evidence，`quote` 必须是归一化来源全文的精确子串；正文/备注中的 `Fig./Table/图/表` 编号必须来源存在且被本页证据覆盖；所有数字须能追溯到来源或未改动基线页，识别并拒绝四舍五入（如 87.3→87）与凭空数字；`compress_text` 通过 `_safe_cut_index` 截断，绝不切断数字标记。`figure_audit.json` 审计图表引用与嵌入情况（引用但未嵌入的页记 `figure_not_embedded`，位图/嵌入对象不取数、不 OCR 的策略写入 `bitmap_data_policy` 与 limitations）。
- **诚实降级与回滚**：优先调用 LibreOffice 生成 PDF；不可用时只输出带“非 Office 渲染 · HTML fallback”横幅的 `preview.html`，`render_record.json` 标 `is_office_render=false`、`mode=html_fallback`，密度为 OOXML 几何估算；自动计划为确定性抽取式并在 `uncertainty` 披露 `heuristic_plan`，溢出按真实占位符几何迭代裁剪并记 `auto_density_trim`，候选句池耗尽时按页序轮换并为重复备注追加页主题标识；缺失起点 deck 时有模板则模板基线生成（`generated_from_template_only`）、否则确定性空白 16:9 基线填充（`generated_without_starting_deck`）；外部计划先归一化（`plan_normalized`）并只补空字段（`plan_auto_completed`），坏手动计划不会被悄悄采用或静默修复，而是记 `plan_validation_failed` 回退自动计划；PDF 文本走 `pdftotext` → 可选 Python 库 → 内置标准库启发式回退链；隐私扫描对逐字存在于来源原文的命中降级为 warn（`privacy_source_verbatim`）；`rollback` 追加 `rollback_slide`/`rollback` 版本、重算 diff/outline/render/page_standard/figure_audit/run_log 并如实验证两遍（含派生契约字段刷新），恢复后违反约束时状态为 `partial`。
- **契约适配**：保留输入 `case_id` 与 `output_contract.required_fields`（兼容列表/对象/逗号串），先精确匹配，再别名（`outline`→`slide_outline`、`evidence`→`evidence_map`、`plan`→`edit_plan`、`limits`→`limitations`、`run_log`/`page_standard`/`figure_audit` 等），再派生字段（`slide_titles/slide_count/speaker_notes/slides/sources/metadata/preview/artifacts/evidence_count/verification_ok` 等只读视图）；未识别字段置 `null` 并记 `contract_field_unmapped`，验证后刷新派生字段并清理已解析项；V15 检出缺失字段。
- **新增可核验交付物**：`page_standard.json` 记录逐页 title/bullets/notes/claim/role/transition/evidence_count/text_sha256（V16 与 deck 实际逐页比对并复算哈希）；`figure_audit.json` 审计图表引用；`run_log.json` 记录输入发现、读源、计划、模板、构建、输出、验证 7 个步骤与 9 个交付物的 SHA-256 绑定（V17 校验）。`run` 写盘前先冻结这些工件并做两遍验证，确保最终 `result.json`（含派生 `verification_ok`）经最终验证。`result.json` 另含 `completeness`（六要素覆盖与产物映射）与 `task_md`（task.md 推断记录），`naive_compare.json` 含 `efficiency`（确定性效率计数）。

- **结构页、约束推断与稳健性（本轮定向改进）**：无正文/标题占位符的结构页（章节页、纯图页）不再被逼造要点——自动计划走结构页分支（不生成要点、保留可用标题，从来源选句绑定备注与 `supports=speaker note` 证据），手动计划校验与 V04 只对“有占位符却为空”报错，无占位符时记 `title_slot_absent`/`body_slot_absent` warn；密度裁剪对所有计划模式生效并公开披露（页 reason、`run_log.build.density_fixes`、`uncertainty.auto_density_trim` 附 `plan_source/final_text`）；自动计划 keep 判定与 V08 共用 `fig_keys` 校验图表引用覆盖（缺证据时从来源池补充含该编号的句子，编号不在来源则改写该页）；重复备注变体只用标题与字母后缀、绝不加入页码数字以免触发数值失真；`case.json` 缺固定约束而 `task.md` 有明确表述时保守推断并公开（`task_md_constraint_inferred`/`result.task_md`），已声明键不覆盖；修复 `cmd_inspect`/`cmd_verify` 重复定义互相覆盖的缺陷；`result.completeness` 把论文主线/页结构/图表引用/讲解逻辑/模板约束/导出渲染六要素映射到实际交付物与运行统计，`naive_compare.efficiency` 给出确定性效率计数。

## 好效果

以下数字全部来自随附自造虚构样例（`assets/sample_*`，虚构 HPC-2 论文与虚构起始 deck/模板）的实际自测运行，**自造样例，不代表官方评分**。

- **单元测试**：`tests/test_slides_edit_skill.py` 41 个用例全部通过（0 fail / 0 error，实测 83.4 秒），覆盖样例构建确定性与模板哈希保持、`inspect`/`check-plan`/`run`/`verify`/`rollback`/`demo`/`version` CLI、手动与自动计划、无模板运行、坏计划回退披露、缺输入 `blocked`、`output_contract` 别名与未映射字段、数值追溯/四舍五入/粘连编号、压缩与分句、证据引言与图表引用、备注质量、密度溢出、图片与字体守卫、隐私扫描、篡改检测（改 deck/outline/模板/版本/删交付物）、整本与单页回滚；并新增回归：输入别名/约束容错/单文件 case、模板基线（无起始 deck）与空白基线生成、PDF 内置回退/HTML/多来源读取、数字安全截断、外部别名计划归一化补全、派生契约字段刷新与 `verification_ok`、小来源自动计划备注去重与隐私来源原文降级、`page_standard`/`figure_audit`/`run_log` 产物、V16/V17 篡改检测（改 page_standard/run_log/edit_plan）、回滚重算新产物；本轮新增：`inspect` 坏/缺失 deck 返回退出码 2 的 JSON 且正常输出含 `charts`；无正文占位符结构页自动运行 `status=ok`、V04 0 error 且仅 `body_slot_absent` warn、结构页 `bullets=[]` 但备注≥60 字符并有 `speaker note` 证据、六要素 `completeness` 全 covered；手工计划在模板适配后溢出时密度裁剪被披露（`auto_density_trim` + `plan_source=manual` + `run_log.build.density_fixes≥1` + `edit_plan.json` reason 含 `Density-trimmed`）；`fig_keys` 与 keep 判定的图表引用补充/悬空引用拒绝；备注去重变体不含数字；`task.md` 约束推断与 `case.json` 优先级；`naive_compare.efficiency` 与 naive/edited 实际结果一致。
- **样例演示**：`demo` 退出码 0，`status=ok`，V01–V17 全部通过（17/17，0 error / 0 warning）；5 页可编辑幻灯片（6 页起始稿删除 1 页备份），`keep` 页文字未改仅换模板样式；13 条证据引言全部逐字匹配 `source_normalized.txt`；版本 `v001`（起始快照）/`v002`（模板适配态）/`v003`（最终稿），`deck.pptx` 与最新快照哈希一致，`diff.json` 绑定 baseline/final 哈希；`page_standard.json` 含 5 页（含 `role` 与 `text_sha256`，V16 通过）；`figure_audit.json` 检出第 3、4 页“引用图表但未嵌入”（`figure_not_embedded`）；`run_log.json` 7 个步骤且 9 个工件哈希与实文件一致（V17 通过）；`result.json` 共 15 个交付物；本机无 LibreOffice，渲染记录为 `mode=html_fallback`、`is_office_render=false`，预览 `preview.html` 带横幅，未冒充 Office 渲染；`result.completeness` 六要素 `covered` 均为 true；`naive_compare.efficiency` 记录 `naive_passes=6` 对照 `edited_cli_runs=1`、`automated_checks_in_verify=17`、约束违规 5→0、溢出页 2→0、显式字体页 6→0、四舍五入/不可追溯数字 13→0、证据引言 0→13。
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

- **边界实测**：无效手动计划（超长要点 + 不在来源中的引言）→ `plan_source=auto`、`status=ok`、`uncertainty` 含 `plan_validation_failed`；外部计划别名形态（`pages` + `heading/points/speaker_notes/key_message/citations`）→ 归一化并仅补齐缺失字段后 `plan_source=manual`、`status=ok`、0 error；无起始 deck 但有模板 → 模板基线生成 `status=ok`、0 error，`uncertainty` 含 `generated_from_template_only`；无 deck 无模板 → 空白基线生成 `status=ok`；无模板自动运行 `status=ok`、页脚/页码一致；损坏/缺失起始 deck 与模板、不可解析计划均记入 `uncertainty` 并继续；PDF 在无外部工具时由内置标准库回退提取成功，HTML 去标签、多来源合并写入 `source.files[]`；小来源 3 页自动计划备注互不重复（V07 0 error），来源原文邮箱降级为 `privacy_source_verbatim` warn（V14 error 0）；单页回滚到 `v001` 生成 `v004`（`rollback_slide`）并重算 diff/outline/render/page_standard/figure_audit/run_log（V16/V17 通过）；整本回滚到 `v001` 生成 `v005`（`rollback`），6 页原稿如实 `status=partial` 并保留全部验证问题；篡改 `page_standard.json` 触发 V16 `page_standard_mismatch`/`page_standard_hash_mismatch`，篡改 `run_log.json` 的 `final_sha256` 触发 V17 `run_log_hash_mismatch`，篡改 `edit_plan.json` 触发 V17 `run_log_artifact_hash_mismatch` warn；派生契约字段（`slide_count/slide_titles/speaker_notes/slides/sources/metadata/preview/plan/run_log/verification_ok` 等）全部解析且 `verification_ok=true`；未知契约字段 → `partial` + `contract_field_missing` + `contract_field_unmapped`；结构页边界：带 2 个无正文占位符 Section Header 页的模板/起始 deck 自动运行 → `status=ok`、0 error、2 个 `body_slot_absent` warn，结构页 `bullets=[]` 但备注与证据完整（其余检查全过）；手工计划溢出经模板适配后触发裁剪并披露 → `status=ok`、0 error（`auto_density_trim` 含 `plan_source=manual`）；仅 `task.md` 给约束（“共 3 页幻灯片/时长：5 分钟/听众：实验室组会”）→ 生成 3 页 `status=ok` 且 `uncertainty` 含 `case_task_md_constraint_inferred`；`inspect` 损坏/缺失 deck → 退出码 2 + `{"ok": false, "error": ...}` JSON，正常输出每页含 `charts` 计数。

复现：`python3 -B /skills/weekly-skill/scripts/slides_edit.py demo --out /tmp/slides-edit-demo`；或仓库根运行 `python3 -B -m unittest discover -s tests -p "test_slides_edit_skill.py" -v`。

## 已知限制

- 只编辑标题/正文占位符与演讲者备注；图表、SmartArt、动画与自定义形状逐字节保留，不重排也不解析内部数据（chart 只识别不改数据；位图/嵌入对象不取数、不 OCR，策略见 `figure_audit.json.bitmap_data_policy`）。
- 溢出与密度是基于 OOXML 占位符几何、声明字号与字符宽度模型的估算（行高 1.22×、内边距 7.2pt/3.6pt），不是像素级渲染测量；替换字体或异常字形可能换行不同。
- 自动计划是确定性抽取式（词干+中文二元组覆盖度、子句边界压缩并以 `…` 标注），不是流畅改写，措辞需人工复核；证据匹配为启发式回溯，需抽查。
- 未安装 LibreOffice/soffice 时仅提供带横幅的 HTML 回退预览（非 Office 渲染）；PDF 文本依次尝试 `pdftotext -layout`、可选 Python 库（pypdf/PyPDF2/pdfminer/fitz）与内置标准库启发式解析（Flate/ToUnicode/CMap 子集，多栏阅读顺序需人工核对），全部失败报 `pdf_text_tool_missing`/`pdf_text_extract_failed`；DOCX 只读取 `word/document.xml` 段落；加密/扫描 PDF 不支持。
- 隐私扫描对逐字存在于来源原文的命中只给 `privacy_source_verbatim` warning（不阻断）；真正由工具新增的非来源敏感文本仍为 error。
- 回滚只用快照恢复整本或单页文字，不恢复原计划映射、证据与备注集合；回滚后会重算 diff/outline/page_standard/figure_audit/run_log 并重验，但 evidence/notes 沿用回滚前状态且 `uncertainty` 如实标注（可能导致 V06/V07 报错并使状态为 `partial`）。
- 结构页（无正文/标题占位符）保留空槽位，内容由演讲者备注与证据承载，不会为“每页都有要点”而改动模板版式或伪造要点；`task.md` 约束推断是保守文本规则（只采纳明确写出的页数/时长/听众/语言，语义含糊即忽略），推断值公开在 `result.task_md`、`run_log.discover_input.task_md_inferred` 与 `uncertainty`，建议调用方优先在 `case.json` 显式声明约束。
