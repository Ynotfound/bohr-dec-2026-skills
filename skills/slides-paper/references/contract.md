# 输出契约与字段映射（slides-paper）

## 命令与退出码

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/slides_paper.py" inspect --paper /input/paper.md
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output --renderer auto --template-pptx deck.pptx --task /input/task.md --target-slides 10 --minutes 10 --audience "group meeting" --language auto
python3 -B "$S/scripts/slides_paper.py" verify --dir /app/output
python3 -B "$S/scripts/slides_paper.py" demo --out /tmp/slides-demo
python3 -B "$S/scripts/slides_paper.py" version
```

- `run` / `demo`：stdout 输出紧凑 JSON 摘要（`schema=slides-paper.cli-summary/1`）；退出码 `0` = `complete` 或 `partial`，`2` = `needs_input` / `failed` / 参数错误。`run` 默认 `--case /input/case.json --out /app/output`；无子命令且 `/input/case.json` 存在时等价于执行该默认 `run`。
- `verify`：读取输出目录中的 `outline.json`、`evidence_map.json`、`render_record.json`、`paper_index.json`、`paper_normalized.txt`、`version_record.json` 等重跑 V01–V16 并打印结果 JSON，不写任何文件；`0` = 全部 pass（warn 不算失败），`1` = 存在 fail；默认 `--dir /app/output`。
- `inspect`：打印论文标题、作者、语言、章节、图表清单（类型/panel/引用次数）、悬空与补充引用、主线角色覆盖；`0` 成功，`2` 输入不可读。
- `--renderer auto|office|pdf|builtin|html|none`：`auto/office/pdf` 优先调用环境发现到的 office renderer 转换真实 `.pptx` 为 PDF（失败时 `auto/pdf` 可回退内置版式渲染器）；`builtin` 强制内置纯标准库版式 PDF 渲染；`html` 强制 HTML 兜底；`none` 关闭预览。渲染记录如实区分 `office_pdf` / `builtin_pdf` / `html_fallback` / `none`。
- 所有输出 UTF-8 无 BOM、换行 `\n`；pptx/PDF 等确定性产物使用固定时间戳（pptx 条目 `2026-01-01 00:00:00`、docProps `2026-01-01T00:00:00Z`），重复运行字节一致。

## 输入 case.json 与 task.md

| 键 | 说明 |
|-|-|
| `case_id` / `id` | 原样回填到 `result.case_id`；缺失时取 case 文件名 |
| `paper`（别名 `paper_path`/`paper_file`/`paper_pdf`/`manuscript`/`pdf`/`article`/`source`） | 论文路径：相对 case 所在目录、cwd 或绝对路径；支持 `.md` / `.tex` / `.txt` / `.json`（含 `text` 字段） / `.docx`（`word/document.xml` 段落与标题样式） / `.pdf`（文本层流抽取，含十六进制字符串与 ToUnicode CMap）。缺失时自动发现 case 目录中唯一合理的论文文件并记 `paper_auto_discovered` |
| `paper_text`（别名 `paper_markdown`/`paper_content`/`paper_inline`/`paper_md`/`manuscript_text`） | 可选内联论文全文（无文件时使用，记 `paper_inline_text_used`） |
| `template`（别名 `template_path`/`template_json`/`template_file`/`template_spec`） | 模板 JSON 对象/文件路径，或起始 `.pptx`/`.potx` 路径（等价于模板 + `template_pptx`）；只有没有可用模板且没有可用起始 `.pptx` 基线时才用内置默认版式并记 `template_defaulted`；JSON 缺失/无效不再致命，回退默认并记 `template_missing` / `template_invalid_json` |
| `template_pptx` / `pptx_template`（别名 `starting_deck`/`starting_slides`/`starter_pptx`/`starter_deck`/`base_pptx`/`template_deck`/`deck_template`） | 可选，起始 `.pptx` 基线（读取页面尺寸、主题字体/配色、版式占位符，版式按非竖排 + 真实 body/obj 内容占位符 + 名称匹配排序选择并继承母版框；若提供 `.pptx` 则优先模板保留写入） |
| `constraints` / `requirements` / `spec` / `brief` / `params` / `settings` | `minutes`、`max_slides`、`target_slides`、`audience`、`language`（`auto`/`zh`/`en`）；嵌套桶与 case 顶层字段均识别 |
| `output_contract`（别名 `contract`/`output_spec`） | `required_fields`/`required`/`must_include`（列表）、`fields`（列表或默认值字典）、`files`/`required_files`/`artifacts`/`deliverables`（要求产出的文件名）及任意需原样保留的附加键；支持嵌套 `result`/`output`/`schema`，嵌套容器键本身不复制进 result |
| `task_md` / `task_text` / `task`（别名 `task_description`/`instructions`/`brief`） | 可选任务说明文本；也会读取 `--task` 参数、case 目录/`/input/task.md` |
| `input` / `inputs` / `case_input` / `materials` / `files` / `assets` | 可选嵌套桶：论文、内联文本、模板、起始 `.pptx` 字段可放在这些子对象里（case 顶层优先，子对象其次） |

`task.md` 与约束解析：固定/恰好目标页数（如“固定为 8 页”“恰好 12 页”“exactly 12 slides”“fixed at 8 slides”）、页数上限（“不超过/最多/at most/up to N”）、分钟数、听众（`听众:`/`audience:`，或“面向…听众/受众”）、语言（`language:`、`用中文汇报`、`in English`、`English slides` 等，规范为 `zh`/`en`）；优先级为命令行覆盖 > case 约束 > case 顶层 > `task.md`。`slide_outline.constraint_sources` 记录每个字段来源（`override`/`case`/`task_md`/`default`）。

命令行 `--minutes/--max-slides/--target-slides/--audience/--language/--template-pptx/--task` 覆盖 case/task 中的同名字段。

## 输出目录文件

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 可编辑 OOXML 演示：每页含版式继承的标题/正文/页脚/页码占位符、Claim 与 Claim Marker、证据侧栏（面板底色），每页独立备注页。默认由纯标准库合成写入；提供起始 `.pptx` 时优先由 `sp_tpl.py` 模板保留写入（保留母版/版式/主题/媒体/备注母版，克隆 `p:ph` 属性并为每个占位符写入显式 `<a:xfrm>`，选版式跳过竖排版式，缺备注母版时补建 `notesMasters/notesMaster1.xml` 并写正确相对关系，重写幻灯片/备注/关系/内容类型，`/ppt/presentation.xml` 规范化为 `presentation.main+xml`） |
| `outline.json` | 页级大纲：`constraints/density/mainline/pages/changes/warnings/dropped_pages/mainline_gaps`；`constraints` 含 `target_slides/max_slides/slide_count_satisfied/sources`；每页 `id/kind/title/title_full/title_shortened/claim/claim_source/bullets/evidence/notes_parts/notes/notes_stats/footer/warnings` |
| `evidence_map.json` | 图表清单、每页证据条目（caption/mention quote+span）、`dangling_refs`、`supplementary_refs`、`mention_warnings`、`audit` 计数 |
| `evidence_map.md` | 确定性 Markdown 证据报告：页表、要点出处、图表/悬空/补充引用与审计计数，不写本机论文路径 |
| `paper_index.json` | 归一化文本解析索引：标题/作者/章节/段落（`start/end/text`）/句子/图表清单/主线/源哈希/解析模式 |
| `paper_normalized.txt` | 实际使用的归一化论文文本，供 `verify --dir` 复算 quote/数字 |
| `analysis.json` | 确定性论文分析：`paper`（标题/语言/句数/段落数/图表数/章节名 `sections`）、`mainline`、`evidence_profile`、`key_quantities`（`value/unit/source/figure_or_table`）、`risks`（`schematic_item` / `supplementary_ref` / `font_substitution_risk` 等） |
| `naive_compare.json` | 与朴素基线在同一分析器下的指标对照：`ours` / `naive` / `notes` |
| `render_record.json` | 顶层 `schema/mode/is_office_render/office_available/office_renderer/office_attempted/office_ok/office_error/previews{pdf,png,html_fallback}/environment/notes/pptx{...}/template{...}`；`pptx` 含 `template_mode`（`preserved`/`synthetic`）、`pptx_writer`、`preserved_theme`、`layout_parts_count`、`preserved_parts/media` 等 |
| `version_record.json` | 确定性版本与完整性记录（`schema=slides-paper.version-record/1`）：`tool_version`、`render_mode`、`template_mode`、`source`/`template`/`constraints`、`outputs` 各产物 sha256/字节数、`changes`、`uncertainty_codes` |
| `preview.pdf` | Office renderer 转换的 PDF（`office_pdf`）或内置纯标准库版式渲染器生成的版式级 PDF（`builtin_pdf`，明确声明不是 Microsoft Office 渲染） |
| `preview-*.png` | 仅在环境提供 `pdftoppm`/`pdftocairo`/`gs` 等栅格化工具且成功时由 `preview.pdf` 生成 |
| `preview.html` | HTML 兜底预览（`html_fallback` 或内置 PDF 渲染失败时），页面顶部横幅声明非 Office 渲染 |
| `result.json` | 最终结果对象（见下表） |

## result.json 字段

| 字段 | 说明 |
|-|-|
| `schema` / `version` | `slides-paper.result/1`、`slides-paper/1.1.0` |
| `case_id` / `status` / `summary` | 输入标识、状态、一行摘要（页数、检查通过数、预览模式） |
| `mainline` | 六角色原文条目（`role/sentence_id/para_id/span/quote/section/score`）及 `gaps`、`roles_found` |
| `slide_outline` | `{file:"outline.json", language, budget, minutes, target_slides, max_slides, slide_count_satisfied, constraint_sources, audience, pages[], changes, warnings, dropped_pages, mainline_gaps}`；`pages[]` 每页含 `index/id/kind/title/claim/claim_source/bullets[{text,meta,trimmed,source,evidence}]/evidence/notes/notes_parts{transition,explain,qa}/notes_chars/notes_trigram_dup/footer/warnings` |
| `evidence_map` | `{file:"evidence_map.json", markdown:"evidence_map.md", audit, figures_tables, pages[], dangling_refs, supplementary_refs, mention_warnings, normalization}`；`pages[]` 与大纲逐页对齐（page/slide_id/kind/title/claim/claim_source/evidence/bullet_sources/notes_locator） |
| `render_record` | `{file:"render_record.json", mode, is_office_render, office_available, office_renderer, office_ok, office_error, environment, previews, slides, pptx_sha256, template_mode, pptx_writer, layout_parts_count, preserved_theme, preserved_media, preserved_parts, notes}`；`render_record.json` 的 `pptx.geometry` 为重叠守卫后的框，`pptx.warnings` 含 `evidence_panel_repositioned_for_body_overlap` 等 |
| `deck` | `{file:"deck.pptx", editable:true, slide_count, notes_count, sha256, size_bytes, template_mode, layouts}`；契约别名 `deck`/`pptx`/`pptx_path`/`deck_file`/`presentation` 等映射到此字段 |
| `version_record` | `{file:"version_record.json", schema, tool_version, deterministic, render_mode, ...}` 或文件引用；`verify --dir` 用其复核产物哈希 |
| `deliverables` | `[{file, role, bytes, sha256}]`；`result.json` 自身条目的 `bytes/sha256` 为 `null` |
| `uncertainty` | `[{code, detail}]`：预览降级、字体替换风险、示意图披露、补充/悬空引用、页数截断/固定页数不足、模板缺失/保留失败回退、契约未映射或缺失文件等 |
| `limitations` | 固定方法/环境边界（抽取式启发式、不重写数字、不抽取图片、版式为估算、备注为脚本化） |
| `changes` | 实际发生的修改：`title_shortened`、`condensed_claim`、`condensed_bullet`、`template_pptx_adapted`、`template_pptx_preserved`、`template_pptx_fallback`、`template_json_missing_fallback`、`paper_inline_text_used`、`paper_auto_discovered`、`pdf_text_tool_used`、`extras_added_for_target` 等 |
| `verification` | `{schema:"slides-paper.verify/1", ok, passed, failed, warned, total, checks[{id,name,status,detail}], failures[]}` |
| `metrics` | 与 `naive_comparison.ours` 相同的指标对象（`slides-paper.metrics/1`） |
| `sources` | `case/paper/template(/template_pptx)` 的文件名、显示路径（绝对路径仅保留文件名）、sha256、解析模式、编码、字符数 |
| `analysis` | `{file:"analysis.json", paper, mainline, evidence_profile, key_quantities, risks}` |
| `naive_comparison` | `{file:"naive_compare.json", ours, naive, notes}` |
| `preview` | 与 `render_record.previews` 相同 |
| `template` | 模板公开信息：`name/source_kind/source_sha256/gaps/fonts/colors/font_risky/font_substitution_risk/required_placeholders/footer_format/density/baseline` |
| `status_detail` | `{degradations, verification_failed}`，解释 `partial` 的原因 |
| `output_contract_report` | `{required_fields, all_present, unmapped, preserved_contract_keys, required_files?, missing_files?}` |

输入 `output_contract` 中除控制键外的附加键会原样复制到 result 顶层（不覆盖已生成的管线核心字段）。

## output_contract 适配规则

1. `required_fields` / `required` / `must_include`（列表，或 `fields` 列表）逐个检查：result 已有同名字段直接保留；别名 `outline` → `slide_outline`、`slides` → `slide_outline`、`evidence` → `evidence_map`、`compare`/`naive` → `naive_comparison`、`previews` → `preview`、`render` → `render_record`、`verification`/`checks` → `verification`、`findings`/`mainline` → `mainline`、`slides_outline`/`outline_json` → `slide_outline`、`audit`/`evidence_map_json` → `evidence_map`、`pptx`/`pptx_path`/`pptx_file`/`deck_file`/`presentation`/`editable_deck`/`output_pptx` → `deck`、`outline_path`/`slides_json` → `slide_outline`、`evidence_path`/`evidence_file` → `evidence_map`、`render_json`/`render_path` → `render_record`、`preview_pdf`/`pdf` → `preview`、`artifacts`/`outputs`/`output_files` → `deliverables`、`stats`/`statistics` → `metrics`、`claims` → `mainline`、`versions`/`version_record`/`version`/`version_json` → `version_record`、`analysis_json`/`analysis_file` → `analysis`、`template_info`/`template_baseline` → `template`；其余字段置 `null`，计入 `output_contract_report.unmapped`，并在 `uncertainty` 追加 `contract_field_unmapped`，不编造内容。
2. `fields` 为字典时，将键值作为默认值写入 result 顶层并记入 `preserved_contract_keys`；`files`/`required_files`/`artifacts`/`deliverables`/`output_files`/`file_outputs`/`attachments` 列表（可在外层或嵌套 `result`/`output` 容器内）逐个核对产物是否存在，缺失项写入 `output_contract_report.missing_files` 与 `uncertainty(contract_file_missing)`。
3. `output_contract` 的其他附加键原样保留；`needs_input` / `failed` 时同样写出完整骨架的 `result.json`，并照常应用 `output_contract` 的必填字段、附加键与要求文件检查（`output_contract_report` 与 `contract_file_missing` 仍如实给出）。

## 自检项 V01–V16（verify）

| ID | 名称 | 判定要点 |
|-|-|-|
| V01 | pptx_package_integrity | zip 完整、所有条目为 XML/rels 且可解析、内部关系目标存在、内容类型与部件齐全、无 inspect 问题 |
| V02 | slide_and_notes_structure | 幻灯片数=备注页数=大纲页数；每页幻灯片 XML 含大纲标题与首条正文文本、备注页 XML 含完整备注文本；`sldId` 数量一致 |
| V03 | speaker_notes_quality | 每页备注长度 ≥ `notes_min_chars`，与页面文字三元组重合率 ≤ `notes_max_trigram_dup` |
| V04 | density_limits | 标题/主张/要点显示单位与每页要点条数不超模板密度 |
| V05 | quote_integrity | 所有 `claim_source`、`bullet.source`、证据 caption/mention quote 与归一化原文对应 span 精确一致（无原文时直接 fail，不跳过） |
| V06 | numeric_traceability | 页面文字中的数字+单位逐条出现在该页对应来源引文中 |
| V07 | evidence_map_integrity | 大纲与证据映射逐页一致，`audit` 计数按同一规则复算一致 |
| V08 | schematic_vs_data_guard | `schematic`/`unknown` 图表不得作为主张或数值证据；仅允许 `method_illustration`/`context`/`index` 角色并带披露 |
| V09 | dangling_and_supplementary_refs | 悬空引用与补充材料引用不出现在证据页中，只作为记录与不确定性 |
| V10 | budget_and_title_rules | 页数 ≤ `budget`；若设置了固定目标页数则必须恰等于 `target_slides` 且 `slide_count_satisfied=true`；标题显示单位 ≤ `max_title_units`、页脚含页码且符合模板格式 |
| V11 | template_layout_theme_compliance | pptx 主题字体、页面尺寸、实际主题部件（模板保留路径或记录）与所有版式/母版占位符（title/body/ftr/sldNum，至少一个 title+body/obj 版式）与模板解析结果一致；主题字体元素存在但 `typeface` 为空字符串（如 `<a:ea typeface=''/>`）视为未显式指定，不判失败 |
| V12 | font_substitution_risk_consistency | 不安全字体清单、`font_substitution_risk` 与警告标记在模板、pptx 信息、渲染记录之间一致 |
| V13 | output_privacy_hygiene | 输出目录文本文件与 pptx 部件中无本机盘符路径、家目录路径或邮箱（`paper_normalized.txt`/`paper_index.json` 为原文派生文件，仅检查路径，不因论文原文含邮箱误报） |
| V14 | render_record_honesty | `mode` 属于 `office_pdf/builtin_pdf/html_fallback/none`；`is_office_render`/`office_ok`/`previews` 与实际产物一致；PDF 需通过头部/EOF/页数校验；`builtin_pdf` 不得声称 Office 渲染且必须带非 Office 声明；`html_fallback` 必须存在 HTML 与非 Office 声明 |
| V15 | version_record_integrity | `version_record.json` schema、工具版本、`render_mode` 与渲染记录一致，`outputs` 中 `deck.pptx` sha256 与实际一致，且包含 `evidence_map.md`/`outline.json`/`evidence_map.json`，回填源文件哈希 |
| V16 | overall_verification | V01–V15 无 fail（warn 不算失败） |

## 诚实性约定

- 不编造缺失数据、图表、限制或渲染结果；引用一律是论文归一化文本的精确子串。固定页数不足时不伪造内容，只补可回溯的议程/数值/讨论/备份页并如实披露 `slide_count_target_shortfall`。
- 不声称任何官方评分或官方案例结果；自测数字只来自随附虚构样例。
- 内置 PDF 预览必须声明“不是 Microsoft Office 渲染”，HTML 兜底必须标注非 Office 渲染；`is_office_render=false` 时不得冒充真实 Office 渲染。
