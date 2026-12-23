---
name: research-novelty
description: 科研选题与创新性评估：对研究设想做可检验性拆解与改写，按给定检索范围筛选来源，把每条创新陈述回链到逐字核对的证据并给出范围受限的覆盖判断，登记相互冲突的证据并逐条评估可行性前提，最后按题面输出契约生成保留全部字段和 case_id 的 result.json 与 verify 自查报告。关键词：科研选题，创新性评估，新颖性边界，证据回链，引文核对，可检验性，可行性前提，冲突证据，novelty assessment, research topic, evidence audit, deterministic, offline。
---

# research-novelty

面向“科研选题与创新性评估”任务的离线确定性技能：把研究设想拆成可检验要素，把创新陈述、可行性前提与来源材料逐条对齐，输出有边界、有出处、有不确定性的评估结果。所有判断只依据实际输入文件与其中给出的材料，不联网补造文献、数据或结论。

## 何时使用

- 需要评审一个研究设想/选题：判断研究问题是否可检验、创新点是否已被给定证据覆盖、证据之间是否矛盾、可行性前提是否有据。
- 输入是结构化或半结构化的 `case.json`（来源、证据记录、研究设想、创新陈述、前提、检索范围、输出契约），字段命名可能与文档示例不同。
- 需要把结果写成严格符合输出契约的 `/app/output/result.json`，并保留 `case_id`、不确定性与变更记录。

## 先读材料（按优先级）

1. `/input/task.md`：本轮题面、输出契约与预算（64 次请求 / 900 秒 / 16384 tokens）。若题面与技能说明冲突，以题面为准。
2. `/input/case.json`（或实际输入文件）：唯一事实来源。来源原文、证据记录、研究设想与研究问题都在其中；不要依据错误的领域标签补造数据、引文或文献。
3. 技能自带说明：`references/contract.md`（输出契约与写入流程）、`references/method.md`（算法规则、阈值与限制）。

## 工具与命令

以下命令在技能根目录执行（运行环境通常安装在 `/skills/weekly-skill`）：

```bash
python -B scripts/novelty.py inspect /input/case.json
python -B scripts/novelty.py run /input/case.json /app/work/out
python -B scripts/novelty.py verify /input/case.json /app/work/out
python -B scripts/novelty.py validate-result /app/output/result.json /input/case.json
python -B scripts/novelty.py demo /app/work/demo
```

- `inspect`：只做规范化与字段映射诊断，打印 `mapping`、来源/陈述/前提 id 列表与输入问题码；先核对 id 与真实材料一一对应，再采信后续结果。
- `run <case> <outdir> [--labels labels.json]`：完整评估，写出 `analysis.json`、`result.json`、`verification.json`；提供标注文件时另写 `comparison.json`（技能自带朴素基线对照，仅用于自测）。退出码 0 表示已生成，`verification_ok` 给出自查结果。
- `verify <case> <outdir>`：从原始输入重算并核对 `result.json`，退出码 0 通过、3 不通过（并列出失败检查）。
- `validate-result <result> <case>`：检查结果结构、`case_id` 与输出契约字段覆盖（含别名字段映射）。
- `demo <outdir>`：运行自带虚构合成样例，写出演示输出与 `report.md`。
- 仅依赖 Python 3.10+ 标准库，离线、确定性、UTF-8 无 BOM；同一输入重复运行字节一致。无需联网检索，也不发起网页请求。

## 运行步骤

1. 读 `/input/task.md` 与输入 JSON；若不确定字段能否被识别，先跑 `inspect` 并人工核对 `mapping`、`source_ids`、`claim_ids`、`premise_ids`、`contract_required_fields`。
2. 运行 `run` 把产物写到 `/app/work/out`（工作目录 `/app/work`），查看终端摘要中的 `status`、`verification_ok`、`contract_missing` 与 `novelty_summary`。
3. 运行 `verify` 确认退出码 0；若失败，按 `failed` 检查项修复输入或重跑，不要手工篡改结果字段。
4. 把 `/app/work/out/result.json` 复制为 `/app/output/result.json`（目录不存在则创建），再运行 `validate-result` 确认 `case_id` 与全部契约字段存在。
5. 用中文向用户简要说明：研究问题可检验性缺口、每条创新陈述的范围受限结论、冲突证据、可行性阻碍前提与主要不确定性；不得把 `not_found_in_scope` 说成“全球首创”。

## 算法核心（确定性）

1. **规范化**：容忍常见字段别名与对象/列表两种写法，统一来源、证据记录、创新陈述引用、可行性前提、检索范围与输出契约；把字段映射和输入问题写入 `input_summary.mapping`、`issues` 与 `change_log`。缺失 `case_id`、空陈述、未知来源引用等都会显式记录，不静默丢弃。
2. **来源筛选**：按 `scope.include_keywords` / `exclude_keywords` 与来源显式处置（included/excluded/unclear）给出 `included` / `excluded` / `unclear` / `unclassified`；排除项与待定项保留在证据矩阵中，但不进入覆盖打分候选池，避免把未筛清来源当作创新性依据。
3. **证据矩阵与引文核对**：来源段落、创新陈述引用、前提引用统一编号，逐条检查 `source_id` 是否存在、引文是否在来源原文中逐字出现（空白归一化），给出 `verified` / `mismatch` / `locator_only` / `not_verbatim` / `no_source_text` / `no_quote` / `unknown_source` 与定位 locator。失败引文不用于支撑前提。
4. **研究问题拆解**：把问题拆为对象、关键变量/指标、比较基线、预期结论、可证伪条件五项，区分 `explicit`（显式字段）、`cue`（线索词，较弱）、`missing`；缺失项在改写模板中以【待补充】占位，不编造内容。五项齐全且预期/证伪明确时 `testable=true`。
5. **创新陈述覆盖判断**：按线索词与声明类型归为 `method` / `data` / `scenario_transfer` / `conclusion_revision` / `unspecified`；用“中文字符二元组 + 拉丁词”的词频-IDF 余弦相似度（整段 0.5 + 最相近句子/标题片段 0.5）与候选池比较，阈值 `HIGH_SIM=0.55`、`PARTIAL_SIM=0.32`。相似度达高阈值判 `covered`；处于部分区间时，若陈述带有回链到该近似来源且已逐字核实的引文也判 `covered`（并在边界说明中注明依据），否则 `partially_covered`；低于部分阈值判 `not_found_in_scope`，始终附带“仅限给定证据范围”的 caveat；空陈述或无候选来源判 `cannot_determine`。输出重合/差异/未知维度与“如何写出增量边界”的建议。
6. **冲突证据登记**：同一字段上方向相反（supports/opposes）的记录成组登记；显式 `contradicts` 也登记。双方都保留，不做多数表决或平均；受影响的创新陈述标记 `contested`，并写入不确定性。
7. **可行性前提审计**：逐条前提核对 `status` 显式声明、假设线索词、证据引用位置与引文核实状态：有据且引用已核实/有定位 → `supported_by_material`；线索/显式假设 → `assumption`；无引用且无假设线索或引文未核实/不匹配 → `unsupported` / `unverified`（显式声称 supported 但引文失败会降级）。给出条件清单、阻碍前提与可行性结论（`feasible_evidence_backed` / `feasible_conditional` / `blocked_on_unverified_or_unsupported_premises` / `cannot_determine`）。
8. **状态、不确定性与输出契约**：汇总 `complete` / `partial` / `insufficient_evidence`；登记范围受限、争议、引文问题、缺失要素、前提风险等不确定性；在保留全部契约字段与 `case_id` 的前提下按别名补齐缺失字段，并在 `contract_check` 报告 `required` / `present` / `aliases` / `missing`。

## 输出契约与最终写入

- `result.json` 顶层字段：`case_id`、`schema_version`、`skill`、`status`、`input_summary`、`research_question`、`screening`、`comparison_matrix`、`evidence_matrix`、`novelty_assessment`、`research_gaps`、`conflicts`、`feasibility`、`uncertainties`、`issues`、`summary`、`sources`、`method_meta`、`change_log`、`limitations`、`output_contract`、`contract_check`、`verification`。
- 无论输入契约字段名使用何种别名（如 `research_question` / `question`、`comparison_matrix` / `comparison_table`），结果都保留原始契约要求的字段名与 `case_id`；`contract_check.missing` 必须为空，无法映射的字段会如实列出而不是伪造。
- `status`：`complete`（材料与契约齐全、无缺失/争议/未核实项）、`partial`（有缺失要素、未核实前提、引文问题、待定来源或缺失 `case_id` 等）、`insufficient_evidence`（无来源或候选池为空）。
- 诚实性要求：每条 `caveat`/`boundary_note` 须保留范围限定；`not_found_in_scope` 只表示给定证据内未见覆盖；`supported_by_material` 只表示材料内有可核实来源；冲突不做多数裁决；`uncertainties` 与 `change_log` 如实记录输入修正、别名映射与降级。
- 推荐流程：`run` 输出到 `/app/work/out` → `verify` 退出码 0 → 复制到 `/app/output/result.json` → `validate-result` 退出码 0。若需在结果中补充面向题面的说明，只能新增不破坏已核实字段的附加键，并重新运行 `verify`。

## 限制与异常处置

- 相似度是词面统计，不是语义理解：同义改写、跨语言、极短文本可能漏判；阈值与“部分重合 + 已核实引文”规则见 `references/method.md`，结论须人工复核。
- 引文核对只做空白归一化的逐字子串匹配；改写、翻译、省略号、OCR 噪声会被标为 `mismatch`，此时请回看原文并用 `verbatim: false` 标为转述或修正引文，不得把失败引文当作支撑。
- 不推断“全球首创”；证据池之外的文献无法评估。证据不足时宁可 `cannot_determine` 或降级状态。
- 诊断与退出码：输入 JSON 损坏/根不是对象/缺来源/字段类型错误时，stderr 输出 `INPUT ERROR:` 或 `FILE ERROR:` 诊断并以 2 退出；`verify`/`validate-result` 不通过以 3 退出。常见输入问题码（`MISSING_CASE_ID`、`SCOPE_NOT_OBJECT`、`UNKNOWN_SOURCE`、`QUOTE_NOT_FOUND`、`MISSING_CLAIM_TEXT`、`MISSING_PREMISE_CATEGORY` 等）保存在 `issues`，不会静默吞掉。
- 空来源或全部来源被排除：覆盖判断为 `cannot_determine` / `insufficient_evidence`；无创新陈述或无前提时分别输出空列表并在摘要与不确定性中说明，不编造条目。
- 资源：纯标准库、离线、线性扫描，千条以内记录在秒级完成，不依赖网络或环境变量。

## 自查与朴素基线对照

- `verify` 从输入重算 17 项检查（`case_id`、筛选计数、覆盖划分、范围受限陈述的 caveat、冲突双向性、前提有据性、引文重算、契约字段、状态/冲突/覆盖/可行性/问题拆解/证据/摘要一致性等），全部通过才返回 0。
- 脚本内置朴素基线（子串匹配判覆盖、非空问题即视为可检验、信任声明的前提状态、不做引文核对、不登记冲突），用于 `--labels` 对照，不能用于正式判断。
- 自带虚构合成样例（`assets/case_demo.json`，虚构标记见 `case_id=SYN-NOVELTY-001` 与任务文本）的自测结果：本技能覆盖判断 7/7、朴素基线 2/7；无边界地宣称“未见覆盖”本技能 0 条、朴素基线 7 条；可检验性与缺失要素判断本技能正确、基线错误；前提状态 6/6 对 5/6；冲突召回 1/1 对 0/1；引文问题召回 3/3 对 0/3；来源筛选 8/8 对 6/8；`verify` 17 项全部通过。**自造样例，不代表官方评分。**

## 文件清单

- `SKILL.md`：本说明。
- `references/contract.md`：运行契约、`result.json` 字段与写入流程。
- `references/method.md`：算法规则、阈值、冲突/前提判定与限制。
- `scripts/novelty.py`：命令行入口（inspect/run/verify/validate-result/demo）。
- `scripts/nv_text.py`：分词、IDF 余弦、句子切分、引文匹配、极性/类型/线索词规则。
- `scripts/nv_model.py`：输入规范化与字段映射、契约字段提取。
- `scripts/nv_audit.py`：评估主流程、朴素基线与标注对照。
- `scripts/nv_result.py`：结果组装、契约检查、`verify` 重算校验与 JSON 写出。
- `assets/case_demo.json`、`assets/labels_demo.json`、`assets/example_result.json`：虚构合成演示样例、自测标注与示例输出（均非官方数据）。
