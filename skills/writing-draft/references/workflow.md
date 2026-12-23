# 工作流、标记与契约映射

本文件是 `SKILL.md` 的细则。所有脚本离线运行、只依赖 Python 3.10+ 标准库，输出 UTF-8 无 BOM、`\n` 换行、确定性（相同输入逐字节相同）。

## 1. 输入发现

- `case.json`：任意 JSON 结构。`inspect` 递归查找：
  - `case_id`：顶层 `case_id/caseId/id/task_id/sample_id` 或 `meta.case_id`；
  - `output_contract`：键名 `output_contract/outputContract/contract/output_schema/result_schema/required_outputs/deliverables`（最多向下 4 层）。支持三种形状：JSON Schema（`properties` + `required`）、`{字段: 描述}` 字典、`[{name, description, required}]` 列表；
  - 任务文本：键名 `task/instruction/prompt/description/requirements/...` 与契约描述，仅用于章节关键词识别，不作为证据；
  - 材料：其余 JSON 内容按结构遍历。含 `note/text/content/body/caption/...` 文本列的记录列表按文本处理；纯标量字典列表按表格行处理（每行成为 `row` 卡，单元格数值成为 number/stat 卡）；键名为 `references/bibliography/refs/literature/citations` 的列表解析为文献卡。
- 同目录（`/input`）中的 `.md/.txt/.markdown/.csv/.tsv/.json` 会被扫描（排除 `case.json`、`task.md`、`result.json`、隐藏文件）；`--extra FILE` 可追加任意已转成文本的材料。
- 证据卡 ID `E001` 起按遍历顺序分配；数值按出现位置排序。`locator` 记录 JSON 路径（或 `file:名称:para[i]` / `row[i]`）与字符区间，用于逐条回溯。

## 2. notes.json 字段

| 字段 | 作用 |
| --- | --- |
| `contract_values` | output_contract 字段 → 值；值可为任意 JSON，字符串以 `@` 开头的令牌会被替换 |
| `sections_required` | 强制章节列表；每项可写 canonical 名或自定义标题词。缺省时从题面关键词识别（中文/英文），识别不到则不强制 |
| `cite_style` | `numeric`（默认，按首次出现编号）或 `author-year` |
| `gaps` | 追加到 gaps 的字符串或 `{text, section}` |
| `uncertainty` / `needs_human_review` | 追加说明 |
| `changes` | 追加修订记录（dict 或字符串） |
| `ignore_abbreviations` | 追加不检查定义的缩写 |
| `title` / `keywords` | 标题（草稿无 `# ` 时）与关键词 |
| `status` | 覆盖自动状态（complete/partial/needs_review/failed） |

令牌：`@manuscript`（完整 Markdown 稿）、`@abstract`、`@sections`（章节标题列表）、`@references` 与 `@cited_references`（被引文献条目：number/key/label/text/fields/missing_fields）、`@all_references`、`@evidence_map` 与 `@fact_source_map`（精简主张-证据映射：section/claim/evidence/citations/locators）、`@checks`、`@gaps` 与 `@open_questions`、`@sources`、`@uncertainty`、`@needs_human_review`、`@changes`、`@title`、`@case_id`、`@citations`（编号/作者标签对照）。

## 3. 草稿标记

- `[E###]` 或 `[E###,E###]`：本句证据卡。允许 3–4 位数字。
- `[@key]` 或 `[@key1; @key2]`：文献卡键。数字制按首次出现编号为 `[n]`；作者-年份制渲染 `(Zhang & Patel, 2021)`（>2 位作者 `et al.`；缺年份 `n.d.`）。未知键渲染为 `[?key]` 并产生 high 级 `CITATION_UNRESOLVED`。
- `[[GAP: 文本]]`：编译为可见 `[GAP: 文本]`，写入 `gaps`（origin=draft）与 `needs_human_review`。
- 标记按出现顺序附着到所在句子（找不到则最近句子），形成 `evidence_map.json` 的 `claims` 列表；`result.json` 的 `evidence_map` 只保留带 evidence 或 citations 的句子。
- 无 `## References`（或 `## 参考文献`）章节且存在被引文献时，`build` 按引用顺序自动生成参考文献列表；草稿已有该章节则保持原样。文献条目的缺失字段不会补造：缺年份显示 `(n.d.)`，缺 DOI 不写 DOI，并在 `checks.findings` 记 `REFERENCE_FIELD_MISSING`（low）。
- 重建时自动合并 `summary.material_conflicts` 为 `gaps`（origin=material_conflict，含 cards 编号）。

## 4. 自动字段映射（无 notes 显式值时的兜底）

字段名规范化为小写下划线后按序匹配：

1. 含 `case` 且含 `id` → `case_id`
2. `title` / `*_title` → 标题
3. 含 `abstract` → 摘要正文
4. 含 `keyword` → notes.keywords（无则为空，走 missing）
5. 含 `manuscript/draft/paper/article/document/revised/final_text`：含 `path/file` → `"manuscript.md"`；含 `section` → 章节列表；否则 → 完整稿件文本
6. 含 `section/coverage/outline` → 章节标题列表
7. 含 `reference/bibliograph`（且不含 check/status/missing 等）→ 被引文献条目列表
8. 含 `citation` → 引用对照（key/number/label）
9. 含 `evidence/provenance/source_map/fact/claim/trace/mapping` → 证据映射
10. 含 `gap/missing/insufficient/open_question/not_supported/limitation/caveat/unsupported` → gaps
11. 含 `human/review/todo/pending/confirm/question` → needs_human_review
12. 含 `uncertain/confidence` → uncertainty
13. 含 `change/revision/diff/log/edit` → changes
14. 含 `check/valid/audit/qc/consisten/verification/report` → checks
15. 含 `status/state` → status；含 `source` → sources

映射不合适时在 `contract_values` 显式指定即可覆盖。每个字段的填充来源写入 `result.json.contract_fill`；无法映射的字段置 `null` 并追加到 `uncertainty`（`check` 报 `CONTRACT_FIELD_EMPTY`，required 字段为 high）。

## 5. 产物

| 文件 | 内容 |
| --- | --- |
| `manuscript.md` | 干净可编辑稿：标题、章节、自动参考文献、可见 `[GAP: ...]` |
| `result.json` | `case_id`、`status`、契约字段、`sections`、`evidence_map`、`sources`、`checks`、`gaps`、`uncertainty`、`needs_human_review`、`changes`（含标记数/引用数/缺口数，无时间戳）、`contract_fill` |
| `evidence_map.json` | 全量 claims（每句 evidence/citations/gaps）、用到的卡片原文与 locator、引用对照 |
| `check_report.json` | 本次检查的 findings、章节覆盖、数值令牌匹配表、追溯率 |

`status` 规则：存在 high finding → `partial`；存在 medium finding 或有 gaps → `partial`；否则 `complete`。`notes.status` 可覆盖。`check` 对最终 `result.json` 重新执行契约与稿件检查，high 级问题退出码 1。
