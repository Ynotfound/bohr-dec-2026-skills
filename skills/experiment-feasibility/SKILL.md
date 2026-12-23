---
name: experiment-feasibility
description: "审查科研实验方案在设备、材料、时间、成本、样本、参数域与伦理安全约束下是否可开工。读取 case.json 中的来源、资源/价格/排期契约、有限参数域与 3 个版本化候选方案，逐项复算预算、机时、库存、样本量与日历排期，输出每版结论、阻塞位置、条件、证据定位和不确定性。Use for versioned feasibility review of experimental plans against resource, price, booking, parameter-domain, sample and approval contracts."
---

# Experiment Feasibility · 实验方案可行性审查

把版本化候选实验方案逐条对到实际材料上：先读题面与案例文件，再运行确定性脚本复算硬约束，最后由你结合原文补齐无法自动判定的定性项。只依赖 Python 3.10+ 标准库，离线、确定性、不编造缺失数据。

## 1. 先读材料，确认输入

1. 通读 `/input/task.md` 与 `/input/case.json`，列出实际文件（来源、SOP、设备清单、采购/排期契约、审批表单）。材料若引用额外文件（`file`/`path`），打开原文件核对；PDF 需要文本层或 OCR 工具时记录限制。
2. 运行 `inspect` 查看实际识别结果：case_id、来源数、资源契约与上限、参数域、候选方案及版本、审批条目、output_contract 字段、警告与假设。启发式识别不到的字段，用 `references/schema.md` 的别名表调整输入副本或在结果中补录，不要假装已识别。
3. 记录 `output_contract` 必须返回的每个字段与 `case_id`。所有结论必须带原文定位（方案字段路径 + 契约资源 ID 或来源 ID），不得编造设备、价格、库存、文献或审批状态。

## 2. 工作流

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/review.py" inspect /input/case.json
python3 -B "$S/scripts/review.py" run /input/case.json --out /app/output/result.json --work /app/work
python3 -B "$S/scripts/review.py" verify /app/output/result.json /input/case.json
```

1. **尽早落盘**：`run` 先写一份诚实占位结果，再写入完整复算结果。产物含 `result.json`（映射到 `output_contract` 全部字段）、`review_table.md`（人读审查表）、`version_delta.json`（版本差异）、`evidence_index.json`（证据索引）。空间不足时只保留 `result.json`。
2. **七类检查**：假设与变量、对照、设备与材料、时间与成本、参数范围、风险与异常、伦理与安全。每项给出 `pass`/`conditional`/`unknown`/`fail` 与判定理由；方案没写或契约未提供一律记 `unknown` 或条件，不能当成已满足。
3. **真实算术**：按契约复算，不信任方案自报数字。
   - 成本 `C(n)=c_fix+c_var*n`（材料单价与设备费率取契约；自报成本/小时/天数与复算不符单独记冲突）。
   - 活跃工时按步骤并行组取最大再求和；日历排期 = 最早开工（审批周期、采购货期与计划开工取最大）+ 等待天数 + ceil(活跃工时/每日工时)，对照 `deadline_days`。
   - 设备占用（固定+每样本×n）≤ 可用机时−已预订；材料需求 = 固定+每样本×n ≤ 库存；样本量 ≤ 可用样本数、≥ 最小样本量并在有限域内。
   - 给出 `max_n` 及绑定约束；超限时列出超额与缺口。用有理数精确计算，输出同时带 `_exact`。
4. **版本比较**：按 `version` 排序比较相邻版本的已解决/新增/持续问题，按结论与阻塞数排序选择推荐版本；**不要默认最新版本最好**，若较新版本回退须在 `version_comparison.regressions` 标明并解释。
5. **定性补齐与复核**：运行 `verify` 独立复算；若契约字段映射为 `null`，由你阅读材料后在 `/app/output/result.json` 补齐，并把实际值同步到 `output_contract_fields`。不要改动脚本算出的算术、结论与定位去迎合预期；发现输入有歧义时保留两版并写入 `uncertainty`。

## 3. 判定口径

- `feasible`：七类均无阻塞/重大缺陷，无关键未知。
- `conditionally_feasible`：无硬阻塞，但有必须满足的条件（待批审批、货期触发的最晚下单/开工日、需替换材料、需专家确认等）；`conditions` 逐条写清动作与截止日。
- `infeasible`：至少一个硬约束被违反（超预算、超时、超机时、超库存、超样本量、参数越界、设备不可用、审批被拒或排期必误期）。
- `insufficient_information`：无硬违反，但关键字段或契约缺失导致无法核实。
- `complete`/`partial`/`needs_input`/`failed` 是整体状态；`partial` 表示存在关键未知或映射缺口；材料缺失、无法判断与运行失败分开说明。

## 4. 限制与异常

- 只审查可行性，不执行实验、不做数据分析或论文写作；不替代真实实验室排期、供应商报价、安全批准或伦理审查。
- 资源、价格、排期与审批是组织方前瞻性契约；方案触发项与审批匹配基于规则和关键词筛查，命中与未命中都需人工确认。
- 非结构化方案（纯文本）只记录缺口与原文，不臆造结构化字段；无法读取或解析的输入写出 `status=failed` 诊断并保留 `case_id`。
- 脚本异常不得静默通过：把诊断写入 `result.json` 的 `uncertainty`，重跑 `verify` 前先修正。

## 5. 合成示例

`assets/demo_case.json` 是虚构的水培菠菜 Cd 吸收案例：3 个版本分别演示资源/时间/参数/对照/风险/安全缺陷，需审批与货期条件的可行版本，以及更换低价试剂后因货期与零库存回退的新版本。运行：

```sh
python3 -B "$S/scripts/review.py" demo /tmp/feasibility-demo
```

输出含 `comparison.md`（与朴素对照方法的结果比较）。所有数字仅描述虚构样例，不代表官方评分或真实报价。
