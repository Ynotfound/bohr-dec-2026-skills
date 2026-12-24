---
name: review-methods
description: "对科研稿件做可复核的研究方法与统计审查。读取 /input/case.json 与 task.md，抽取可核对数值（样本量、百分比、检验统计量、自由度、p 值、置信区间、均值±标准差），用确定性规则复算并检查内部一致性、方法与设计匹配、样本量与报告缺失项，输出带原文定位、缺陷类型、严重度、修改建议、待复核项与不确定性的结构化审查单到 /app/output/result.json。Use when reviewing a manuscript's research design, variables, statistics, sample size, effect sizes, p-values, confidence intervals, reproducibility and reporting norms with quote-level evidence locations."
---

# Review Methods · 研究方法与统计审查

产出是一份能交给作者逐条回复的审查单：每条意见落回原文具体句子，区分事实错误、证据不足、规范问题和建议，给出严重度与修改建议；无法确认的项目单独标为待复核，不凭空补结论。

## 1. 读实际材料

- 打开 `/input/case.json`、`task.md` 及它们引用的材料，不根据文件名或标签猜测内容。
- 确认 `case_id`、`output_contract`（必须原样保留的字段）、题面要求的检查项/审查面，以及材料形态（纯文本、PDF、表格）。
- 若稿件是 PDF 或扫描件：先用环境可用工具（如 `pdftotext -layout`，或 pdf-text-tool / OCR）抽取文本到 `/app/work/`，再用 `--text` 把文本文件交给脚本。抽取失败或仅部分成功时，把相应检查标记为 `to_review` / `not_checked` 并写明原因，不编造原文。
- 先尽早写出诚实结果（可为 `status: partial`），再逐步完善。

## 2. 运行工具

脚本只依赖 Python 3.10+ 标准库，离线、确定性、UTF-8 无 BOM。`S=/skills/weekly-skill`，普通环境指向本目录；命令一律加 `-B`。

```sh
python3 -B "$S/scripts/msaudit.py" inspect /input/case.json --text /app/work/manuscript.txt
python3 -B "$S/scripts/msaudit.py" run /input/case.json /app/output --text /app/work/manuscript.txt
python3 -B "$S/scripts/msaudit.py" verify /app/output/result.json /input/case.json --text /app/work/manuscript.txt
python3 -B "$S/scripts/msaudit.py" demo /app/work/demo
```

- `inspect`：列出识别出的章节、设计关键词、抽取到的 p 值/统计量/置信区间/样本量及所在行，用于核对抽取是否落在真实句子上。
- `run`：写出 `result.json`（契约字段、findings、checklist、uncertainties、sources、status、change_record）和 `review.md` 人读版审查单。`--text` 可重复，按顺序并入语料。若分析阶段出现未预期异常，`run` 仍写出合法的 `status: partial` 结果（`findings` 为空、9 个 facet 为 `not_checked`、`uncertainties` 记 `tool_error`）并退出 0；输入文件缺失（`case file not found: <文件名>`）或坏 JSON（`cannot parse case JSON: ...`）仍以非零退出并提示原因，不伪装成 partial。
- `verify`：重读 result.json 与原文，核对每条 finding 的引文逐字存在于原文、契约字段齐全、检查面覆盖、类型/严重度取值合法；失败返回非零并列出问题。
- `demo`：自造合成案例（虚构稿件）演示与对照，数字仅用于自测。

## 3. 规则与判读

见 [rules.md](references/rules.md)：规则表（编号、检查面、缺陷类型、严重度、触发条件与复算公式）与阈值说明。见 [contract.md](references/contract.md)：输出字段、契约字段适配、证据定位规则、`status` 取值、异常处理与人工复核清单。

精度约定（v1.4.0）：单侧检验（one-sided / one-tailed / 单侧）按单侧 p 复算并在证据标注 `[one-sided]`；CI-p 配对取句内最近 CI 且要求效应量语境，百分比/构成比 CI 不判 F06/F07；均值±SD 只与其后的 t 配对；摘要按臂分列的数字不触发 F11；叙述式引用（Author et al. (2020)）、伦理豁免声明、因果推断方法学措辞、`primary objective/aim/hypothesis` 不误报；自称综述/Meta 分析（this systematic review、we searched、we pooled N studies、标题含综述字样）跳过原始研究设计类规则 F12/F14/F17/F18/F20/F21/F27/F31，仅在引用里提到综述的原始研究不豁免。v1.4.0：设计类关键词只取摘要、方法区与未分节/文末声明正文（body、other），不取引言、结果、讨论与参考文献（missing data / multiplicity / ethics 另取结果区）；章节标题兼容 Patients and Methods、Study design、Design, Setting, and Participants、Methodology、Sample size、Ethics、Declarations、Acknowledgements 与「资料与方法」「对象与方法」及 `2 Methods`、`II. Methods` 等编号写法；参考文献区（References / Bibliography / Reference list 等）与 `[n]` 条目行不参与关键词命中；统计量与 p 分行时允许跨行配对（上一行不以句末标点结尾、下一行行首 ≤60 字符内且无句末标点与统计量）；配对设计 df 优先按明确写出的 `X pairs` 计算，仅写 matched pairs + participants 时不判 F05；流水账取分析前最后一个入组/随机数；p 支持小数逗号（`p = 0,20`）；字符串式 `output_contract` 只提取字段名式 token（常见字段名不区分大小写，`Case ID` 按 `case_id` 识别）。

## 4. 复核与补全（Agent 必须做）

脚本是证据引擎，不是审稿结论本身。运行后：

1. 逐条读 `result.json` 的 findings：引文是否真的支持该判断，严重度是否相称（算术/统计矛盾 = critical/major；作者没报告 = `insufficient_evidence`，不等于做错）。
2. 用 `inspect` 输出核对漏抽：单位、括号、表格脚注、负号、全角符号容易导致正则漏抽。漏抽项手工记入 `uncertainties`，或按 contract.md 的模板追加 finding；引文必须从原文逐字复制。
3. 做脚本做不了的部分：研究问题与设计是否匹配、变量定义与统计模型是否对应、引用是否支持该句、结论强度是否超出数据。能给出处就写 finding，不能给出处就写进 `uncertainties`。
4. 覆盖题面/契约要求的全部检查面：研究设计、变量定义、统计方法、样本量、结果报告，以及事实核验、引用支持、论证链、学术规范；不适用或材料不足的标 `not_checked` / `to_review` 并说明。若 `task.md` 列出编号检查项或 `case.json` 之外的必交字段，逐项在 `findings` / `checklist` / `uncertainties` 中留下对应记录，并把缺失字段补进 `result.json`（在 `change_record` 记一步）。
5. 人工补写后再次运行 `verify`，确保修改仍通过。

## 5. 输出契约

最终 `/app/output/result.json` 必须保留输入 `case_id` 和 `output_contract` 的全部字段（脚本自动读取，缺名时按 contract.md 填充，Agent 不要删除字段）。每条 finding 至少含：`id, facet, kind, severity, confidence, location{source, section, line, quote}, evidence, revision, rule`。取值域：`kind` 只用 `fact_error | insufficient_evidence | reporting_norm | suggestion`；`severity` 只用 `critical | major | minor | info`；`status` 只用 `pass | issues_found | to_review | partial`。

## 6. 边界与异常

- 本 Skill 只做研究方法与统计审查；不做文献检索/综述、翻译润色、代写审稿结论或投稿决策。
- 无法离线核对外部事实、原始数据、伦理批件、试验注册：标 `to_review`，不得断言造假，不得编造缺失数值。
- 材料缺失（无稿件、PDF 文本抽取失败、空文件）：写 `status: partial`，在 `uncertainties` 说明缺什么，仍输出合法 JSON。
- 脚本自身异常时保留诚实降级（`status: partial` + `tool_error`），不编造发现；若看到 `tool_error`，按 contract.md 人工复核清单说明未完成项。
- 不依赖网络和第三方库。随附示例全部为自造虚构材料，不代表官方评分。
