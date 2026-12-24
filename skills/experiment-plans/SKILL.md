---
name: experiment-plans
description: "把研究目标转成可检验假设、可操作变量、对照、设备材料、排期预算、参数区间与风险预案，并对候选实验方案做规则校验与自动修订。用于生成、比较或迭代实验方案，核对预算、机时、库存、设备量程与有限参数域，输出带变更记录、证据定位和确认项的 result.json。Use for generating, auditing and revising experimental plans against budget, booked equipment hours, stock, device ranges and finite parameter domains, with real arithmetic validation, change logs and confirmation items."
---

# Experiment Plans · 实验方案生成、校验与迭代

把 `/input/case.json` 中的研究目标、科学材料、资源/价格/排期契约、有限参数域与候选方案，转成一份可排期、可执行、可复核的实验方案，同时给出逐项依据、风险、变更记录与待确认项。优先遵守本次题面的 `output_contract`、字段名和范围要求；把案例材料视为事实依据，不编造缺失的设备、价格、库存、文献或测量结果。以下 Python 3.10+ 工具只依赖标准库，离线、确定性运行。

## 1. 先读实际输入，尽早落盘

1. 通读 `task.md` 与 `/input/case.json`，并查看 `/input` 中除 `case.json` 外的其他实际文件（协议、价格表、排期、论文/PDF、说明等）；`inspect` 输出的 `input_files` 会列出同目录文件名与大小。先运行 `inspect` 查看实际顶层字段、检测到的候选方案、资源/价格/排期契约、参数域、来源和 `output_contract`，再按实际文件逐一核对：对任务真正相关的文件要读实际内容（含 PDF/文档中的来源、页码与关键数值），不要只看文件名或标签假设内容，也不要遗漏关键依据。
2. 保留原始 `case_id`、字段结构和题面要求。若题面与脚本的默认规则不同，保留中间结果并在 `uncertainty` / `notes` 写明取舍。
3. 在 `/app/work` 工作，交付写到 `/app/output`。**先**运行一次 `solve` 得到如实的基线 `result.json`，再依据实际材料与题面补充领域内容，最后 `verify` 复核。资源有限时优先交出保留全部契约字段、状态诚实的结果。

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/plan_tool.py" inspect /input/case.json
python3 -B "$S/scripts/plan_tool.py" solve /input/case.json --out /app/output/result.json --work /app/work
python3 -B "$S/scripts/plan_tool.py" verify /app/output/result.json /input/case.json
```

## 2. 六类要素与规则核心

方案必须覆盖题面规定的六类要素，脚本按固定权重评分（合计 100）：

| 要素 | 权重 | 检查要点 |
| --- | ---: | --- |
| 假设与变量 `hypothesis_variables` | 20 | 假设可检验；自变量/因变量/混杂变量有操作定义（单位 + 测量方法 + 范围） |
| 对照组 `controls` | 15 | 至少一个阴性/空白/溶剂对照与一个阳性/参比对照，各自说明排除的混杂 |
| 设备材料 `equipment_materials` | 15 | 设备落到型号与量程；材料在契约中存在、有库存、数量与单价可算 |
| 时间成本 `time_cost` | 15 | 步骤有并行关系与时长；样本量、机时、预算、交期可复算且不越界 |
| 参数范围 `parameter_range` | 20 | 数值在有限参数域与设备量程的交集内，单位与依据齐全 |
| 风险和异常 `risks` | 15 | 失败模式有检测判据、止损点、替代路径，覆盖常见类别 |

完整规则码、严重级别、自动修复规则与算术定义见 [规则表](references/rules.md)；规范化结构与 `result.json` 字段映射见 [输出契约](references/schema.md)。核心算法在 `scripts/planlib.py`，命令行入口是 `scripts/plan_tool.py`。

- **判读标准**：方案还应给出如何根据读数判断实验成立（`decision_criteria`，如阳性/阴性对照阈值、主要比较与接受范围）。缺失时记 `D1` 提示性缺陷（minor，不阻断 `complete`）并写入确认项与 `uncertainty`；若实际输入材料明确给出判读标准，应由你补入 `revised_plan.decision_criteria` 后重跑 `verify`，脚本不会自行编造，也不为凑字段而虚构标准。

关键规则速览：

- **算术可复算**：成本 = 固定材料 + 每样本材料 × 样本量 + 设备机时 × 小时费率；时间 = 顺序步骤组时长之和，同 `parallel_group` 的步骤取最大值；机时用量按设备实际占用累计；库存按 `qty_per_sample × n + 固定量` 核对。全部在结果中给出明细与约束上限。
- **有限参数域**：参数值必须落在契约声明的有限域内；若同时超出设备量程，只在「域 ∩ 量程」中取最接近原值的允许值（并列取较小值），无交集则不改值并标为阻塞缺陷。
- **只做有依据的自动修复**：替换缺货/过期/停用材料只用契约或方案声明的 `substitute`（字符串或列表）；补阳性/阴性对照只用契约声明 `control_role` 且可用、有库存的资源；单位缺失只按参数名后缀推断并标注需确认；参数吸附使用有限域、参数自身 `allowed` 列表与设备量程的交集；样本量只在预算/机时/库存/有限域约束允许的范围内收缩/吸附，低于最小样本量时提升到最小可行值并标注需确认。无依据时保留缺陷并写入 `confirmations` / `uncertainty`，不把建议写成既成事实。

## 3. 生成与迭代流程

1. **识别候选方案**：`inspect` / `solve` 递归查找具备 ≥3 个方案特征键（`hypothesis`、`variables`、`controls`、`steps`、`parameters`、`equipment`、`materials`、`risks` 等）的对象，逐个规范化并审计，输出每个候选的缺陷、六要素状态和得分。
2. **选优与修订**：选原始得分最高的候选（并列取较早版本），执行确定性修订：替换缺货材料 → 修正参数单位/域/量程 → 补对照 → 调整样本量以满足预算、时间、机时、库存、最小样本量与有限域（越界收缩/吸附，低于下限提升到最小可行值）→ 复审计并给出剩余缺陷；判读标准缺失保留 `D1`（minor 提示，不降状态）。
3. **写清变更与范围影响**：每条变更记录 `code`、要素、位置、修改前后、原因、证据来源和是否自动修复；样本量或材料变化要说明对结论范围的影响并写入 `uncertainty` 或 `confirmations`。
4. **确认项**：安全、伦理（人体/动物/生物样本）、设备排期、专家确认（自动补的对照、自动改的参数、缺失的判读标准）、不可行约束与缺失资源契约必须列出；`blocking_for_execution=true` 的条目未获确认前不得当作已批准执行。
5. **契约回填**：`solve` 自动把结果映射到 `output_contract` 声明的字段并放在 `result.json` 顶层；除核心字段外，常见字段（如 `decision_criteria`、`assumptions`、`limitations`、`safety_confirmations`、`version_history`、`rationale`、`plan_id`、`comparison`（含排名与候选审计）、`plan_audit`/`plan_validation`/`plan_changes`/`revision_plan` 等 `plan_*` 变体，以及「最终方案」「判读标准」「状态」「来源」等中文字段名）也会按语义自动映射。映射不到或含义不明的字段写 `null` 并在 `contract_mapping_notes` / `uncertainty` 说明，只在实际 `/input` 材料给出依据时补齐后重新 `verify`，不要编造。

## 4. 结合材料补充领域内容

脚本给出的是可复核的骨架与算术基线。对隐藏案例，按实际材料补充或改写 `revised_plan` 中的科学内容（假设的 H0/H1 表述、变量测量方法、对照排除的混杂、判读标准 `decision_criteria`、步骤细节、风险判据与替代路径），每条依据指回来源 ID、页码/行号、设备手册条款或契约字段；改完后重新运行 `verify`，并更新 `changes` 里的版本记录。补齐材料后只有确实消除 major/blocking 缺陷，修订方案才应视为可交付；若无法消除，保持诚实的 `partial` 状态并写明缺什么。区分提示与阻断：`D1`（缺判读标准）和 `P6`（未声明有限域，或参数为非数值字符串且无 `allowed` 列表）只是 minor，不应据此把正常路径降为 `partial`；非数值字符串参数只有在值不在 `allowed` 列表时才记 major `P3`。若案例提供多个候选方案且题面要求比较或解释，保留 `candidate_audits` 的全部条目与排序理由。

## 5. 异常与边界

- 输入缺失（无候选方案、无资源契约、无预算/时间上限）：照常输出，状态降为 `needs_input` 或 `partial`，在 `uncertainty` 与 `confirmations` 标明缺什么；绝不补造价格、库存、文献或测量值。
- 状态语义：`status=complete` 仅表示修订方案通过六要素审计与算术验证且输入含资源契约，不等于执行批准；资源/价格/排期仍是组织方前瞻性规划输入，安全/伦理/排期确认完成前不得当作已批准执行。只有 major/blocking 剩余缺陷、不可行约束或缺少资源契约才会降为 `partial`，minor 缺陷（D1、P6、V4 等）不改变状态。
- 约束冲突（样本量下限 > 资源允许上限、参数域与设备量程无交集、设备被订满）：给出阻塞构造的缺口数值与可行替代方向（加预算、加机时、换设备/材料），状态 `partial`。
- 无法解析的 JSON 或路径错误：`solve` 仍写出 `status=failed` 的结果并给出可读诊断，退出码非 0。
- 规划情景声明：资源/价格/排期契约是组织方的前瞻性规划输入，不等同于真实实验室、供应商报价或安全/伦理批准，结果中始终保留该边界说明。

## 6. 合成示例（虚构数据）

```sh
python3 -B "$S/scripts/plan_tool.py" demo demo-out
```

输入 `assets/demo_case.json` 是自造的酶抑制实验案例：3 个候选方案分别存在无阳性对照、缺货底物、参数越界、预算/时间超限、风险条目空泛等缺陷。`demo-out/` 产出 `result.json`、`revision_notes.md`、`comparison.json`、`comparison.md`（自造样例对比，不代表官方评分）；可用 `verify` 对 `result.json` 复算。

## 7. 自测与限制

回归测试位于仓库 `tests/test_experiment_plans_skill.py`（65 项），可在仓库根目录运行 `python3 -B -m unittest discover -s tests -p "test_experiment_plans_skill.py" -v`。`verify` 会先按规范结构归一化 `revised_plan`（如 `"24 samples"` 解析为 24、`"37 °C"` 与数值域 37 等价，键名别名不再误报），再复核状态取值、`uncertainty` 非空、安全确认项存在、`output_contract` 字段齐全、预算/时间/机时/库存、参数域与 `allowed` 列表越界（错误），并把非数值参数缺域、判读标准缺失，以及 `partial` 结果在 `validation.infeasible` 已声明不可行时的预算/时间/机时/库存/样本量下限越界记为建议项（仅 `status=complete` 或未声明不可行时才计错误）。工具不做文献真实性核验、安全/伦理审批或供应商询价；有限参数域和设备量程须来自输入契约或实际手册；预算/时间/样本量下限只从明确的上限键识别，接受数值、「数值+单位/币种」、带「不超过/at most/≤」前缀或「含税/total」后缀的简洁文本、`{"value": 6}`/`{"hours": 30}`/`{"minutes": 180}` 类字典值与「预算上限/总时间上限/最少样本量」等中文键，含 `bookings`/`slots` 的契约同层上限也会被识别；叙述性文本、日期字符串以及名称带 `min`/秒/循环/读数等参数语义的键不会被误当作小时上限；来源容器中的纯字符串条目也会收作来源。启发式键名提取对完全自定义的字段命名可能漏检，遇到未映射字段时按 `inspect` 输出手工映射并保留原始记录。
