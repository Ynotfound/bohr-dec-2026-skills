---
name: writing-hedging-remove
description: 科研写作·去除稿件中的冗余防御性表达。在保留事实、数字、引用、必要局限、阴性结果、作者建议与锁定范围的前提下，识别并最小化删改英文/中文科研稿件中的空泛铺垫、防御性套话、夸大后撤回与堆叠模糊限定，输出可追溯的修订稿、变更记录、证据与不确定性，并附带 run 一键交付、verify 自检与朴素基线对照。Keywords - academic writing, hedging removal, defensive expressions, manuscript revision, minimal edit, evidence traceability, deterministic self-check.
---

# writing-hedging-remove

科研写作修订技能：去除稿件中冗余、无信息量的防御性/模糊限定表达，同时守住科学边界与证据强度。

## 适用场景

- 输入为一份科研稿件（英文或中文），可附带研究记录（research_notes）与编辑要求（editorial_requirements）。
- 目标是减少空泛铺垫、防御性套话、夸大后撤回、堆叠模糊限定与重复弱化，但不删除阴性结果、设计局限、作者建议，不改动锁定章节、逐字文本、引号内容与授权范围之外的段落。
- 输出保持题目的输出契约字段，并附带完整变更记录、证据索引、状态与不确定性。

## 输入与输出契约

- 约定输入：`/input/case.json`，可选材料目录 `/input/materials/`；工作目录 `/app/work`；结果写入 `/app/output/result.json`。运行时以题目/环境给出的实际契约与路径为准（Harbor 环境下本技能安装于 `/skills/weekly-skill`）。
- 输入字段兼容别名：稿件可为 `draft` / `manuscript` / `text` 等；记录可为 `research_notes` / `records` 等；要求可为 `editorial_requirements` / `editorial` / `instructions` 等；输出契约为 `output_contract` / `contract`。`materials/` 目录或 `case.json` 内的 `materials` 列表会自动读取并按文件名/名称归类为草稿、记录或编辑要求（列表元素可为文本、对象，或指向材料文件的路径字符串 / `{path, name}` 对象）（含中文文件名线索：稿件/手稿/草稿/初稿/原文；记录/数据/实验/结果；编辑/要求/说明/规范/意见）；缺少稿件字段时可用唯一的材料文件兜底为稿件；`records` 支持列表或带标题的 Markdown（标题提示 `negative/limitation/recommendation/fact/note` 及中文对应词）。编辑要求解析支持按句号/分号/逗号切分混合指令（如 `Revise only the Discussion, keep all other sections unchanged.`、`只修改讨论部分，其余章节保持不变。`）；范围限定支持 `Changes are limited to the Discussion section.`、`Edits are restricted to the Discussion section.`、`仅对讨论部分进行修改。`、`讨论部分以外的内容保持不变。` 等写法；「其余/其他章节保持不变」记入 `lock_rest`（未授权任何章节时才整稿锁定），不误锁被点名章节；另支持 `and/while/but + 指令动词` 与中文 `并/同时` 拆句（如 `Keep the Results section as written and only edit the Discussion.`、`Revise the Discussion and keep the Methods and Results unchanged.`、`修改讨论部分，并保持方法部分不变。`），范围提示新增 `allowed/permitted to edit`、`may/can/should (only) revise`、`editable`，以及无 `only` 的普通修改动词+点名章节（如 `Please revise the Discussion ...`、`修改讨论部分`；句内无否定、无锁定/保留提示且未指向整篇 `entire manuscript`/`全文`/`修改论文` 时才授权该章节），锁定提示扩展 `word for word`、`preserve ... unchanged/verbatim/exactly`、`leave ... alone`；冒号后未加引号且逐字出现在稿件中的原文片段（≥15 字符）按逐字文本锁定；章节别名支持反向匹配（中文要求名可命中英文稿件章节）。
- 输出字段：`case_id`、`result.text`、`result.changes[]`、`result.kept[]`、`evidence[]`、`status`、`uncertainties[]`。若契约要求额外字段（如模板字段、`required_fields`，支持 `result.text` 这类点号路径；常见别名 `kept`/`edited_text`/`final_text`/`uncertainty` 自动填充），脚本保留并填入可用值，未填字段列入 `uncertainties`；`output_contract.output_path` 为有效路径时会额外写出结果副本。
- `status` 取值：`complete`（无待复核项）、`partial`（存在需人工复核项，`uncertainties` 非空）、`needs_review`、`incomplete`。

## 工具与命令

仅依赖 Python 3.10+ 标准库，离线、确定性、稳定排序、UTF-8 无 BOM 输出。入口为 `scripts/hedge_scan.py`（包装 `hx_cli.py`），可在任意工作目录运行。

```bash
# 推荐主路径：一条命令完成 分析→最小编辑→verify→写出结果 到 /app/output（默认）
python -B /skills/weekly-skill/scripts/hedge_scan.py run /input/case.json --out /app/output
# 需要逐条人工复核 uncertainties 时：
python -B /skills/weekly-skill/scripts/hedge_scan.py inspect /input/case.json
python -B /skills/weekly-skill/scripts/hedge_scan.py audit /input/case.json --out /app/work/audit
# 人工复核后把最终结果保存为 /app/output/result.json，再校验：
python -B /skills/weekly-skill/scripts/hedge_scan.py verify /input/case.json /app/output/result.json --report /app/work/verify.json
python -B /skills/weekly-skill/scripts/hedge_scan.py demo /tmp/hx-demo
```

- `run`：读取输入并生成最终结果，在 `--out` 目录（默认 `/app/output`）写出 `result.json`、`revised.txt`（修订稿全文）、`verify.json`、`plan.md`，并在 stdout 打印 JSON 摘要（`case_id`、`status`、`changes`、`kept`、`evidence`、`verify_ok`、`verify_errors`、`verify_warnings`、`uncertainties`、`next_step`）。stdout 仅含摘要，回答前须读取 `result.json`（`result.text`/`result.changes`）或 `revised.txt` 取完整修订正文；正常返回退出码 0；加 `--strict` 时 verify 失败返回 1；输入/参数错误返回 2。同一输入重复运行输出逐字节一致。
- `inspect`：输出输入概览（句数、章节、记录条数、权限、计数、不确定性与契约）。
- `audit`：在 `--out` 目录写入 `plan.json`、`plan.md`、`draft_trimmed.txt`、`result.draft.json`；`status=complete` 且无 review 项时可将 `result.draft.json` 作为结果，否则按 `uncertainties` 逐条复核修订。
- `verify`：校验结果 JSON；退出码 0 通过、1 校验失败、2 输入错误；报告含 `checks[]`、`errors[]`、`warnings[]`、`stats`。
- `demo`：运行 `assets/` 下两个自造虚构样例，输出方法稿与朴素基线的对比报告。

## 最终交付（必须遵守）

1. 先运行 `run /input/case.json --out /app/output`（或先 `audit` 后按 `uncertainties` 复核并把最终 JSON 写到 `/app/output/result.json`），再运行 `verify` 并确认 `errors` 为空。
2. 若输出契约要求最终回答给出修订后的完整正文（如 DW01）：最终回答必须**逐字粘贴 `result.text`**（修订后的完整讨论/正文全文，不省略、不改写、不概括），随后给出「主要改动」清单：每条含 原文片段 → 修订片段、改动理由、对应证据引用（`R*` 记录 / `E*` 编辑要求 / `A*` 缺位证据 / `RULE-*` 规则），最后说明 `status` 与 `uncertainties`。
3. 若输出契约要求 JSON（如 DW02：`/app/output/result.json`，或最终回答中的 JSON）：JSON 必须含 `case_id`、`result.text`、`evidence`、`status`、`uncertainties`（可含 `result.changes`、`result.kept`），且与 `/app/output/result.json` 一致；若契约同时要求全文回复与 JSON，则两者都给出且文本一致。
4. 干净稿（无可安全删改项，`changes=[]`、`status=complete`）：仍需在最终回答中给出原文全文或 JSON，并明确说明「未发现可安全去除的冗余防御性表达，稿件保持原文不变」，可简述已保留的局限、阴性结果或建议句。
5. 不得在最终回答中只给摘要而省略完整修订文本；不得报告 `result` 中不存在的改动或证据；`status=partial` 时必须逐条说明未决不确定性与建议处理。

最终回复模板（照此组织，避免遗漏）：

- DW01（全文回复）：先逐字给出修订后的完整正文（= `result.text` / `revised.txt`）；再列「主要改动」：`1. 原文「…」→ 修订「…」｜理由：…｜依据：R1/RULE-F01/A1`（逐条对应 `result.changes`）；最后写 `status` 与 `uncertainties`（`complete` 时注明「未发现需人工复核项」）。
- DW02（JSON）：把 `result.json`（至少含 `case_id`、`result.text`、`evidence`、`status`、`uncertainties`）写到 `/app/output/result.json`，并在最终回答中给出同一 JSON 或「修订全文 + 改动说明 + status/uncertainties」。
- 若脚本无法运行（路径或环境异常）：按本文件与 `references/rules.md` 的保护层手工完成最小修订，在回答中明确说明「脚本未运行，以下为手工修订」并逐条给出依据，不得伪造运行结果或证据编号。

## 编辑策略（核心算法）

0. 分句与段落：同一段落内被折行的连续文本会先合并再分句（标题行、空行、列表/编号/表格行各自断开），修订偏移仍精确对应原文。
1. 保护层（优先于删改）：锁定章节、逐字保留文本、引号内片段；授权范围外的章节/句子；阴性结果、设计局限、作者建议；与 research_notes 匹配的记录（词元包含率 + 数字重叠评分）。受保护句只允许去除纯填充前缀，其余保持原样；受保护句若同时含绝对断言，只标记复核不确定性而不改写。
2. 空泛填充与铺垫（F/C 规则，F01–F26 / C01–C13 与从句级 V30，如 `It is important to note that`、`It should be noted, however, that`、`To the best of our knowledge`、`It is worth emphasizing/pointing out that`、`As mentioned above,`、`Readers should bear in mind that`、`我们需要说明的是`）：仅删除该片段并修正大小写与空格；冗余双限定（`may potentially`/`could possibly` 等，F25/F26）只收回为单条限定（`may`/`could`），保留一条与证据强度一致的限定。
3. 无事实承载的防御性套话（V 规则，V01–V28 与从句级 V30，如 `Other unmeasured factors may...`、`These results should be interpreted with caution.`、`These results should be viewed with caution.`、`future studies are needed...`、`may be attributable to unmeasured confounding`、`Additional studies with larger samples are required.`、`..., these results should be interpreted with caution.`，以及 `may have been influenced/affected/biased/confounded by unmeasured/residual confounding`、`may be driven by/due to ... confounding`、`remains to be determined/unknown`、`结果可能受到影响` 等变体）：整句删除（V30 仅删从句），并在 changes/evidence 中记录删除依据与 absence 证据；句中夹带数字/引用/记录匹配时不整句删除。
4. 夸大后撤回（OC1/OC2，如 `prove ... ; however, this may not hold`）：删除撤回从句（须同时含否定撤回与撤回语义提示 `RETRACT_CLAUSE_HINT`，如 `may not`、`cannot`、`has not been confirmed/replicated/validated`，或句首 `Although/While ...,` 撤回从句），按 SOFTEN_MAP 收窄为证据支持范围（`prove`→`indicate`、`for all patients`→`for the patients analyzed`、`for every X`→`for each X analyzed`、`in all settings`→`in the settings analyzed` 等）；句中有数字/引用时，只要收窄后原数字与引用全部保留仍可改写；仅当收窄后仍含不安全表述、丢弃原数字/引用、或整句匹配研究事实记录时转为 `review` 并写入 `uncertainties`。绝对断言分层判定：强绝对词（prove/always/never/conclusively 等）直接触发；弱范围短语（`for all X`/`in all X`/`all X`）只在同句含主张谓词（effective/safe/works/holds/apply/generalize 等）且非事实性流程/被动描述（FACTUAL_PROCEDURE/FACTUAL_ACTIVE，如 `was measured`、`completed`、`received`）或与撤回同句时视为强主张，纯事实句（如 `Weight was measured in all participants at baseline.`、`All participants completed the 12-week follow-up...`）保持原样。
5. 撤回尾句（OC3）：紧邻夸大句之后（可跨段落、可连续多句）或以 `However/Although/...` 开头且仅含否定撤回（如 `However, these findings may not apply to every clinical setting.`）的句子，在无保护标签、无数字/引用/记录匹配时整句删除；含事实则保留并转 `review`。
6. 堆叠模糊限定（多条 soft hedge 同句，按去除冗余双限定后的文本判定）与相邻重复弱化（retraction tail）：保留必要边界，能删的重复弱化句删除，其余标记观察或转 `review`。
7. 所有改动为保持原文偏移的最小编辑；`result.changes[]` 记录 `original`、`revised`、`action`、`reason`、`evidence` 与规则编号 `rules`；`result.kept[]` 列出所有未改动句（含 `keep_clean`、`keep_observe`、`keep_protected`、`keep_locked`、`keep_out_of_scope` 与待人工复核的 `keep_review`——`action=review` 的句子文本不变，同时列入 `kept` 并写入 `uncertainties`），每句含 `reason`、`tags`、`evidence`；`evidence[]` 含记录引用 `R*`、编辑要求引用 `E*`、规则 `RULE-*` 与缺位证据 `A*`。

## 复核要点

- 先 `inspect` 再 `audit`/`run`；关注 `uncertainties` 与 `action=review` 的句子（文本未改，同时以 `keep_review` 列入 `result.kept[]`），人工收窄夸大表述并核对研究记录，不要凭空改写；人工改写后同步更新 `changes`/`evidence` 并重跑 `verify`；堆叠限定只去掉重复的那一条，保留一条与证据强度一致的限定，不新增确定性。
- 必跑 `verify` 且要求 `errors` 为空；`warnings`（如残余候选、clean 稿被改动、状态与不确定性不一致）需人工确认后处理。
- 不得以“去防御”为名删除阴性结果、样本或设计局限、作者建议、引号内文字、锁定章节、数字与引用。

## 已知限制与异常处理

- 规则驱动：跨句指代、反讽、复杂从句中的撤回结构可能仅标记为 `review` 而不自动改写；中英混合长句的分句可能不理想，需要人工复核；弱范围短语依赖主张谓词表（CLAIM_PRED）区分主张与事实描述，词表外的谓词可能漏判，可人工按同句语义补改。
- 输入 JSON 非法、缺少稿件或路径不存在时，向 stderr 输出 `error: ...` 并以退出码 2 结束，不猜测内容；不会写出半成品结果文件。
- 未提供 research_notes 时仅依赖稿件线索保护科学表述，并在 `uncertainties` 中说明；若稿件无可执行改动且无记录匹配，`evidence` 仍会给出规则依据与 absence 缺位证据。
- `assets/` 中样例均为自造虚构内容，仅用于自测，不代表官方评分或官方样例。

## 参考文件

- `references/rules.md`：规则编号、保护类别、编辑要求解析与示例。
- `references/workflow.md`：完整流程、输出结构、校验项与排错。
- `assets/demo_case.json`、`assets/demo_case_clean.json`：自造虚构演示样例。
