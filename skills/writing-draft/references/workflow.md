# 工作流、标记与契约映射

本文件是 `SKILL.md` 的细则。所有脚本离线运行、只依赖 Python 3.10+ 标准库，输出 UTF-8 无 BOM、`\n` 换行、确定性（相同输入逐字节相同）。

## 1. 输入发现

- `case.json`：任意 JSON 结构。`inspect` 递归查找：
  - `case_id`：`case_id/caseId/task_id/taskId/sample_id/sampleId`（最多 3 层），再查 `meta/metadata/case/input/inputs` 内 2 层，最后退回顶层 `id`；
  - `output_contract`：键名 `output_contract/outputContract/contract/output_schema/result_schema/required_outputs/deliverables`（最多向下 4 层）。支持 JSON Schema（`properties` + `required`，区分必填/可选）、`{字段: 描述}` 字典、`[{name, description, required}]` 列表、纯字段名列表，以及 `{fields: {...}}`/`{schema: {...}}` 等单键包装（可同时带 `notes/description` 元信息）；
  - 任务文本：键名 `task/instruction/prompt/description/requirements/...` 与契约描述，仅用于章节关键词识别，不作为证据；
  - 材料：其余 JSON 内容按结构遍历。含 `note/text/content/body/caption/...` 文本列的记录列表按文本处理；纯标量字典列表按表格行处理（每行成为 `row` 卡，单元格数值成为 number/stat 卡）；键名为 `references/bibliography/refs/literature/citations` 的列表或字典解析为文献卡（键可作 `ref_key`，字段别名 `author/date/venue/vol/number` 等会归一化；重复键自动加 `_2` 后缀）。
- 同目录（`/input`）中的材料自动扫描（排除 `case.json`、`task.md`、`result.json`、隐藏文件）：
  - 文本：`.md/.markdown/.txt/.log/.rst/.csv/.tsv/.json`；
  - 文档（标准库解析，无需外部工具）：`.pdf`（Flate/ASCIIHex/ASCII85 流、ObjStm 对象流、字面量/十六进制字符串、ToUnicode CMap 与 Identity-H 双字节字体、TJ 数组）、`.docx`（段落 + 表格行，表格文字不重复计入段落）、`.xlsx`（共享字符串、工作表名、首行表头映射列名）、`.pptx`（幻灯片段落）、`.html/.htm/.xhtml`（去 script/style 标签）；
  - 其他类型（图片、旧版 `.doc/.xls/.ppt`、压缩包、损坏 PDF 等）不解析，但在 `cards`/`inspect` 的 `summary.warnings` 中说明，提示转换后用 `--extra FILE` 纳入。
- 证据卡 ID `E001` 起按遍历顺序分配；数值按出现位置排序。`locator` 记录 JSON 路径与字符区间，或文件内定位：`file:名称:para[i]`（文本段落）、`file:名称:page[i]:para[j]`（PDF）、`file:名称:row[i]`（CSV/DOCX 表格行）、`file:名称:sheet[表名]:row[i]`（XLSX，行卡同时保留 `col=value` 文本）、`file:名称:slide[i]:para[j]`（PPTX）、`file:名称:para[i]`（HTML）。文件名/路径可含空格，按原文件名记录。

## 2. notes.json 字段

| 字段 | 作用 |
| --- | --- |
| `contract_values` | output_contract 字段 → 值；值可为任意 JSON（嵌套 dict/list 也会递归解析令牌），字符串以 `@` 开头的令牌会被替换；不属于契约的键作为额外字段写入 `result.json` |
| `sections_required` | 强制章节列表；每项可写 canonical 名或自定义标题词。缺省时从题面关键词识别（中文/英文），识别不到则不强制 |
| `cite_style` | `numeric`（默认，按首次出现编号）或 `author-year` |
| `gaps` | 追加到 gaps 的字符串或 `{text, section}` |
| `uncertainty` / `needs_human_review` | 追加说明 |
| `changes` | 追加修订记录（dict 或字符串） |
| `ignore_abbreviations` | 追加不检查定义的缩写 |
| `title` / `keywords` | 标题（草稿无 `# ` 时）与关键词 |
| `translation` / `review_notes` | 双语译文或审稿意见等自定义内容，经 `@translation` / `@review_notes` 或同名字段自动映射写出 |
| `status` | 覆盖自动状态（complete/partial/needs_review/failed）；`complete` 在仍有 gaps 或 medium/high 问题时会被降级为 `partial`，有稿件时 `failed` 校正为 `partial` |

令牌：`@manuscript`（完整 Markdown 稿）、`@abstract`、`@sections`（章节标题列表）、`@references` 与 `@cited_references`（被引文献条目：number/key/label/text/fields/missing_fields）、`@all_references`、`@evidence_map` 与 `@fact_source_map`（精简主张-证据映射：section/claim/evidence/citations/locators[/numbers/gaps]）、`@checks`、`@gaps` 与 `@open_questions`、`@gaps_text`（纯文本缺口列表）、`@sources`、`@uncertainty`、`@needs_human_review`、`@changes`、`@title`、`@case_id`、`@keywords`、`@translation`、`@review_notes`、`@word_count`（稿件词数）、`@citations`（编号/作者标签对照）、`@section:<canonical>`（该章节编译后的正文，如 `@section:results`、`@section:data_availability`）。`notes-init` 可为契约字段生成建议令牌。

## 3. 草稿标记

- `[E###]` 或 `[E###,E###]`：本句证据卡，允许 3–4 位数字；简写 `[E9]`、`[E12]` 规格化为 `E009`/`E012`。
- `[@key]` 或 `[@key1; @key2]`：文献卡键。数字制按首次出现编号为 `[n]`；作者-年份制渲染 `(Zhang & Patel, 2021)`（作者串可用 `;`/`and`/`&` 分隔；>2 位作者 `et al.`；缺年份 `n.d.`）。未知键渲染为 `[?key]` 并产生 high 级 `CITATION_UNRESOLVED`。
- `[[GAP: 文本]]`、`[[GAP 文本]]` 或 `[[GAP]]`：编译为可见 `[GAP: 文本]`（空文本为 `[GAP: to be confirmed]`），写入 `gaps`（origin=draft）与 `needs_human_review`。
- 标记按出现顺序附着到所在句子（找不到则最近句子），形成 `evidence_map.json` 的 `claims` 列表；`result.json` 的 `evidence_map` 只保留带 evidence 或 citations 的句子，每条附 `locators`（`来源#卡号=数值`）与 `numbers`（句中数字→匹配卡 ID）。
- 无 `## References`（或 `## 参考文献`）章节且存在被引文献时，`build` 按引用顺序自动生成参考文献列表；草稿已有该章节则保持原样。文献条目的缺失字段不会补造：缺年份显示 `(n.d.)`，缺 DOI 不写 DOI，不出现双句点；并在 `checks.findings` 记 `REFERENCE_FIELD_MISSING`（low）。
- 重建时自动合并 `summary.material_conflicts` 为 `gaps`（origin=material_conflict，含 cards 编号）。
- `brief` 子命令把 cards 压成写作提纲：契约字段（含建议令牌）、检测到的必需章节、数值卡（id/值/单位/语境/来源）、段落/图注/行卡、文献（含缺失字段与 `[@key]` 写法）、材料冲突与 warnings。

## 4. 自动字段映射（无 notes 显式值时的兜底）

字段名规范化为小写下划线后按序匹配（契约字段与 `contract_values` 额外键都会填充）：

1. 含 `case` 且含 `id` → `case_id`
2. `title` / `*_title` → 标题
3. 含 `abstract`（且不含 graphical）→ 摘要正文
4. 含 `keyword` → `notes.keywords`（无则 missing）
5. 含 `translat` / `bilingual` → `notes.translation`
6. `word_count` / 含 `word`+`count` → 稿件词数（整数）
7. 含 `review_comment/review_note/critique/reviewer` → `notes.review_notes`
8. 含 `manuscript/draft/paper/article/document/revised/final_text`（且不含 status/state/count/check/review/issue/gap）：含 `path/file` → `"manuscript.md"`；含 `section` → 章节列表；否则 → 完整稿件文本
9. 含 `section/coverage/outline` → 章节标题列表
10. 含 `reference/bibliograph`（且不含 check/status/audit/missing 等）→ 被引文献条目列表；含检查类词 → checks
11. 含 `citation` → 引用对照（key/number/label）
12. 含 `evidence/provenance/source_map/fact/claim/trace/mapping` → 证据映射
13. 含 `gap/open_question/not_supported/caveat/unsupported/missing` → gaps
14. 含 `limitation` → limitations 章节正文（无则 gaps）
15. 含 `human/review/todo/pending/confirm/question` → needs_human_review
16. 含 `uncertain/confidence` → uncertainty
17. 含 `change/revision/diff/log/edit` → changes
18. 含 `check/valid/audit/qc/consisten/verification/report` → checks
19. 词元含 `status/state` → status；含 `source` → sources
20. 字段名整体对应章节（下划线视作空格）且该章节存在正文：`data_availability/funding/author_contributions/conflict_of_interest/ethics/acknowledgements/limitations/keywords/supplementary/abstract/introduction/methods/results/discussion/conclusion/references` → 对应章节正文（`auto:section:<key>`）

映射不合适时在 `contract_values` 显式指定即可覆盖。每个字段的填充来源写入 `result.json.contract_fill`；必填字段无法映射时置 `null` 并追加到 `uncertainty`（`check` 报 `CONTRACT_FIELD_EMPTY` high），可选字段留空为 `null` 且只记 low、不写入 uncertainty。

## 5. 产物

| 文件 | 内容 |
| --- | --- |
| `manuscript.md` | 干净可编辑稿：标题、章节、自动参考文献、可见 `[GAP: ...]` |
| `result.json` | `case_id`、`status`、契约字段、`sections`、`evidence_map`、`sources`、`checks`、`gaps`、`uncertainty`、`needs_human_review`、`changes`（含标记数/引用数/缺口数/状态校正说明，无时间戳）、`contract_fill` |
| `evidence_map.json` | 全量 claims（每句 evidence/citations/gaps）、用到的卡片原文与 locator、引用对照 |
| `check_report.json` | 本次检查的 findings、章节覆盖、数值令牌匹配表、追溯率 |

`status` 规则：存在 high finding → `partial`；存在 medium finding 或有 gaps → `partial`；否则 `complete`。`notes.status` 可覆盖，但 `complete` 与证据状态冲突会被降级并在 `changes` 留痕。`check` 对最终 `result.json` 重新执行契约与稿件检查，high 级问题退出码 1。
