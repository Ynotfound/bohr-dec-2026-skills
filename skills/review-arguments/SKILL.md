---
name: review-arguments
description: "论文逻辑与论证审查：抽取作者核心主张，核查证据强度、引用支持、推理链与跨章节一致性，输出带原文定位、问题类型、严重度判据与可执行修改建议的结构化清单。Use for reviewing argumentation and cross-section consistency in scientific papers: claim-evidence alignment, causal overreach, citation support, promise delivery, severity grading, quote-level locations and reviewable findings."
---

# Review Arguments · 论文论证与跨章节一致性审查

对一篇科研论文做一轮可交付的逻辑审查：报出的每个问题都能回到原文某一句话，给出类型、严重度判据和可直接执行的修改建议；无法确认的条目标记待复核，不凭空补结论。输出必须保留输入的 `case_id` 与 `output_contract` 全部字段。

## 1. 适用场景

- 输入为 `/input/case.json` 与 `task.md`，稿件正文在 JSON 字段中或以 `.txt`/`.md` 放在材料目录；工作目录 `/app/work`，结果写入 `/app/output/result.json`。
- 聚焦论点—证据断裂：结论超出数据、引用不支持观点、推理跳跃与因果混用、引言承诺未交付、摘要与正文/方法与结果不一致、严重度失真与空泛建议。
- 不负责文字润色、查重、参考文献格式检查、原始数据重分析；涉及这些时在 `unchecked`/`uncertainties` 中说明。
- 若输入只有扫描件、空文本或章节缺失，按第 6 节降级输出，不伪造原文。

## 2. 读材料（先做）

1. 实际打开 `/input/case.json` 与 `task.md`，列出稿件字段、材料文件、引用元数据、`output_contract` 及必须返回的字段。不要依据字段名猜测内容。
2. 阅读 [输出契约与字段映射](references/contract.md) 与 [规则与判定表](references/rules.md)。把论文按章节切分，识别摘要、引言、方法、结果、讨论、结论、局限。
3. 区分作者主张、引用他人观点、明确标注的假设/反事实、有意设置的对照组。带假设或对照标记的句子进入 `guards` 记录，不作为自相矛盾报出；引用他人观点不当作作者主张审查（只查引用是否足够支撑转述）。

## 3. 工具与命令（Python 3.10+，仅标准库，离线确定性）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/review_arguments.py" inspect /input/case.json
python3 -B "$S/scripts/review_arguments.py" run /input/case.json --out /app/work/ra
python3 -B "$S/scripts/review_arguments.py" verify /input/case.json /app/output/result.json
python3 -B "$S/scripts/review_arguments.py" demo /tmp/ra-demo
```

- `inspect`：输出章节、句数、主张句数、保护句（假设/对照/转述）、引用数量与缺失材料诊断。
- `run`：写出 `result.json`、`report.md`、`audit.json`。先尽早把 `result.json` 复制到 `/app/output/result.json` 落盘，再按 `needs_review` 逐条人工复核。
- `verify`：重算并校验 `case_id`、契约字段、原文摘录逐字匹配与偏移、编号稳定、严重度合法、计数自洽；退出码 0 通过、1 校验失败、2 输入错误。
- `demo`：运行 `assets/` 下虚构合成样例，并打印朴素基线对照表。

## 4. 核心流程

1. **切分与定位**：按标题/编号切章节，句级切分保留字符偏移；每句带 `section`、`sentence_index`（章节内 1 起）、`char_start`、`char_end` 与原文 `quote`。定位精确到句，不写“见讨论部分”这类章节级描述。
2. **主张抽取**：从摘要、引言、结果、讨论、结论抽取含主张线索的句子，标注 `kind`（claim / cited_claim / hypothesis / control / counterfactual）与强度等级（certain / causal / comparative / hedged）。
3. **规则审查**（详见 references/rules.md）：
   - R1 结论超出设计：观察性/横断面/无实验设计支撑因果或必然性表述。
   - R2 引用支持：转述句在给定引用文本中找不到支撑线索时，若无引用文本则 `needs_review`，有文本且明显无重叠才报证据不足。
   - R3 承诺未交付：引言/摘要的目标与问题在方法/结果中无对应交付。
   - R4 跨章节一致：摘要与正文数字、方向词、样本量、组别不一致。
   - R5 推理跳跃：比较级缺少对照、以相关词替代机制、未排除的替代解释。
   - R6 统计与规范报告：宣称显著但无检验量/效应量/区间，或结论方向与报告的统计方向相反。
   - R7 可执行建议：每条问题生成落到具体句子的改法（降级用词、补何种证据、改哪一句）。
4. **严重度**：按是否动摇主结论、是否可局部修正、是否影响可复现性给出 `critical` / `major` / `minor` / `needs_review` 及文字判据；不要一律标“中”。
5. **状态与不确定性**：`status` 取 `pass`（无问题且无待复核）、`issues`（有问题）、`partial`（存在未检查或材料缺失）、`incomplete`（无法读取正文）。`needs_review` 与 `unchecked` 分别列出原因。

## 5. 输出契约

`result.json` 保留 `case_id` 与 `output_contract` 要求的全部字段，并至少包含：`status`、`summary`、`findings[]`（`id`、`type`、`category`、`severity`、`severity_basis`、`location`、`quote`、`basis`、`suggestion`、`review_status`）、`claims[]`、`guards[]`、`evidence[]`、`needs_review[]`、`unchecked[]`、`uncertainties[]`、`verification`。字段别名映射见 [契约](references/contract.md)。遇到未知必需字段：保留键名，能由本报告直接映射则填值，否则置 `null` 并在 `uncertainties` 说明，不编造。

## 6. 复核、异常与限制

- 先读回 `/app/output/result.json`，用 `verify` 检查引用摘录逐字出现在原文且偏移一致；人工复核 `needs_review` 后再更新 `status`，不要删除不确定项。
- 非 UTF-8、空正文、扫描版无文本、超长截断（保留 `truncated: true` 与未覆盖范围）、章节缺失、引用原文不可得、多版本稿件冲突，都要在 `unchecked`/`uncertainties` 中给出可读诊断，并输出已完成的诚实部分。
- 规则是确定性的文本启发式，不能替代领域专家对科学正确性的判断；无法回原文确认的条目标记待复核。

## 7. 合成示例（虚构）

`assets/sample_case.json` 与 `assets/sample_edge.json` 是完全虚构的示例论文与标注，仅用于自测：

```sh
python3 -B "$S/scripts/review_arguments.py" demo /tmp/ra-demo
```

示例中的数字只描述随附虚构材料，不代表官方评分。
