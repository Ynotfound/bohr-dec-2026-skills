# 输出契约、证据定位与复核

## 1. 输入读取

- 运行环境输入：`/input/case.json`、`task.md` 以及 `task.md`/`case.json` 引用的材料文件。工作目录 `/app/work`，最终结果写入 `/app/output/result.json`（可另附 `review.md`、`facts.json`）。
- 章节标题兼容 References / Bibliography / Reference list / Works cited / Literature cited / 参考文献；这些区块与 `[n]` 开头的条目行不参与关键词提取，避免参考文献标题误触发规则或掩盖本稿报告项。方法区标题兼容 Methods / Materials and Methods / Patients and Methods / Study design / Design, Setting, and Participants / Study population / Methodology / Sample size / Data collection / 资料与方法 / 对象与方法 / 材料与方法 及 `2 Methods`、`II. Methods` 等编号写法；文末声明标题（Declarations / Ethics / Ethical approval / Acknowledgements / Funding / Consent for publication）归入 other 区，仍参与关键词与报告项检查。
- `case.json` 里常出现的稿件字段：`manuscript`、`text`、`paper`、`article`、`content`、`materials`、`files`、`inputs`、`attachments`（字符串、对象或路径列表均可）。脚本自动递归收集；非文本附件会在 `uncertainties` 里列为 `material_gap`，整体 `status` 记为 `partial`。
- `case_id` 优先取 `case_id` / `caseId` / `task_id` 字段，其次顶层 `id`/`uid`/`slug`，最后用输入文件名。结果必须原样保留输入标识。
- `output_contract` 可能出现在任意嵌套层级（键名 `output_contract`、`output_fields`、`required_fields` 等），值可为字段名列表、`{字段: 说明}` 对象、`{"fields": [...]}` 或字符串（字符串只提取含下划线的 snake_case token 或 findings/checklist/status/summary/sources/uncertainties 等常见字段名（常见字段名不区分首字母大小写，`Case ID` 按 `case_id` 识别），不把说明句普通单词当字段）。脚本把这些字段名全部补进 `result.json`：能按名称映射到内部字段的（如 `review_summary`→`summary`、`issues/defects`→`findings`、`limitations`→`uncertainties`、`verdict`→`status`）直接复制，不能映射的置 `null` 并在 `uncertainties` 和 `contract_fields` 中列出，交给 Agent 补写。**Agent 不要删除契约字段。** 若 `task.md` 里另列了必交字段（未出现在 `case.json`），Agent 需手工补进 `result.json` 并写 `change_record`。

## 2. result.json 结构

必含顶层字段（无论契约是否声明）：

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `case_id` | string | 输入案例标识 |
| `status` | string | `issues_found` / `pass` / `to_review` / `partial`（有未解析附件或无正文时为 `partial`） |
| `summary` | string | 一段摘要（发现数、严重度分布、缺陷类型分布、来源数、未解析附件数） |
| `findings` | list | 逐条发现，见下 |
| `checklist` | list | 每个 facet 的检查状态、对应 finding id、说明 |
| `uncertainties` | list | `{kind, status, detail}`；含 `material_gap`、`no_text`、`scope_limit`、`contract_field`、`tool_error` |
| `sources` | list | `{source, chars, lines, sha256_12}`，只写相对来源标签，不写绝对路径 |
| `counts` | object | 发现数、严重度/类型/清单状态计数 |
| `materials` | list | 实际读取的语料来源标签 |
| `change_record` | list | 处理步骤记录（脚本运行、契约字段适配；Agent 修订可追加） |
| `tool` | object | 名称、版本、离线/确定性标记 |
| `contract_fields` | list | 仅当触发契约字段适配时出现：`{field, mapped_to}` |

单条 finding：

```json
{
  "id": "F-03", "rule": "F03", "title": "Reported p (p = 0.003) inconsistent with statistic χ²(1) = 1.92",
  "facet": "fact_check", "face": "事实核验", "kind": "fact_error", "severity": "major",
  "confidence": "high",
  "location": {"source": "case:manuscript", "section": "results", "line": 12,
               "quote": "The event rate comparison gave χ²(1) = 1.92, p = 0.003."},
  "evidence": "reported χ²(1) = 1.92 with p = 0.003; recomputed p = 0.166 (df=1)",
  "revision": "Verify the test statistic, degrees of freedom and p value against the analysis output and correct the inconsistent number."
}
```

字段取值域：`kind ∈ {fact_error, insufficient_evidence, reporting_norm, suggestion}`；`severity ∈ {critical, major, minor, info}`；`confidence ∈ {high, medium, low}`；`facet` 为 rules.md 表中的 9 个值之一。清单 `status ∈ {pass, issue, to_review, not_checked}`（也接受 `issues_found`/`partial`）。

## 3. 证据定位规则

- `location.quote` 必须是原文中**逐字存在**的片段：中文不改全角标点、不合并空格、不翻译、不补省略号。脚本截取行内片段；Agent 手工追加时直接从稿件复制。
- `location.line` 是来源文本内的 1 起始行号，`section` 是识别出的章节名（abstract/introduction/methods/results/discussion/conclusion/limitations/references/body/other）。
- `verify` 重读 `result.json` 与原文，检查：顶层字段、`case_id`、契约字段、finding 字段与取值域、`id` 唯一、引文逐字存在、`revision` 非空、checklist 覆盖 9 个 facet。任何一项失败返回非零并列出问题。
- Agent 手工新增 finding 时：选一个未使用的 `id`（如 `M-01`），`rule` 写 `manual`，`facet/kind/severity/confidence` 按 rules.md，`location` 逐字引原文，`evidence` 写判断依据，`revision` 写可执行的修改建议，并把 `change_record` 追加 `{"step": "n", "action": "manual finding added", "detail": "..."}`。

## 4. 异常处理

| 情况 | 处理 |
| --- | --- |
| `case.json` 不存在 | 非零退出并报告 `case file not found: <文件名>`，不编造内容 |
| `case.json` 解析失败（坏 JSON） | 非零退出并报告 `cannot parse case JSON: <文件名>: <原因>`（不伪装成 partial）；必要时另写 `status: partial` 最小结果并在 `uncertainties` 记录 |
| 无正文文本 | `status: partial`，全部 facet 记 `not_checked`，`uncertainties` 写 `no_text` |
| 只有 PDF 且无文本层 | 先尝试 `pdftotext -layout` / pdf-text-tool / OCR 抽到 `/app/work/*.txt` 再 `--text` 传入；失败则 `status: partial`，`material_gap` 说明，引文检查类规则不运行 |
| 表格/附件为二进制 | 列为 `material_gap`；若能导出文本/CSV 再传入，不猜测数字 |
| OCR 错字、符号丢失（±、χ²、负号） | 用 `inspect` 检查漏抽；无法确认时写 `uncertainties`，不要把抽取失败判成作者错误 |
| 语言混杂 | 正则兼容中英文关键词；漏抽条目由 Agent 人工补读 |
| 分析阶段未预期异常（脚本内部错误） | `run` 不崩溃：仍写出合法 `result.json`（`status: partial`、9 个 facet 全部 `not_checked`、`findings` 为空、`uncertainties` 记 `kind: tool_error`、`change_record` 记 audit aborted），stdout 打印摘要，退出码 0；Agent 依据 `uncertainties` 如实说明未完成项，再按人工复核清单补读。输入文件缺失或坏 JSON 仍以非零退出并给出原因，不伪装成 partial |

## 5. 人工复核清单（Agent 交付前）

1. `verify` 通过；`status` 与材料完整性一致。
2. 每条 finding 的 `severity` 与 `kind` 相称：算术/统计矛盾 → fact_error；未报告 → insufficient_evidence；格式/说明 → reporting_norm；改进建议 → suggestion。
3. `critical` 仅用于结论方向翻转或 CI/p 互斥；不确定时用 `major` + `confidence: medium`。
4. 补做脚本不能做的判断：设计是否回答问题、变量定义与模型是否匹配、引用是否支持原句、结论强度是否超出数据；能给出处就写 finding，否则写 `uncertainties`。
5. 所有 9 个 facet 都有状态；不适用或材料不足写 `not_checked`/`to_review` 并说明原因。若 `task.md` 列出编号检查项或必交字段，逐项在 `findings`、`checklist` 或 `uncertainties` 中留下对应记录，并补齐字段。
6. 不写绝对路径、账号信息或未授权原文；不声称官方得分。
7. 若 `uncertainties` 出现 `tool_error`（脚本降级为 partial）：不要声称已做过规则复算，只保留能逐字引原文的人工发现并写明哪些检查面未完成。
8. 规则报出但语境明显正当的条目（如单侧检验、每组分配数、因果推断方法学措辞）可由 Agent 在 `change_record` 说明后删改，删改后必须重新通过 `verify`。
