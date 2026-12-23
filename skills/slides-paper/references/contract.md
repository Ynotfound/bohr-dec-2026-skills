# 输出契约与字段映射（slides-paper）

## 命令与退出码

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/slides_paper.py" inspect --paper /input/paper.md
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output
python3 -B "$S/scripts/slides_paper.py" run --case /input/case.json --out /app/output --renderer auto --template-pptx deck.pptx --minutes 10 --max-slides 10 --audience "group meeting" --language auto
python3 -B "$S/scripts/slides_paper.py" verify --dir /app/output
python3 -B "$S/scripts/slides_paper.py" demo --out /tmp/slides-demo
python3 -B "$S/scripts/slides_paper.py" version
```

- `run` / `demo`：stdout 输出紧凑 JSON 摘要（`schema=slides-paper.cli-summary/1`）；退出码 `0` = `complete` 或 `partial`，`2` = `needs_input` / `failed` / 参数错误。
- `verify`：读取输出目录中的 `outline.json`、`evidence_map.json`、`render_record.json`、`paper_index.json`、`paper_normalized.txt` 重跑 V01–V15 并打印结果 JSON，不写任何文件；`0` = 全部 pass（warn 不算失败），`1` = 存在 fail。
- `inspect`：打印论文标题、语言、章节、图表清单（类型/panel/引用次数）、悬空与补充引用、主线角色覆盖；`0` 成功，`2` 输入不可读。
- `--renderer auto|office|pdf|none`：`auto`/`office`/`pdf` 尝试调用本机 LibreOffice（`soffice --headless --convert-to pdf` + `pdftoppm`）；`none` 关闭预览。
- 所有输出 UTF-8 无 BOM、换行 `\n`；pptx zip 条目时间戳固定 `2026-01-01 00:00:00`，docProps 固定 `2026-01-01T00:00:00Z`，重复运行字节一致。

## 输入 case.json

| 键 | 说明 |
|-|-|
| `case_id` / `id` | 原样回填到 `result.case_id`；缺失时取 case 文件名 |
| `paper` | 论文路径：相对 case 所在目录、cwd 或绝对路径；支持 `.md` / `.tex` / `.txt` / `.json`（含 `text` 字段） / `.pdf` |
| `template` | 模板 JSON 对象或 JSON 文件路径；省略时用内置默认版式并记 `template_defaulted` |
| `template_pptx` | 可选，起始 `.pptx` 基线（读取页面尺寸、主题字体/配色、版式占位符） |
| `constraints` | `minutes`、`max_slides`、`audience`、`language`（`auto`/`zh`/`en`） |
| `output_contract` | `required_fields` 列表及任意需原样保留的附加键 |

命令行 `--minutes/--max-slides/--audience/--language/--template-pptx` 覆盖 case 中的同名字段。

## 输出目录文件

| 文件 | 内容 |
|-|-|
| `deck.pptx` | 纯标准库生成的 OOXML 可编辑演示：每页含版式继承的标题/正文/页脚/页码占位符、Claim 与 Claim Marker、证据侧栏（面板底色），每页独立备注页；主题字体/配色来自模板 |
| `outline.json` | 页级大纲：`constraints/density/mainline/pages/changes/warnings/dropped_pages/mainline_gaps`；每页 `id/kind/title/title_full/title_shortened/claim/claim_source/bullets/evidence/notes_parts/notes/notes_stats/footer/warnings` |
| `evidence_map.json` | 图表清单、每页证据条目（caption/mention quote+span）、`dangling_refs`、`supplementary_refs`、`mention_warnings`、`audit` 计数 |
| `paper_index.json` | 归一化文本的解析索引：章节、段落（`start/end/text`）、句子、图表清单、主线、源文件哈希与解析模式 |
| `paper_normalized.txt` | 实际使用的归一化论文文本，供 `verify --dir` 复算 quote/数字 |
| `analysis.json` | 确定性论文分析：`mainline`、`evidence_profile`、`key_quantities`（`value/unit/source/figure_or_table`）、`risks`（`schematic_item` / `supplementary_ref` / `font_substitution_risk` 等） |
| `naive_compare.json` | 与朴素基线在同一分析器下的指标对照：`ours` / `naive` / `notes` |
| `render_record.json` | `mode`（`office_pdf` / `html_fallback` / `none`）、`is_office_render`、`office_available`、`office_renderer`、`office_ok`、`office_error`、`previews{pdf,png,html_fallback}`、`notes`、`pptx{...}`、`template{...}` |
| `preview.html` | 仅在未取得 Office 渲染时生成，页面顶部横幅声明“非 Office 渲染，仅按大纲文本生成”；有 LibreOffice 时改为 `preview.pdf` 与 `preview-*.png` |
| `result.json` | 最终结果对象（见下表） |

## result.json 字段

| 字段 | 说明 |
|-|-|
| `schema` / `version` | `slides-paper.result/1`、`slides-paper/1.0.0` |
| `case_id` / `status` / `summary` | 输入标识、状态、一行摘要（页数、检查通过数、预览模式） |
| `mainline` | 六角色原文条目（`role/sentence_id/para_id/span/quote/section/score`）及 `gaps`、`roles_found` |
| `slide_outline` | `{file:"outline.json", language, budget, minutes, pages[], changes, warnings, dropped_pages, mainline_gaps}`；`pages[]` 含标题、`claim`、`claim_source`、要点（`text/meta/trimmed/source/evidence`）、`evidence`、备注统计、页脚 |
| `evidence_map` | `{file:"evidence_map.json", audit, figures_tables, dangling_refs, supplementary_refs, mention_warnings, normalization}` |
| `render_record` | `{file:"render_record.json", mode, is_office_render, office_available, office_renderer, office_ok, office_error, previews, notes}` |
| `deliverables` | `[{file, role, bytes, sha256}]`；`result.json` 自身条目的 `bytes/sha256` 为 `null` |
| `uncertainty` | `[{code, detail}]`：预览降级、字体替换风险、示意图披露、补充/悬空引用、页数截断、模板缺口、契约未映射字段等 |
| `limitations` | 固定 5 条方法/环境边界（抽取式启发式、不重写数字、不抽取图片、版式为估算、备注为脚本化） |
| `changes` | 实际发生的修改：`title_shortened`、`condensed_claim`、`condensed_bullet`、`template_pptx_adapted`、`template_pptx_fallback` 等 |
| `verification` | `{schema:"slides-paper.verify/1", ok, passed, failed, warned, total, checks[{id,name,status,detail}], failures[]}` |
| `metrics` | 与 `naive_comparison.ours` 相同的指标对象（`slides-paper.metrics/1`） |
| `sources` | `case/paper/template(/template_pptx)` 的文件名、显示路径（绝对路径仅保留文件名）、sha256、解析模式、编码、字符数 |
| `analysis` | `{file:"analysis.json", paper, mainline, evidence_profile, key_quantities, risks}` |
| `naive_comparison` | `{file:"naive_compare.json", ours, naive, notes}` |
| `preview` | 与 `render_record.previews` 相同 |
| `template` | 模板公开信息：`name/source_kind/source_sha256/gaps/fonts/colors/font_risky/font_substitution_risk/required_placeholders/footer_format/density/baseline` |
| `status_detail` | `{degradations, verification_failed}`，解释 `partial` 的原因 |
| `output_contract_report` | `{required_fields, all_present, unmapped, preserved_contract_keys}` |

输入 `output_contract` 中除 `required_fields` 外的键会原样复制到 result 顶层。

## output_contract 适配规则

1. `required_fields`（列表）逐个检查：result 已有同名字段直接保留；别名 `outline` → `slide_outline`、`compare` → `naive_comparison`；其余字段置 `null`，计入 `output_contract_report.unmapped`，并在 `uncertainty` 追加 `contract_field_unmapped`，不编造内容。
2. `output_contract` 的非 `required_fields` 键原样保留，不覆盖管线自身的核心字段（在收集 required 前写入，因此核心字段仍以管线值为准）。
3. `needs_input` / `failed` 时同样写出完整骨架的 `result.json`。

## 自检项 V01–V15（verify）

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
| V10 | budget_and_title_rules | 页数 ≤ `budget`、标题显示单位 ≤ `max_title_units`、页脚含页码且符合模板格式 |
| V11 | template_layout_theme_compliance | pptx 主题字体、页面尺寸、版式占位符（title/body/ftr/sldNum）与模板解析结果一致 |
| V12 | font_substitution_risk_consistency | 不安全字体清单、`font_substitution_risk` 与警告标记在模板、pptx 信息、渲染记录之间一致 |
| V13 | output_privacy_hygiene | 输出目录文本文件与 pptx 部件中无本机盘符路径、家目录路径或邮箱 |
| V14 | render_record_honesty | `mode`/`is_office_render`/`office_available`/`previews` 与实际产物一致；无 PDF 不得声称 Office 渲染 |
| V15 | overall_verification | V01–V14 无 fail（warn 不算失败） |

## 诚实性约定

- 不编造缺失数据、图表、限制或渲染结果；引用一律是论文归一化文本的精确子串。
- 不声称任何官方评分或官方案例结果；自测数字只来自随附虚构样例。
- 预览若为 HTML 兜底必须标注“非 Office 渲染”，`is_office_render=false`，不得冒充 PDF/PNG 真实渲染。
