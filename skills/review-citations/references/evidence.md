# 证据、定位与人工增补规范

本文件说明 `review-citations` 中“证据如何落到原文”的全部约定：定位串格式、`loc` 对象、证据条目、`quote_sha256`、来源文本类型、合成定位（缺失项）、以及 `--extra` 增补/排除/字段设置的 JSON 结构。`verify` 会按这些规则逐条回查；任何不符合约定的条目都会被报错。

## 1. 定位串（`locator`）与 `loc` 对象

稿件句子的标准定位串格式：

```
<文件名> §<章节标题> ¶<段落号> S<句号> L<行号> [<char_start>-<char_end>]
```

- `§` 后是章节标题（如 `Abstract`、`Introduction`、`Methods`、`Results`、`Discussion`、`Conclusion`、`References` 或中文 `摘要`/`方法`/`结果`/`讨论`/`参考文献`）；无章节时为 `Body`。
- `¶` 是 1 起始的段落序号（在该文档内按段落递增），`S` 是段落内 1 起始的句子序号，`L` 是 1 起始的行号；某字段不适用时省略对应片段。
- `[char_start-char_end]` 是**原始文档文本**（UTF-8 解码、换行统一为 `\n` 后）的 Python 字符下标半开区间，`text[char_start:char_end]` 必须逐字等于 `quote`（首尾空白也计入）。
- 例：`synthetic_paper.md §Introduction ¶2 S4 L7 [860-946]`。

`loc` 是与定位串对应的结构化对象：

```json
{
  "doc": "synthetic_paper.md",
  "section": "Introduction",
  "section_kind": "introduction",
  "paragraph": 2,
  "sentence": 4,
  "line": 7,
  "char_start": 860,
  "char_end": 946,
  "locator": "synthetic_paper.md §Introduction ¶2 S4 L7 [860-946]"
}
```

来源文本的定位串为 `source:<source_id> [<char_start>-<char_end>]`，`loc` 含 `doc: "source:<id>"`、`source_id`、`section: "source_text"`、`section_kind: "source"`、`char_start`/`char_end`。来源证据要求 `quote in source.text`（逐字子串）。

缺失类条目的合成定位：当 finding 描述“稿件缺少某声明/局限性段落”时没有可摘录原句，使用 `{"synthetic": true, "char_start": 0, "char_end": 0, "quote": ""}`，定位串形如 `<文件> §(missing declaration) [0-0]` 或 `<文件> §(missing limitations) [0-0]`。**合成定位只能用于 `verified: false` 的证据或空 `quote` 的 finding 本身，不能用于 `verified: true` 的摘录。** 引擎在生成 `kind: reference` 证据前会检查参考文献条目的定位是否合成；若为合成定位则省略该证据，不会写出带合成定位的 `verified: true` 条目。

表格定位：`<文件> Table <序号> (lines <起>-<止>)`，并在 `numeric_checks` 的检查项中附带相应原文摘录/单元格说明。

## 2. 证据条目（`evidence` 数组）

每条 finding、每个 citation link、每个 claim 的 `support.links_detail` 都带 `evidence` 列表；每项结构：

```json
{
  "kind": "source",
  "locator": "source:S1 [0-93]",
  "loc": {"doc": "source:S1", "source_id": "S1", "section": "source_text", "char_start": 0, "char_end": 93, "locator": "source:S1 [0-93]"},
  "quote": "In a mouse model of syndrome Q, ZX-17 reduced tumor growth and may modulate immune signaling.",
  "quote_sha256": "69818bcd056abeb79ffb653c3bacb80b2261303ebb064c373d05af1396e66642",
  "verified": true,
  "source_id": "S1",
  "note": "judged against cited_source"
}
```

- `kind`：`manuscript`（稿件/材料文档原句）、`source`（来源文本原句）、`metadata`（来源/参考文献元数据：撤稿、更正、预印本、仅元数据说明，以及 `D07`/`D08` 中来源记录的年份/DOI/卷/期/页码/标题值）、`reference`（参考文献条目原文摘录；`verified: true` 时必须是参考文献条目中的逐字片段且定位非合成）。`doc`/`document` 作为 `--extra` 输入别名等同于 `manuscript`。
- `quote_sha256`：`quote` 的 UTF-8 字节的 SHA-256 十六进制（`hashlib.sha256(quote.encode("utf-8")).hexdigest()`）。`verify` 会重算并比对；空串的哈希是 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`。
- `verified: true`：只允许 `kind` 为 `manuscript`/`source`（或等价文档证据），且 `quote` 必须逐字出现在对应位置：`source` 需 `quote in source.text`；`manuscript` 需 `docs[doc].text[char_start:char_end] == quote` 且 `quote` 非空；`metadata` 不允许 `verified: true`。`verify` 会把这些条目数与 quote 内容重新核对。
- `verified: false`：用于 `metadata` 证据（来源标题/年份/DOI/撤稿状态/更正/预印本等元数据，或仅有元数据时的说明）。`quote` 可以是元数据摘要文本或 `(metadata only)`；不得把未验证内容伪装成 `verified: true`。`metadata` 证据在 `D07`/`D08` 中会列出 `volume`/`issue`/`pages` 等来源记录字段值，并固定 `verified: false`。
- `source_id` / `ref_id` 可选，用于标明证据来源或参考文献；`note` 为可选说明。
- `reference_checks` 行本身不带 `evidence` 数组；当某行 `status: mismatch` 触发 `D07`/`D08` 时，对应 finding 的 `evidence` 会包含（定位非合成时的）`kind: reference, verified: true` 逐字条目摘录，以及 `kind: metadata, verified: false` 的来源记录元数据（`quote` 含卷/期/页码等对照值）。`reference`/`metadata` 证据一律不得用合成定位冒充 `verified: true`；若参考文献条目定位为合成定位，只保留来源元数据证据（`verified: false`）。

## 3. 来源（`sources`）与文本类型

`case.json` 中的 `sources` 会被规范化为可识别字段：`source_id`（别名 `id`/`sid`/`source`/`key`/`label`）、`title`、`authors`、`year`、`venue`、`volume`、`issue`、`pages`、`doi`、`arxiv`、`pmid`、`url`、`status`、`type`/`source_type`、`peer_reviewed`、`retracted`、`correction`/`erratum`/`corrigendum`/`expression_of_concern`、`work_id`、`version`、`ref_hint`（别名 `ref_id`/`ref`/`reference`/`reference_number`/`number` 等）、`locator`、`note`、`abstract`、`text`（别名 `passage`/`excerpt`/`content`/`fulltext`/`full_text`/`quote`/`body`/`evidence`）。

- **全文文本**：存在非空的 `text` 字段 → `text_kind: "passage"`，可用于 `verified: true` 的来源证据。
- **仅摘要**：没有 `text` 但有 `abstract` → `text_kind: "abstract"`，`sources[].text` 使用摘要文本；link 会标 `abstract_only` 并产生 `E03`（`needs_review`）。
- **仅元数据**：两者都没有 → `text_kind: "none"`，相关 link 只能得 `undetermined` + `E01`（如果来源记录存在但无文本）或 `E02`（如果根本没有来源记录）。
- **多版本来源**：`sources` 条目可带 `versions: [...]`，每个版本会自动展开为独立来源 ID（如 `S2a`、`S2b`），并保留 `work_id`/`version`/`doi`/`arxiv`/`type`/`text` 等字段用于版本分组与权威版本选择。

## 4. `--extra` 人工复核文件格式

`--extra` 接受 JSON 文件，顶层对象支持四个键：`add`、`exclude`、`set_fields`、`notes`。

### 4.1 `add`：增补 finding

```json
{
  "add": [{
    "rule_id": "MANUAL",
    "facet": "argument_chain",
    "problem_type": "insufficient_evidence",
    "severity": "major",
    "title": "Conclusion introduces a therapy recommendation not tested by the study",
    "reason": "判断依据，说明与原文哪一句矛盾/超出证据范围",
    "suggestion": "可操作的修改建议",
    "quote": "it should replace current therapy",
    "doc": "synthetic_paper.md",
    "requires_review": false,
    "confidence": "medium",
    "status": "issue",
    "evidence": [
      {"kind": "manuscript", "quote": "No control group was included; all analyses compare follow-up values with baseline within the same individuals."},
      {"kind": "source", "source_id": "S1", "quote": "In a mouse model of syndrome Q, ZX-17 reduced tumor growth and may modulate immune signaling."},
      {"kind": "metadata", "source_id": "S7", "note": "retraction metadata"}
    ]
  }]
}
```

字段规则：
- `rule_id` 默认 `"MANUAL"`，可自定义便于追踪的 ID；`facet` 必须是六个标准 facet 之一（也接受常见别名如 `citation support`、`method design`、`statistical report`、`argument chain`、`academic norm`、`factual claim` 及中文 `事实核验`/`引用支持`/`方法设计`/`统计报告`/`论证链`/`学术规范` 等，无法识别时报输入错误）；`problem_type` 与 `severity` 接受标准值及别名（如 `error`→`fact_error`、`normative`→`normative_issue`、`advisory`→`suggestion`；严重度 `high`/`severe`→`critical`、`medium`/`moderate`→`major`、`low`→`minor`、`advisory`/`note`→`info`）；`status` 必须为 `issue|needs_review|pass|not_checked`，默认 `issue`（`requires_review=true` 时默认 `needs_review`）。
- `title` 与 `reason` 必填。`suggestion` 建议填写。
- `quote` 必须**逐字**出现在某个输入文档（稿件或材料）中；可用 `doc` 指定文档名消歧，若出现在多处则用第一处并在 `notes` 里记录命中次数。找不到逐字匹配时 `run` 以退出码 2 报错并打印找不到的片段，**不会**写入一个伪造定位。
- 若确实没有可摘录的原句（例如描述“缺失某声明”），可传 `"synthetic_loc": {"doc": "...", "section": "...", "section_kind": "body", "synthetic": true}` 且 `quote` 留空，定位串为 `<doc> §<section> [0-0]`。
- `evidence` 每项：
  - `kind: "manuscript"`（或 `"doc"`/`"document"`）：`quote` 必须逐字出现在输入文档中，由引擎自动计算 `loc` 与 `verified: true`；找不到则报错。
  - `kind: "source"`：`source_id` 必须存在，`quote` 必须是该来源 `text` 的逐字子串，自动计算偏移与 `verified: true`；否则报错。
  - `kind: "metadata"` 或 `"verified": false`：保留为元数据证据（`verified: false`），可带 `source_id`/`ref_id`/`note`。
- `claim_id` / `ref_id` 可选，用于关联已有主张或参考文献。
- 新增 finding 会参与排序和 ID 分配（`Fxxx`），`summary`、`by_facet`、`by_severity` 等会重新计算并再次 `verify`；`change_records` 记录 `extra_added`。

### 4.2 `exclude`：排除误报

```json
{
  "exclude": [
    {"rule_id": "N02", "title_contains": "Code availability"},
    {"rule_id": "A07"},
    {"rule_id": "T13", "claim_id": "CL012", "quote_contains": "85%"},
    {"rule_id": "S05", "locator_contains": "Discussion"}
  ]
}
```

匹配条件（全部给出时取 AND，`quote_contains`/`title_contains` 可为字符串或字符串数组，命中任意一个即可）：
- `finding_id`：按最终分配前的内部键匹配（一般只在知道 ID 时使用；建议优先用规则+标题/引文条件）；
- `rule_id`：规则 ID 必须相同；
- `claim_id`：关联主张 ID；
- `quote_contains`：在 `quote`/`title`/`reason`/`claim` 拼接文本中做子串匹配；
- `locator_contains`：定位串子串匹配；
- `title_contains`：标题子串匹配。
至少需要给出 `finding_id` 或 `rule_id` 之一，否则该条目被忽略。被排除条数写入 `change_records[].extra_excluded` 与 `run_log.notes`。

### 4.3 `set_fields` 与 `notes`

- `set_fields`：对象，用于填写 `output_contract` 中脚本不认识的**自定义字段**（例如 `reviewer_note`、`sign_off`）。受保护字段（`case_id`、`status`、`summary`、`findings`、`claims`、`citation_links`、`references`、`sources`、`change_records`、`method`、`run_log`）会被忽略并在 `notes` 中记录；其余计算字段（`support_table`、`numeric_checks`、`norm_checks`、`uncertainties`、`not_checked` 等）虽可被覆盖但会破坏一致性并被 `verify` 拒绝，**不要**用 `set_fields` 修改它们。`set_fields` 在 `fill_contract` 自动派生之前应用、在最终 `verify` 之前生效：自定义字段既可显式填值（映射记 `already_present`），也可覆盖 `contract_mapping` 中 `derived:*` 的自动派生值（`output_contract` 未识别字段默认自动派生、不再留 `null`，规则见 `references/output-contract.md`）。更新 `status` 或内容请通过真实结果与 `--extra add/exclude` 调整。
- `notes`：字符串数组，会并入 `run_log.notes` 与 `change_records[].notes`，用于记录人工复核理由（例如为什么排除某条规则、是否补查了 PDF）。

## 5. `--suppress` 与草稿

- `--suppress C01,N02`：在形成 findings 后移除指定 `rule_id` 的 findings，并把被压制的规则写入 `change_records[].suppressed_rules` 与 `run_log.notes`。仅用于已确认该规则在本案例必然误报且无法用更精确的 `exclude` 条件时；正式提交前应确保理由写入 `notes`。被压制规则的 `numeric_checks`/`norm_checks` 记录仍保留。
- `--draft`：提前保存诚实快照，`status` 置为 `partial`、`method.mode` 为 `draft`；`change_records` 记录 `mode: "draft"`。之后运行完整命令（不带 `--draft`）会生成 `mode: "full"` 的新修订并替换结果；不要将 draft 结果作为最终交付。

## 6. 常见错误与修复

| 现象 | 原因 | 修复 |
|---|---|---|
| `run` 退出码 2，`quote not found verbatim in input documents` | `extra.json` 里的 `quote` 不是逐字原文（改写了标点/省略号/大小写） | 从 `report.md` 或真实稿件中复制精确子串；省略号请用原文中的真实字符或截取不含省略号的连续片段 |
| `verify` 报 `evidence quote does not equal manuscript span` | 手改 `result.json` 后偏移未同步，或用了另一文档的偏移 | 不要手改 `result.json`；用 `--extra` 重新生成；或重新运行 `run --fresh` |
| `verify` 报 `contract field is null` | 手改结果把契约字段置为 `null`（未识别字段正常会自动 `derived:*` 派生，不会留空） | 用 `--extra` 的 `set_fields` 填值，或重跑 `run --fresh` 让 `fill_contract` 重新派生 |
| `verify` 报 `summary.X does not match recomputed value` | 手改了 findings/claims/links 列表 | 重新运行 `run` 生成；不要手改列表 |
| `verify` 报 `case_id mismatch` | `case.json` 被替换或手改了结果 | 用当前真实输入重跑 `run --fresh` |
| PDF 内容为空 / `pdf_text_unavailable` | 环境无 `pdftotext`/PDF 库，或是扫描版 PDF | 尝试环境已有 PDF 工具转文本后 `--with-dir` 传入；若无法抽取，保留 `not_checked` 并在最终说明中如实报告 |

## 7. 为什么采用“逐字证据 + 哈希 + 双遍校验”

1. **可复核**：复核者只需按 `locator` 打开原文或用 `char_start:char_end` 切片即可核对 `quote`；`quote_sha256` 让复制/编辑后的摘录可被立即比对。
2. **抗伪造**：脚本只生成经过程序校验的逐字摘录；`--extra` 的人工摘录也要先过逐字检查。任何手改造成的偏移/哈希不一致都会被 `verify` 捕获。
3. **诚实边界**：仅元数据、摘要、缺失声明、PDF 不可读等情况都有专门的状态与 `not_checked`/`uncertainties` 记录，不把“无法确认”伪装成“确认有问题”或“确认没问题”。
