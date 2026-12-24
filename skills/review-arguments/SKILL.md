---
name: review-arguments
description: "论文逻辑与论证审查：抽取作者核心主张，核查证据强度、引用支持、推理链与跨章节一致性，输出带原文定位、问题类型、严重度判据与可执行修改建议的结构化清单。Use for reviewing argumentation and cross-section consistency in scientific papers: claim-evidence alignment, causal overreach, citation support, promise delivery, severity grading, quote-level locations and reviewable findings."
---

# Review Arguments · 论文论证与跨章节一致性审查

对一篇科研论文做一轮可交付的逻辑审查：每个问题都能回到原文某一句话，给出类型、严重度判据和可直接执行的修改建议；无法确认的条目标记待复核，不凭空补结论。输出必须保留输入的 `case_id` 与 `output_contract` 全部字段。

**两层工作流（缺一不可）**：脚本层 `review_arguments.py` 是确定性证据引擎——切分定位、R1–R10 基线规则、逐字摘录与偏移校验、检查面覆盖表；Agent 层（你）必须通读全文和 `task.md`，完成脚本做不了的论证判断，并用 `add` 命令把新发现安全合并进 `result.json`。只运行脚本不算完成审查。

## 1. 适用场景

- 输入为 `/input/case.json` 与 `task.md`，稿件正文在 JSON 字段中或以 `.txt`/`.md` 放在材料目录；若材料只有 PDF/扫描件，先用环境可用的 PDF 取文/OCR 工具把文本层提取为 UTF-8 文本再传入（脚本不解析二进制，会记入 `unchecked` 并在缺正文时给出提示）。工作目录 `/app/work`，最终结果写入 `/app/output/result.json`。
- 聚焦论点—证据断裂：结论超出数据、引用不支持观点、推理跳跃与因果混用、引言承诺未交付、摘要与正文/方法口径不一致、严重度失真与空泛建议。
- 不负责文字润色、查重、参考文献格式检查、原始数据重分析；涉及这些时在 `uncertainties`/`unchecked` 中说明，不冒充已核查。
- 若输入只有扫描件、空文本或章节缺失，按第 6 节降级输出，不伪造原文。

## 2. 读材料（先做，Agent 必读）

1. 实际打开 `/input/case.json` 与 `task.md`：列出 `case_id`、稿件字段/材料文件、引用元数据、`output_contract` 必需字段，以及 **task.md 指定的审查面（facets）、问题类型、证据与修订要求**。不要依据字段名猜测内容。
2. 阅读 [输出契约与字段映射](references/contract.md) 与 [规则与判定表](references/rules.md)。把论文按章节切分，识别摘要、引言、方法、结果、讨论、结论、局限：支持 Markdown `#` 标题（含 `## **Methods**` 等强调写法）与 `1.`/`1.1` 编号标题、`**Results**` 这类加粗短标题（以句号/问号结尾的普通句子如 `Results were similar.` 不判为标题），子标题继承上级章节角色，结构式摘要（Background/Methods/Results/Conclusions）保持为摘要，作者贡献、利益冲突、致谢、参考文献等后置部分标为 `backmatter` 且不计入正文。
3. 区分作者主张、引用他人观点、学界共识、明确标注的假设/反事实、有意设置的对照组与未来工作：带这些标记的句子进入 `guards`（`hypothesis`/`counterfactual`/`control`/`cited_claim`/`attributed`/`limitation`/`future_work`），不作为自相矛盾或过度主张报出；引用他人观点不当作作者主张审查（只查引用是否支持转述）。无方括号编号的转述句或共识句（如 `it has been reported that...`、`it is well established that...`、`the role of X is widely recognized`）记为 `attributed`，面向未来的计划/未做事项（如 `Future studies should...`、`These findings need to be confirmed in larger trials`、`A randomized controlled trial is needed to confirm this`、`未来研究`、`尚需证实`）记为 `future_work`，均不触发 R1/R6/R7；但若同一句在转折词（but/however/yet/whereas/while/although/though）后给出作者自身结果（we/our ... show/find/demonstrate 等、我们发现/结果表明），共识与未来工作保护让位，按真实主张审查。强度判定前还会屏蔽非断言片段（`as shown in Figure 2`、`Figure 2 demonstrates that`、`prove useful`、`prove to be`、`cause of death`、`our results in Table 2`、`whether ... causes`、`no evidence that`、`does not always lead to`、`causal relationship cannot be established`、`并不能说明`、`并不意味着` 等），避免把图表指引、惯用语、疑问从句与否定句当成因果/确定断言；真实断言（`X causes Y`、`These results confirm that ...`）保持不变。屏蔽在逗号/分号/句号、转折连词与新的作者结果分句处停止，共识归因只屏蔽归因分句本身，future_work 分句也在强度判定前屏蔽，因此 `did not cause X but causes Y` 或 `... and our results show ...` 中转折/后续的真实主张仍被检出。

## 3. 工具与命令（Python 3.10+，仅标准库，离线确定性）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/review_arguments.py" inspect /input/case.json
python3 -B "$S/scripts/review_arguments.py" run /input/case.json --out /app/work/ra
cp /app/work/ra/result.json /app/output/result.json
python3 -B "$S/scripts/review_arguments.py" add /input/case.json /app/output/result.json /app/work/added.json --out /app/output
python3 -B "$S/scripts/review_arguments.py" verify /input/case.json /app/output/result.json
python3 -B "$S/scripts/review_arguments.py" demo /tmp/ra-demo
```

- `inspect`：输出章节、句数、主张句数、保护句（假设/对照/转述/局限/未来工作）、引用数量、设计判定与缺失材料诊断，用于通读前建立定位图；加 `--sentences` 会额外输出 `sentence_sheet`（逐句给出全局编号、章节与句序、字符偏移、保护或主张标签、强度与原文），是 Agent 通读全文、挑选 `add` 引文时的定位索引。
- `run`：写出 `result.json`、`report.md`、`audit.json`，含 R1–R10 基线 findings、claims、guards、`checklist` 检查面覆盖表。先跑一次并落盘到 `/app/output/result.json`，保证任何时候都有诚实结果。
- `add`：把你写的 `added.json`（Agent 复核发现的 findings、uncertainties 与可选 `extra_fields`）合并进 result.json：自动定位章节/句序/字符偏移、校验 quote 存在于原文、重算计数、checklist、契约字段并重写 report.md。quote 先按原文逐字匹配；跨行/空白差异或弯引号、破折号、连字等排版差异按空白折叠与 Unicode 规范化匹配，落盘为原文精确切片（`verify` 仍逐字通过）。`result.json` 不存在时以脚本基线为起点重算；可重复调用，幂等去重。整句外层若带成对引号（如 `"..."`、`“...”`、`「...」`）且原文不含外层引号，会自动剥离后重试定位；不存在的引文、保留规则编号（R1–R10）、非法严重度、空泛建议整批拒绝（退出码 2，不写文件）：按错误提示修正 `added.json` 后重跑，不要手改 result.json 绕过校验。多次调用 `add` 时，此前写入的 `uncertainties`、`needs_review` 与脚本无法映射的额外 `contract_fields` 会保留（同名键由本次 `extra_fields` 覆盖，待复核条目不会重复追加）。
- `verify`：重算并校验 `case_id`、契约字段、摘录逐字匹配与偏移、编号连续、严重度合法、建议非泛化、计数与状态自洽、checklist 覆盖；退出码 0 通过、1 校验失败、2 输入错误。脚本规则（R1–R10）按确定性重算核对，Agent findings（rule 非 R 编号）逐条校验摘录与字段。
- `demo`：运行 `assets/` 下虚构合成样例，并打印朴素基线对照表。

## 4. 核心流程

1. **切分与定位**：按标题/编号切章节，句级切分保留字符偏移；每句带 `section`、`sentence_index`（章节内 1 起）、`char_start`、`char_end` 与原文 `quote`。定位精确到句，不写“见讨论部分”这类章节级描述。
2. **运行基线**：执行 `inspect --sentences` 与 `run`；阅读 `result.json` 的 findings、claims、guards 与 `checklist`。基线尚未运行 Agent 复核，`checklist` 的 `agent_review` 应为 `not_checked`，提示继续第 3 步，而非最终状态。
3. **Agent 逐条复核（必须做）**：
   - 按 `inspect` 给出的章节与句数通读全文（长文按章节分批读，不跳读；截断时在 `uncertainties` 说明未覆盖范围）。规则只覆盖字面可判定的一部分，领域性论证判断由你完成。
   - 逐项对照 `task.md` 的审查面及规则未覆盖项：主张—证据对应、引用是否支持该句、因果/相关混用、替代解释、推理跳跃、引言承诺与结果交付、摘要/方法/结果/讨论口径、图表与正文对应、方法能否回答研究问题、结论强度、规范披露。
   - 每条新问题写成 `added.json` 条目并调用 `add`：`quote` 从稿件原文逐字复制（连续子串，尽量整句；跨行处保留换行或写成单行均可，`add` 会做空白/排版规范化匹配并回填原文切片）；写清 `basis`（为什么是问题）、可解释的 `severity_basis`、落到具体句子的 `suggestion`。
   - 无法确认的（引用原文不可得、数值可能在表中、外部事实）不要报成确定缺陷：用 `needs_review` 或 `uncertainties` 记录原因与所需人工动作。

`added.json` 格式（`findings` 为列表，`uncertainties` 与 `extra_fields` 可省略）：

```json
{"findings": [{"rule": "A", "type": "evidence_gap", "category": "证据不足", "severity": "major",
  "quote": "<从稿件逐字复制的原句>", "basis": "...", "severity_basis": "...",
  "suggestion": "改写哪一句、改成什么表述或补何种证据、改后复核哪一节", "facet": "citation_support"}],
 "uncertainties": [{"item": "...", "reason": "...", "needs": "..."}],
 "extra_fields": {"<契约中脚本无法自动映射的字段>": "值或 null"}}
```

- `rule` 可省略（默认 `A`）；不要使用 R1–R10（脚本保留编号）。`type` ∈ `evidence_gap` / `fact_error` / `citation` / `consistency` / `reasoning` / `norm` / `suggestion`。`severity` ∈ `critical` / `major` / `minor` / `needs_review`。`facet` 可填第 5 节检查面 id 或 `task.md` 的检查面名称（如 `task:figure-text`），会出现在 `checklist` 中。
- `extra_fields` 用于 `output_contract` 中脚本无法自动映射、但你能从材料确认的额外字段；值为 `null` 表示无法离线确认，会写入 `uncertainties` 与 `needs_review`（`rule: CONTRACT`）并把 `status` 降为 `partial`，不要编造。
- 严重度判据：`critical` 直接动摇主结论或与数据方向/样本量冲突；`major` 影响核心证据支撑或跨章节对应，可定位修订；`minor` 报告规范或建议性完善；`needs_review` 文本不足以判定，交人工复核。不要一律标同一级别。
- 建议必须可执行：写明改哪一句、替换成什么表述（如把 prove/causes 降级为 suggest/is associated with）、补何种证据（对照、效应量、区间、原始表）以及修改后复核哪一节。
4. **严重度与状态**：`status` 取 `pass`（无问题且无待复核）、`issues`（有非待复核问题）、`partial`（存在未检查或材料缺失）、`incomplete`（无法读取正文）。`needs_review` 与 `unchecked` 分别列出待复核与未检查原因。
5. **收尾校验**：再运行一次 `verify`，确认退出码 0；检查 `/app/output/result.json` 的 `case_id`、`status`、`summary`、`findings`、`evidence`、`needs_review`、`unchecked`、`uncertainties`、`verification`、`checklist`、`contract_fields` 齐全且与 `report.md` 一致。若 `add` 返回退出码 2，按 `errors` 修正 `added.json` 后重跑，不要跳过校验或手改 findings；不要删除不确定项，不要手改已通过校验的字段。

## 5. 输出契约

`result.json` 保留 `case_id` 与 `output_contract` 要求的全部字段，并至少包含：`case_id`、`status`、`summary`、`findings[]`（`id`、`rule`、`type`、`category`、`severity`、`severity_basis`、`location`{section,sentence_index,char_start,char_end,paragraph}、`quote`、`basis`、`suggestion`、`review_status`）、`claims[]`、`guards[]`、`evidence[]`、`needs_review[]`、`unchecked[]`、`uncertainties[]`、`verification`（含 `agent_reviewed`）、`checklist[]`（检查面覆盖：`claims`、`evidence_support`、`citation_support`、`reasoning_chain`、`cross_section`、`method_design`、`stats_reporting`、`academic_norms`、`fact_check`、`severity_revision`、`agent_review`；state 取 `checked`/`issues`/`needs_review`/`limited`/`not_checked`；`agent_review` 在未运行 `add` 前为 `not_checked`，成功 `add` 后按 Agent 条目结果变为 `checked`/`issues`/`needs_review` 且 `verification.agent_reviewed` 为 `true`）、`contract_fields`。

字段别名映射见 [契约](references/contract.md)。遇到未知必需字段：保留键名，能由本报告直接映射则填值，否则置 `null` 并在 `uncertainties` 说明，不编造。

## 6. 异常与限制

- 非 UTF-8、空正文、扫描版无文本、仅提供 PDF/图片/Word 材料、超长截断（保留 `truncated: true` 与未覆盖范围）、章节缺失、引用原文不可得、多版本稿件冲突，都要在 `unchecked`/`uncertainties` 中给出可读诊断，并输出已完成的诚实部分；仅 PDF 时错误信息会写明先提取文本层再作为 manuscript 传入。
- 事实核验只覆盖文内数值与方向一致性；外部事实、原始数据、伦理批件与文献真伪无法离线核验，标 `needs_review` 或 `uncertainties`，不得断言造假。
- 规则是确定性的文本启发式，不能替代领域专家对科学正确性的判断；无法回原文确认的条目标记待复核，不凭空补结论。
- 章节角色与引用标记识别基于标题/句式启发式（Markdown 与编号标题、结构式摘要、后置部分、上标或作者-年份引用）；无标题、排版异常或只给纯文本时可能退化为 `body` 或缺引用文本的转述降级待复核，需结合通读判断。保护句（`attributed`/`future_work`/`limitation` 等）与非断言屏蔽依赖词表，措辞新颖的未来工作、共识或否定句可能未被识别，Agent 仍须通读复核并用 `add` 补充或降级，不能只信脚本计数。共识/未来工作保护在同一句转折后出现作者自身结果时不生效，屏蔽也不会越过转折词或新的作者分句；若句式为词表未覆盖的复合结构，仍需人工复核。设计判定在 Methods 同时出现观察性与实验性词时，仅明确操纵标记（随机分组、对照试验、干预/实验组、动物/细胞实验等）才判 `mixed`，否则判 `correlational`；R4 对流程中的各臂人数与纳入分析子集（`randomized to X (60 patients) or placebo (60 patients)`、`were included in the final analysis`）按子组处理。

## 7. 合成示例（虚构）

`assets/sample_case.json`、`assets/sample_edge.json` 与 `assets/sample_agent_added.json` 是完全虚构的示例论文、标注与 Agent 补充条目，仅用于自测：

```sh
python3 -B "$S/scripts/review_arguments.py" demo /tmp/ra-demo
python3 -B "$S/scripts/review_arguments.py" add "$S/assets/sample_case.json" /tmp/ra-demo/sample_case.result.json "$S/assets/sample_agent_added.json" --out /tmp/ra-demo/added
```

示例中的数字只描述随附虚构材料，不代表官方评分。
