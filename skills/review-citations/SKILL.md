---
name: review-citations
description: "论文引文与事实主张核查：对科研论文全文做可复核的审查，提取参考文献与正文引用并做编号/作者-年份对齐，拆解事实主张，核查引文支持度（支持/部分支持/不支持/无法判定）、来源版本与撤稿/更正、参考文献元数据（卷/期/页码/DOI/标题-标识符一致性）、跨章节数值与统计一致性、方法设计、论证链与学术规范，输出带原文定位、摘录、SHA-256 与核对证据的结构化 result.json。Use when asked to check citations, reference-claim alignment, factual claims, numeric consistency, or academic norms in a research paper (citation verification, claim support, fact checking, peer-review audit)."
---

# review-citations：论文引文与事实主张核查

本 Skill 把一个离线、确定性、纯 Python 标准库的审查器交给执行 Agent：读取真实输入材料（`case.json`、`task.md` 以及附带的 PDF/文本/来源材料的文本），自动完成参考文献解析、正文引用对齐、参考文献元数据核对、主张拆解、引用支持判定、数值与统计一致性检查、方法/论证/规范核查，最后写出符合 `output_contract` 的 `/app/output/result.json`（同时生成 `report.md`、`report.html`、`verification.json`、`audit.json`）。

核心原则：**结论必须能落回原文**。每条 finding 和 citation link 都带可回查的定位串、逐字摘录与 `quote_sha256`；文本证据在写入前逐字校验；没有来源全文时只做元数据层面的说明并标 `undetermined`，不编造引文内容、数据或结论。脚本不是“判官”，而是可复核的证据整理器：不确定的条目会标 `needs_review` 或列入 `uncertainties` / `not_checked`。

## 适用场景与输入

- 输入约定（Harbor 运行时）：`/input/case.json`、`/input/task.md`；工作目录 `/app/work`；输出到 `/app/output`。实际输入文件和原论文是唯一事实依据，**不要根据文件名或领域标签猜内容**。
- 常见 `case.json` 形态：`manuscript`（字符串或 `{filename,text}`/`{filename,path}`）、`paper`/`documents`（多文档）、`sources`（来源列表，可含 `text`/`abstract`/`doi`/`arxiv`/`pmid`/`retracted`/`corrected`/`preprint`/`venue` 等）、`references`（结构化或原始文本块）、`claims`（待核主张）、`rubric`/`task`/`task_description`、`output_contract`。键名有多种常见变体，脚本会自动识别（`inspect` 可查看识别结果）。
- PDF 会在环境有 `pdftotext` 或 `pypdf`/`PyPDF2`/`fitz`/`pdfminer` 时抽取文本；都没有时会给出可读告警并把该文件标为 `not_checked`（`reason: pdf_text_unavailable`），不会让任务崩溃。若 Agent 自己能把 PDF 转成文本，可写到工作目录后用 `--with-dir` 作为额外材料传入。
- 无网络、无外部数据库：脚本不解析 DOI、不联网查撤稿库；只依据 `case.json` 与随附材料中的元数据与文本。来源版本、撤稿/更正、预印本等判断均以输入里的字段为准。

## 标准流程（按顺序执行）

设 `SKILL=/skills/weekly-skill`，输出目录 `OUT=/app/output`（自行创建亦可，脚本会创建）。

1. **先读真实材料，不假设。**
   ```sh
   python -B -X utf8 $SKILL/scripts/review_citations.py inspect /input/case.json --task /input/task.md
   ```
   查看文档、来源、契约字段、`rubric_requested_facets`、告警与输入级 `not_checked`。若输入目录还带其他文件（PDF/TXT 等），也可以直接传目录：`inspect /input`（会自动找 `case.json` 与 `task.md`，扫描目录内材料）。需要追加材料目录时重复 `--with-dir DIR`。确认 PDF 是否真的抽出了文本、来源是否有全文文本、`output_contract` 有哪些字段。

2. **尽早落盘诚实草稿（可选但推荐）。**
   ```sh
   python -B -X utf8 $SKILL/scripts/review_citations.py run /input/case.json --task /input/task.md \
     --out $OUT --draft --fresh
   ```
   `--draft` 会把 `status` 标为 `partial`，表示这是未完成快照；之后用完整运行替换。

3. **完整运行。**
   ```sh
   python -B -X utf8 $SKILL/scripts/review_citations.py run /input/case.json --task /input/task.md \
     --out $OUT --fresh
   ```
   输出摘要会打印 finding 数、严重度分布、主张与 verdict 统计、数值/规范/参考文献元数据检查、verification 状态。退出码：`0` 成功且自查通过（若主流程意外异常，仍会写出 `status: partial` 的诚实 `result.json` 并打印 `WARNING`，见“边界与异常处置”）；`1` verification 未通过或写出失败；`2` 输入错误（文件不存在、JSON 不合法、`--extra` 引文不在原文等，stderr 有可读诊断）。

4. **人工复核（Agent 的增值步骤，只做“有原文依据”的编辑）。**
   运行结果来自确定性规则，可能漏掉需要语义判断的问题（例如论证跳跃、与未引用常识矛盾的表述、来源只支持主张的一部分但用词差异较大）。Agent 应阅读 `report.md` 与真实论文/来源文本后，用 `--extra extra.json` 增补、去误报或覆盖/填写契约字段：
   ```json
   {
     "add": [{
       "rule_id": "MANUAL",
       "facet": "argument_chain",
       "problem_type": "insufficient_evidence",
       "severity": "major",
       "title": "简短标题",
       "reason": "判断依据（引用原文中的具体内容，不编造来源）",
       "suggestion": "可操作修改建议",
       "quote": "必须逐字出现在稿件或来源中的原句片段",
       "evidence": [{"kind": "manuscript", "quote": "另一处逐字摘录"}]
     }],
     "exclude": [{"rule_id": "N02", "title_contains": "Code availability"}],
     "set_fields": {"reviewer_note": "填写或覆盖 output_contract 中的自定义/派生字段"},
     "notes": ["本轮人工复核说明"]
   }
   ```
   规则：`quote`/证据摘录必须逐字来自输入材料，否则 `run` 会以退出码 2 拒绝并指出找不到的片段；禁止把记忆中的文献、常识或“应该是”的数字写进 `quote`；`exclude` 只在确认是误报或超出题目范围时使用；不得删除/篡改其他 finding 的原文摘录。`add` 的可用字段见 `references/evidence.md`。修改后重新运行完整命令并带 `--extra`，脚本会在 `change_records` 中记录 `extra_added`/`extra_excluded`/`notes`。

5. **核对修订与确定性。** 同一输入重复运行（不带 `--extra`、`--suppress`、`--draft`）不会产生新的修订记录，`result.json` 字节级一致。若运行过草稿或旧版本，`change_records` 保留历次修订摘要；最终结果的 `change_records` 至少包含本次运行。需要压制已知误报规则时用 `--suppress C01,N02`（会写入 `suppressed_rules`，慎用，且需在 `notes` 里说明理由）。

6. **强制自查。**
   ```sh
   python -B -X utf8 $SKILL/scripts/review_citations.py verify $OUT/result.json /input/case.json --task /input/task.md
   ```
   `verify` 会重新读取输入并校验：`case_id` 与输入一致；`status` 合法；默认字段与 `output_contract` 字段齐全且非空；`summary` 各计数与列表重算一致；finding/link/claim 的枚举合法、ID 唯一；每条 `verified: true` 的摘录确实逐字出现在对应当前文档或来源文本中且 `quote_sha256` 一致；定位串与引用一致；引文 link 的 `verdict_label` 与 `verdict` 一致；`reference_checks` 每行结构、枚举、`ref_id`/`source_id` 引用合法；每个契约字段非空且 `contract_mapping` 记录其来源（`already_present`/`aliased`/`derived:*`）。任何错误都必须修复后重跑；只有 `verification: OK` 的结果才可作为最终交付。

7. **交付前确认。** `$OUT/result.json` 存在且包含全部契约字段与 `case_id`；`$OUT/report.md` 可供人工阅读；`verification.json` 为 OK；如有未检查项、来源仅元数据、PDF 未抽取或范围外问题，它们应出现在 `uncertainties` 或 `not_checked` 中，而不是被猜成 finding 或悄悄省略。

## 命令速查

所有命令以 `python -B -X utf8 $SKILL/scripts/review_citations.py ...` 运行（`-B` 防止生成缓存文件；脚本本身也设置了 `sys.dont_write_bytecode`）。

| 命令 | 用途 |
|---|---|
| `inspect <case.json\|dir> [--task T] [--with-dir D]... [--json]` | 读取并汇报真实输入：文档角色/编码/字符数、来源、契约字段、请求的 facet、警告与 `not_checked` |
| `run <case.json\|dir> --out OUT [--task T] [--with-dir D]... [--extra F] [--suppress R1,R2] [--draft] [--fresh]` | 主流程：审查并写出 `result.json`/`report.md`/`report.html`/`verification.json`/`audit.json` |
| `verify <result.json> <case.json\|dir> [--task T] [--with-dir D]...` | 独立复核结果是否与输入一致、证据是否逐字可查 |
| `compare <case.json> --labels labels.json --out OUT` | 在带人工标签的自造样例上比较 `naive_numbering` / `numeric_only` / `full` 三档流程（仅用于自测与展示，正式案例无标签） |
| `demo <outdir> [--force]` | 用内置的**虚构**合成样例端到端演示并打印三档对照 |

`run` 的 `--fresh` 表示忽略输出目录中旧的 `result.json` 重新开始；不带 `--fresh` 时会读取旧结果并在 `change_records` 中记录修订差异。运行中不会读取或写入网络；输出全部为 UTF-8（无 BOM）、`\n` 换行、稳定排序，不含运行时间戳（`audit.json` 仅记录输入文件哈希与版本信息），因此同一输入两次运行字节一致。

## 输出契约

`result.json` 总是包含核心字段（`case_id`、`status`、`summary`、`findings`、`claims`、`citation_links`、`support_table`、`references`、`sources`、`version_groups`、`numeric_checks`、`norm_checks`、`reference_checks`、`uncertainties`、`not_checked`、`method`、`run_log`、`change_records`），并保证 `case.json` 的 `output_contract` 列出的每个字段都存在且非空。已知别名（如 `issues`→`findings`、`verdicts`/`citation_verification`→`support_table`/`citation_links`、`norms`→`norm_checks`、`methodology`→`method`）会自动补出等价字段；没有别名的契约字段也不再留空：`fill_contract` 会用已完成的结果自动派生（`evidence*`/`*locator*`/`*quote*`→逐条证据行，`revision*`/`recommend*`/`suggest*`→逐条修改建议行，`facet*`/`coverage`/`checklist`→按六个 facet 汇总，`typed_findings*`→按 `problem_type` 分组，`*summary*`/`*status*`/`*method*`/`*log*` 等回落到对应标准字段，其余落到只含说明与计数的诚实占位对象），`contract_mapping` 记 `derived:<kind>` 并在 `run_log.notes` 说明；`extra.json` 的 `set_fields` 在自动派生之前应用，可覆盖任意派生值。字段规范与枚举见 `references/output-contract.md`。

`status` 取值：`issues_found`（发现至少一个非建议性的实质问题）、`needs_review`（没有已确认的实质问题，但有待人工复核项或存在不确定性的建议项）、`pass`（检查完成、稿件结构完整且未发现实质/待复核问题，允许仅有建议性信息项）、`partial`（草稿、输入缺失/不可解析、只提供摘录或大范围未检查导致结论不完整）。缺失数据不得用推测补齐：缺来源全文→每条 citation link 各出一条 `E01`/`E02` finding（附文献标题/期刊/DOI，状态 `needs_review` 且 `requires_review`），link 判 `undetermined` 并在 `notes` 记 `metadata_only`/`no_source_record`；缺章节/摘录过短→相关规范项进 `not_checked` 而非硬报 `N01`–`N06`；PDF 抽不出文本→`not_checked` + `run_log.warnings`。

## 规则覆盖一览

脚本内置 62 条规则 ID，覆盖六个 facet：`factual`、`citation_support`、`method_design`、`statistical_report`、`argument_chain`、`academic_norm`。涉及：引文/参考文献对齐与参考文献元数据核对（`C01`、`D01`–`D11`：含来源元数据不一致、标识符-标题冲突、占位符标识符、作者-年份歧义、近重复标题条目）；摘要/正文/表格间数值与统计表述（`T01`–`T20`、`A02`）；版本、撤稿、更正、预印本与来源文本支持（`R01`–`R04`、`E01`–`E03`、`S01`–`S08`、`U01`–`U02`）；方法设计（`M01`–`M02`）；论证链（`A01`、`A03`、`A05`、`A07`）；学术规范（`N01`–`N06`）。完整规则、触发条件、严重度与限制见 `references/rules.md`；证据与定位格式见 `references/evidence.md`。规则基于词法/模式/数值比较与显式信号，存在已知局限（转述型语义、隐喻、领域知识、数据库撤稿查询等），这些会在 `method.limitations` 与 `uncertainties` 中如实说明。

## 边界与异常处置

- **空输入/结构极小输入**：`run` 不崩溃，输出 `status: partial`，`run_log.warnings` 记录 “no reviewable text” 等，相关 facet 进 `not_checked`；`verify` 仍通过（只要契约字段已填）。空 References 小节会产出 0 条参考文献与空 `reference_checks`，不报错。
- **主流程意外异常**：`run` 在流程与产物组装外层兜底：任何未预期异常（`InputError` 输入校验/`--extra` 错误仍按退出码 2 拒绝、不写结果）都会写出 `status: partial` 的 `result.json`/`report.md`/`report.html`/`verification.json`，不编造 finding，六个 facet 全部进 `not_checked`（`reason: pipeline_exception`），异常类型与脱敏后的信息写入 `uncertainties` 与 `run_log.warnings`/`notes`，`method.mode=fallback_partial`，CLI 打印 `WARNING`；契约字段仍按派生规则补齐且 `verify` 通过。修复输入或环境后重跑即可恢复。
- **长文本/乱码/带空格路径**：逐句切分不依赖固定长度，约 3 万字符的长稿仍正常产出主张与检查；`\ufffd` 等替换字符保留原样并可通过证据逐字校验；输入/输出目录或文件名含空格、中文时正常处理。
- **JSON 不合法/路径不存在**：CLI 以退出码 2 结束并在 stderr 给出可读错误；修复输入或路径后重试。不要在结果里伪造 `case_id` 或内容。
- **编码差异**：稿件文本按 UTF-8（可带 BOM）、UTF-16、GB18030 顺序尝试解码并在 `run_log.inputs.documents[].encoding` 记录；无法解码的文件进入 `warnings` 与 `not_checked`。
- **PDF 无法解析**：尝试本机 `pdftotext` 与 Python PDF 库；仍失败时告警并标 `pdf_text_unavailable`。如环境有可用工具，可先自行提取为文本文件，放到 `/app/work/extracted/` 后用 `--with-dir /app/work/extracted` 重跑；若确实无法获取正文，结果中应保留该 `not_checked` 条目，不臆测 PDF 内容。
- **来源仅元数据**：只判断存在性与主题，`verdict=undetermined`，finding 状态 `needs_review`，并说明缺少全文；不要根据标题猜“支持/不支持”。每条缺来源或仅元数据的 citation link 单独出一条 `E01`/`E02` finding（带 `ref_id`、`claim_id` 与文献标题/期刊/DOI），便于逐条定位与核验。
- **真实排版与引文风格**：Vancouver 风格 `1. Author ...` 条目编号前缀会在解析前剥离；`In 2020`、`March and June 2021` 等正文年份短语不当作作者-年份引用；若文献表为编号制而正文无法识别任何引文标记（如纯上标），跳过 `D02` 未引检查并在 `not_checked` 记 `citation_style_not_detected`、在 `uncertainties` 提示人工匹配；文末年份的 Nature 风格条目（如 `Smith, J. A. & Doe, B. C. Title of the study. Nature 555, 123–456 (2020).`）按作者块/标题/出处句段解析，APA 的 `12(3), 345–356` 与 Nature 的 `555, 123–456` 卷期页仅在常规模式未命中且匹配紧邻条目结尾时补解析。
- **数值与声明去噪**：摘要与匹配结果句 p 值不同但同章其他 Results 句已报告相同 p 值时视为可追溯（不报 `T03`）；`T19` 仅在 Results 其他句报告与摘要相同的 p 值、或摘要无数字 p 时存在主题重叠（共享 ≥ 2 个主题词）且显著的 Results 句时视为可追溯，无关结局的显著句不能掩盖不可追溯的摘要显著性；`Data are available from ...` 等散文式数据/代码可用性声明计为已声明（不报 `N01`/`N02`）。
- **`rubric` 点名的检查项**：`inspect` 的 `rubric_requested_facets` 会列出题目显式要求的 facet，`run` 始终检查全部六个 facet；若某 facet 因输入限制未实际检查，`not_checked` 会列出原因（如摘录过短无法检查规范声明、PDF 取不到文本等）。
- **范围限制**：本 Skill 不做论文润色、综述写作、数据分析建模；不对“世界知识层面的事实错误”做断言（除非稿件内部或所引来源自身矛盾，或有来源元数据如撤稿/更正）。

## 自造示例（虚构，非官方案例）

`assets/` 内是**完全虚构的示例数据**，人物、药物、期刊、DOI 与数值均为演示编造，不代表任何真实论文或官方评分：

- `assets/demo_case.json`：合成论文 `synthetic_paper.md`（摘要/引言/方法/结果/讨论/结论/参考文献，含 Table 1、Table 2）+ 10 条虚构来源（含元数据来源、撤稿、预印本与正式版、重音作者名、元数据不一致/标题冲突示例）。
- `assets/demo_labels.json`：为自测而人工编写的 60 条 finding 标签与 17 条 verdict 期望（仅用于演示三档对照，非官方案例答案）。
- `assets/demo_extra_example.json`：演示 `--extra` 增补 1 条人工 finding、排除 2 条误报并设置自定义字段。

```sh
# 演示命令（在可写目录运行；输出到 /tmp 或 /app/output/demo）
python -B -X utf8 $SKILL/scripts/review_citations.py demo /tmp/rc_demo
# 也可用额外编辑文件运行示例
python -B -X utf8 $SKILL/scripts/review_citations.py run $SKILL/assets/demo_case.json \
  --extra $SKILL/assets/demo_extra_example.json --out /tmp/rc_demo_extra --fresh
```

演示的对照数字（naive/numeric/full 的召回与 verdict 准确率、运行环境与自测方法）记录在 `SUBMISSION.md`；这些数字来自自造样例，**不代表官方得分**。

## 参考文档

- `references/rules.md`：全部规则 ID、触发信号、严重度、问题类型与判定阈值。
- `references/evidence.md`：定位串格式、证据对象、`quote_sha256`、`--extra` 增补/排除/字段设置规范。
- `references/output-contract.md`：`result.json` 字段、枚举、别名映射、状态语义与 `verify` 检查清单。
