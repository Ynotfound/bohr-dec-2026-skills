---
name: experiment-feasibility
description: "审查科研实验方案在设备、材料、时间、成本、样本、参数域与伦理安全约束下是否可开工。读取 case.json 中的来源、资源/价格/排期契约、有限参数域与 3 个版本化候选方案，逐项复算预算、机时、库存、样本量与日历排期，识别方案自相矛盾、缺页/来源文件缺失与超长文档截断，输出每版结论、阻塞位置、条件、证据定位、不确定性与自查结果。结果以紧凑 JSON 写出，输出契约字段用引用映射记录。Use for versioned feasibility review of experimental plans against resource, price, booking, parameter-domain, sample and approval contracts, including contradiction and missing-material checks."
---

# Experiment Feasibility · 实验方案可行性审查

把版本化候选实验方案逐条对到实际材料上：先读题面与案例文件，再运行确定性脚本复算硬约束，最后由你结合原文补齐无法自动判定的定性项。只依赖 Python 3.10+ 标准库，离线、确定性、不编造缺失数据。

当前版本 1.3.0（结果 schema `fr.result.v1`，含 `validation` 汇总 `fr.validation.v1`）；安装路径、依赖与维护信息见 §7。

## 1. 先读材料，确认输入

1. 通读 `/input/task.md` 与 `/input/case.json`，列出实际文件（来源、SOP、设备清单、采购/排期契约、审批表单）。材料若引用额外文件（`file`/`path`），打开原文件核对；URL/DOI 链接不算本地文件，本地二进制文件（PDF 等）只保留定位并标记 `file_binary`，不做文本抽取也不算缺失。若 PDF 等二进制附件没有可用文本（`file_binary=true`），不得编造引文或数值，应在 `uncertainty` 中注明需人工核对；若来源目录同时提供同名文本/说明文件（如 `.md`/`.txt`），可读取该文本作为核对依据。
2. 运行 `inspect` 查看实际识别结果：case_id、来源数、资源契约与上限、参数域、候选方案及版本、审批条目、output_contract 字段、警告与假设、`source_gaps`（仅本地引用的来源文件缺失）、`contract_conflicts`（重复契约条目冲突）与 `input_bytes`。启发式识别不到的字段，用 `references/schema.md` 的别名表调整输入副本或在结果中补录，不要假装已识别。
3. 记录 `output_contract` 必须返回的每个字段与 `case_id`。所有结论必须带原文定位（方案字段路径 + 契约资源 ID 或来源 ID），不得编造设备、价格、库存、文献或审批状态。

## 2. 工作流

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/review.py" inspect /input/case.json
python3 -B "$S/scripts/review.py" run /input/case.json --out /app/output/result.json --work /app/work
python3 -B "$S/scripts/review.py" verify /app/output/result.json /input/case.json
```

1. **尽早落盘**：`run` 先写一份诚实占位结果，再写入完整复算结果。产物含 `result.json`（映射到 `output_contract` 全部字段）、`review_table.md`（人读审查表）、`version_delta.json`（版本差异）、`evidence_index.json`（证据索引）。空间不足时只保留 `result.json`。`result.json` 为紧凑单行 JSON（演示 92,170 字节，约 90 KB），`output_contract_fields` 记录“契约字段 → 结果顶层键名”的引用映射（如 `{"status": "status"}`），实际值取顶层同名键；未映射字段值为 `null` 并在 `contract_mapping_notes` 说明。顶层 `validation`（`fr.validation.v1`）逐方案列出预算/工时/截止/样本量/设备/材料/参数约束的 `pass/fail/unknown/not_declared`、`hard_failures` 与 `all_hard_constraints_ok`。**不要整份读取 `result.json`**：优先用 `inspect`/`run` 的标准输出摘要、`work/review_table.md`、`work/evidence_index.json` 或按需提取字段，避免占满上下文与 token 预算。
2. **七类检查**：假设与变量、对照、设备与材料、时间与成本、参数范围、风险与异常、伦理与安全。每项给出 `pass`/`conditional`/`unknown`/`fail` 与判定理由；方案没写或契约未提供一律记 `unknown` 或条件，不能当成已满足。同一参数在同一限定组内重复且换算后取值冲突、或样本量多处不一致（按组/臂的样本量不计入总数冲突）时记 `X1`（major/fail）；同量纲单位换算等价（如 `30 min` 与 `0.5 h`）、按 `group`/`arm` 等限定词区分、文本与数值混用都不算冲突。有限参数域支持枚举列表与 `min/max/step`（按步长展开），域内比较支持同量纲单位换算（如 `0.5 h` 对 `30 min`）与参数名 token 子集模糊匹配（如 `temp` 匹配 `chamber_temp`）。
3. **真实算术**：按契约复算，不信任方案自报数字。
   - 成本 `C(n)=c_fix+c_var*n`（材料单价与设备费率取契约；自报成本/小时/天数与复算不符单独记冲突）。
   - 活跃工时按步骤并行组取最大再求和；日历排期 = 最早开工（审批周期、采购货期与计划开工取最大）+ 等待天数 + ceil(活跃工时/每日工时)，对照 `deadline_days`。
   - 设备占用（固定+每样本×n）≤ 可用机时−已预订；材料需求 = 固定+每样本×n ≤ 库存；样本量 ≤ 可用样本数、≥ 最小样本量（契约声明时）并在有限域内。
   - 替代语义：契约声明可用替代料/替代设备时，缺货/不可用状态记 `M2`/`E2`（major/conditional）并按替代资源的价格、库存、货期、机时与占用复算，不直接判为硬阻塞；没有可用替代时才记 blocking/fail。审批 `required_for` 指向方案实际使用的材料/设备 ID/名称或方案直接声明 `required_approvals` 时按直接匹配处理（无需触发关键词）；已批准但 `valid_days` 短于复算完成日只写入 `uncertainty` 与 `approval_validity` 确认项，不翻转结论。
   - 给出 `max_n` 及绑定约束；超限时列出超额与缺口。用有理数精确计算，输出同时带 `_exact`。
4. **版本比较**：按 `version` 排序比较相邻版本的已解决/新增/持续问题，按结论与阻塞数排序选择推荐版本；**不要默认最新版本最好**，若较新版本回退须在 `version_comparison.regressions` 标明并解释。
5. **定性补齐与复核**：运行 `verify` 独立复算（含裁决、算术、重大发现、`overall_verdict`、`source_gaps`、状态与契约字段引用：映射字段的值须等于顶层值且等于重算值，引用须等于 `mapped_to`；若契约映射到 `validation` 也按重算值复核）。允许在保留引擎条目不变的前提下做**增量补充**：向 `uncertainty`/`limitations` 追加条目、向 `confirmations`/`sources` 追加新条目、补充来源 `quote`（引擎引文为空时可填入，非空时只能在其后追加）或为来源增加说明字段；不得改写/删除引擎已生成的条目或引文正文，否则 `verify` 报错。若契约字段映射为 `null`，由你阅读材料后在 `/app/output/result.json` 补齐，并把实际值（而非键名）写入 `output_contract_fields[field]`；映射支持常见别名（如 `main_result`、`validation_summary`、`boundary_notes`、`resource_constraints`、`decision`、`open_questions`）。不要改动脚本算出的算术、结论与定位去迎合预期；发现输入有歧义时保留两版并写入 `uncertainty`。

## 3. 判定口径

- `feasible`：七类均无阻塞/重大缺陷，无关键未知。
- `conditionally_feasible`：无硬阻塞，但有必须满足的条件（待批审批、货期触发的最晚下单/开工日、需替换材料、需专家确认等）；`conditions` 逐条写清动作与截止日。
- `infeasible`：至少一个硬约束被违反（超预算、超时、超机时、超库存、超样本量、参数越界、设备不可用、审批被拒或排期必误期）。
- `insufficient_information`：无硬违反，但关键字段或契约缺失导致无法核实。
- `complete`/`partial`/`needs_input`/`failed` 是整体状态；`partial` 表示存在关键未知、`insufficient_information` 方案，或所有来源都既无引文也无可读文件；个别来源文件缺失不改变 `complete`（仍记入 `source_gaps` 与 `uncertainty`）；材料缺失、无法判断与运行失败分开说明。

## 4. 最小调用示例

- 输入模板：`assets/case_template.json`（虚构的酶抑制剂 IC50 检测案例；2 个版本：`v1-range` 参数越界不可行，`v2-validated` 含待批审批有条件可行；模板数字均为合成，不代表官方评分）。复制后替换为真实案例数据。
- 调用方式与完整流程：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/review.py" inspect /input/case.json
python3 -B "$S/scripts/review.py" run /input/case.json --out /app/output/result.json --work /app/work
python3 -B "$S/scripts/review.py" verify /app/output/result.json /input/case.json
```

- 示意输出：`assets/example_output.json`，首字段 `"example_only": true`，说明为“示例输出……不代表官方评分结果”。它是虚构演示 `assets/demo_case.json` 的 `result.json` 截取片段（含 `case_id`、`status`、`overall_verdict`、`selected_version`、每版裁决与算术摘要、版本对比与 `limitations`），只用于说明字段结构与接口，不是正式案例结果，也不能当作完整 `result.json` 提交。
- 自查：`verify` 重算并对比裁决、算术、重大发现、`overall_verdict`、`source_gaps`、状态与契约字段及其引用映射；返回 `{"ok": true, "errors": []}` 且退出码 0 才视为通过。

## 5. 限制与异常

- 只审查可行性，不执行实验、不做数据分析或论文写作；不替代真实实验室排期、供应商报价、安全批准或伦理审查。
- 资源、价格、排期与审批是组织方前瞻性契约；方案触发项与审批匹配基于规则和关键词筛查，命中与未命中都需人工确认。
- 非结构化方案（纯文本）只记录缺口与原文，不臆造结构化字段；引用的本地来源文件缺失记入 `source_gaps` 与 `uncertainty`，仅当所有来源都既无引文也无可读文件时才把整体状态降为 `partial`；URL/DOI 链接与本地二进制文件（PDF 等，`file_binary=true`）不算缺失，也不做文本抽取。
- 自相矛盾与完整性：同一参数同组内重复且换算后取值冲突、`sample_size` 字段与参数表中的样本量不一致（按组/臂/每组语义除外）记 `X1`；重复的契约资源条目若价格/库存/状态/机时/货期/量程冲突，保留首值并把冲突写入 `contract_conflicts`、warnings 与 `resource_contract.duplicate_conflicts`；超长来源引文（>4000 字符）与方案文本（>120000 字符）截断并分别标记 `quote_truncated`/`text_truncated`，输入超过 2,000,000 字节追加 warning。
- 输入识别容错：支持 `output_contract` 嵌套 `fields`/`required_fields`/`output_fields`、映射容器键注入 ID、常见字段别名与 `min/max/step` 参数域、审批 `required_for`/`required_approvals`；无法识别的字段仍置 `null` 或写入 `warnings`，不得臆造。
- 脚本异常不得静默通过：把诊断写入 `result.json` 的 `uncertainty`，重跑 `verify` 前先修正。

## 6. 合成示例

`assets/demo_case.json` 是虚构的水培菠菜 Cd 吸收案例：3 个版本分别演示资源/时间/参数/对照/风险/安全缺陷，需审批与货期条件的可行版本，以及更换低价试剂后因货期与零库存回退的新版本。运行：

```sh
python3 -B "$S/scripts/review.py" demo /tmp/feasibility-demo
```

输出含 `comparison.md`（与朴素对照方法的结果比较）。所有数字仅描述虚构样例，不代表官方评分或真实报价。

## 7. 版本、安装与维护

- 版本：1.3.0（2026-12）；结果 schema `fr.result.v1`（附 `validation` 汇总 `fr.validation.v1`），`generated_by` 记录工具名与版本；`result.json` 为紧凑单行 JSON，`output_contract_fields` 为引用映射，`verify` 支持引用映射复核与受限增量补充。
- 依赖：仅 Python 3.10+ 标准库；无第三方包、无网络请求，同一输入输出字节级确定。
- 安装与路径：把整个 `experiment-feasibility/` 目录放到 `/skills/weekly-skill`（`SKILL.md`、`scripts/`、`references/`、`assets/` 保持相对位置），入口 `python3 -B /skills/weekly-skill/scripts/review.py`；脚本与当前工作目录无关。
- 适用：组织方给出结构化输入、资源/价格/排期/审批契约、有限参数域与版本化候选方案的可行性预审。不适用：无契约自由文本、实验执行与数据分析、论文写作、真实供应商询价或伦理/安全审批。
- 来源与维护：仓库与提交路径见 `GITHUB_URL.txt`，许可见 `LICENSE.txt`（MIT）；修改规则或字段时同步更新 `references/rules.md`、`references/schema.md` 与单元测试。
- 配置：无需额外配置或密钥；输入/输出路径由命令行参数指定。
