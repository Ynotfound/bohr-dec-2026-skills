# 提交说明：experiment-optimize

- 对应赛题：Bohrium December 2026 Skill 挑战，`challenge-ec02b694` —— Constrained Optimization of Experimental Parameters（实验参数的约束优化）。
- 声明：本文所有运行数字均来自本 Skill 自带的自造合成样例（`assets/*.json`，均标记 `fictional: true`），仅用于复现与对照，**自造样例，不代表官方评分**，也不代表任何真实实验结果。

## 好任务

赛题场景是实验参数的约束优化：在离散/连续参数域上，根据解析公式或有限历史数据预测实验响应，同时满足硬/软约束、成本与机时预算合同，审计已有候选方案，诊断不可行冲突，并给出可执行的分轮实验计划与输出合同字段映射。它同时考察建模正确性、约束与预算语义、对“无解”的诚实处理、对不确定性的表达以及结果可复核性，适合用零依赖、确定性的本地工具完成，而不需要真实仪器或在线服务。

## 好作品

- 交付物：`SKILL.md`、`references/input-spec.md`（输入字段与 spec override）、`references/methods.md`（算法与判定规则）、`references/output-schema.md`（输出字段）、`assets/` 五个虚构资产（`demo_case.json`、`fit_case.json`、`conflict_case.json`、`organizer_case.json` 与 `spec_template.json`）、`scripts/` 七个 Python 标准库脚本、测试文件、许可证与仓库地址。
- 核心设计：先用 `opt_normalize` 将自由格式 case 规范化为可校验 spec（支持嵌套作用域、响应名/附加响应别名、响应上下限 `R_response_limit*`、`math.`/`ln()`/比较短语/单 `=` 表达式清洗、嵌套预算/预约字典、带单位单价/数量、顶层 `domain` 参数字典、`in`/`not in` 约束映射与 `sources` 字典证据；未知参数/变量的约束降级为 unsupported 并保留告警与历史数据清洗），再由 `opt_model` 在有限网格上以 Decimal 精确计算成本/时间/响应/约束，由 `opt_solver` 一次性产出推荐方案、近优区间、成本-响应前沿、候选审计与修复、不可行 MUS 与放宽建议、分轮搜索与预算核对、敏感性、`basis_and_risks`、实验方案（假设/变量/对照/步骤/资源/判读）、`baseline_comparison` 与内部复核；输入含 `output_contract` 时 `solve` 默认自动完成合同字段映射与复核（`--contract` 仅作兼容，`--no-contract` 可关闭）；`compose` 可把规范字段映射到输出合同并补 fills，`verify` 通过独立重算逐项核对；任何输入或内部错误都不会以 traceback 崩溃，而是写出 `status=undetermined` 的诚实结果（`diagnostics.error` 记录原因，合同字段保持 null 并列入 `contract_gaps`），此时 CLI 退出码为 1，避免把回退误当成功；自动映射或复核阶段若抛错只记警告，不会丢弃已求出的方案。
- 脚本：`opt_expr.py`（AST 白名单安全表达式）、`opt_io.py`（数值/单位/合同字段映射，含 `basis_and_risks` 等新别名）、`opt_normalize.py`、`opt_model.py`、`opt_solver.py`、`opt_report.py`、`optplan.py`（CLI：`inspect/solve/compose/verify/demo`，`solve` 默认在输入含 `output_contract` 时自动映射，支持 `--contract` 兼容、`--no-contract` 与错误回退）。全部仅用标准库，无随机数、无本机时钟、无本地化格式依赖，同一输入重复运行输出一致。
- 测试：测试文件共 30 个 unittest 用例，覆盖表达式安全、单位换算、规范化校验、约束语义、求解结果、替代模型拟合、冲突诊断、搜索计划、基线、compose/verify、CLI、合同别名与变体输入、带单位数值/`^` 与 Unicode 表达式/引文式证据解析、失败隔离（validation 汇总或合同映射抛错时不丢方案）、错误回退、资产与卫生检查；Round4 新增表达式清洗/响应上下限/嵌套预算预约/未知约束降级隔离、`organizer_case.json` 的规范化-求解-合同映射-基线-确定性，以及 CLI 默认自动映射与 `--no-contract` 组装流程；Round5 新增 `compose --fills` 文件缺失只告警并继续、顶层 `domain` 参数字典回退、`in`/`not in` 约束映射为 `allowed`/`forbidden`，以及缺失 `method`/`owner` 的校验项与缺失文本的风险项不再出现 `"null"`/`"None"` 字符串。运行命令与结果：`python -B -X utf8 tests/test_experiment_optimize_skill.py` → `Ran 30 tests ... OK`（约 10–15 秒，随机器波动）。

## 好效果

以下数字均由随附脚本在本仓库的自造合成样例上运行得到，可用 `python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py demo`、`inspect`、`solve --case /skills/weekly-skill/assets/<name>.json` 与 `verify` 复现（**自造样例，不代表官方评分**）。

### 1. demo_case.json（解析响应、硬/软约束、预算与机时合同）

- 枚举 180 个网格点：硬可行 122，完全可行 106（`feasible_fraction` 0.5889）。
- 推荐方案：`solvent=acetone`、`temperature_c=60 degC`、`time_min=30 min`、`catalyst_pct=2 mol%` → 预测 `yield_pct = 67 %`（声明不确定度 1.5，容差 2），成本 198.9 CNY，机时 0.5 h；紧约束 `K1`、`R_budget`。
- 近优区间：band 2.0（声明容差），区间内 3 个方案，占完全可行点 2.83%；推荐点 `allowed_range` 随结果给出。
- 成本-响应前沿 13 行：最低成本上限 106.45 CNY 起，直到 67 % 的预测最优；`loss_vs_optimum` 标出各成本上限下放弃的响应。
- 敏感性（单因素）：关键参数 `solvent`、`temperature_c`（impact_ratio 0.2791）、`catalyst_pct`（0.2442）；`time_min` 为 0.1767，未达 0.2 阈值。
- 候选方案审计：`plan-a` 可行（62.75 % @ 170.15 CNY）；`plan-b` 因违反 `K1`、`R_budget` 被修复（`temperature_c` 70→60、`time_min` 45→30，距离 2.0 步）后正好落到推荐方案；`plan-c` 修复 0.5 步（`temperature_c` 55→60）。
- 分轮搜索计划：3 个运行/轮、最多 3 轮；第 1 轮新增成本 567.35 CNY，最坏情况 1702.05 ≤ 总预算 2000 CNY，最坏新增 8 次运行，`within_budget=true`；6 条停止条件（接受、矛盾、无改善、轮数、预算、实测不可行）。

**同一模型下的基线对照**（朴素基线由同一枚举与响应模型重算，再用原始约束回评）：

| 策略 | 方案 | 预测响应 | 成本 (CNY) | 相对推荐 | 原始约束 |
| --- | --- | --- | --- | --- | --- |
| 本 Skill | acetone / 60 degC / 30 min / 2 mol% | 67 % | 198.9 | — | 全部满足 |
| 忽略全部约束与预算 | acetone / 70 degC / 60 min / 2.0 mol% | 71.2 % | 223.0 | 响应 +4.2，成本 +24.1 | 3 项违反 |
| 忽略预算合同、保留其余约束 | acetone / 60 degC / 45 min / 2.0 mol% | 67.75 % | 209.75 | 响应 +0.75，成本 +10.85 | 1 项违反 |

基线说明“预测更高”的方案会多花预算或违反约束，推荐方案是在全部硬/软约束与预算内的最优。

### 2. fit_case.json（仅历史数据，替代模型拟合）

- 19 条历史记录中 16 条可用、3 条被排除（H17 缺响应、H18 类别水平 `type_c` 未声明、H19 响应为非数值 `pending`）。
- 拟合 `quadratic_ols`：R² 0.999238，RMSE 0.116872，残差自由度 9（无可用解析式时自动回退线性 OLS / 最近邻 / 均值）。
- 推荐方案：`flow_rate_ml_min=6`、`bath_temp_c=50 degC`、`catalyst_type=type_b` → 预测 `extraction_pct = 85.2698 %`（替代模型预测标准误 0.0572，`extrapolation=false`），成本 129.2 CNY，0.8 h；紧约束 `K1`、`R_budget`。
- 40 个网格点中 25 个完全可行（0.625）；近优 band 6.0 内 3 个方案（占 0.24）；关键参数 `flow_rate_ml_min`（impact_ratio 0.4572）、`catalyst_type`（0.3818）。
- 候选方案：`plan-x`、`plan-y` 可行；`plan-z` 违规后被修复到 `flow_rate_ml_min=10, bath_temp_c=50, catalyst_type=type_a`。

### 3. conflict_case.json（约束冲突，无可行解）

- `status=no_feasible`，`recommended_plan=null`；最小不可满足子集 `["K2", "R_budget"]`，两者都是“单独去掉即可恢复可行”。
- 放宽 `K2`：放开 `catalyst_pct` 上界以允许 `catalyst_pct=1.5`（超 0.5 参数单位），最小违反点 `temperature_c=60, catalyst_pct=1.5`。
- 放宽 `R_budget`：成本上限从 130 至少提高到 164（+34 CNY），最小违反点 `temperature_c=60, catalyst_pct=2`（此时成本恰为 164）。
- 候选 `plan-q` 为 `infeasible` 且无可修复目标；`escalate_to_human=true`；`search_strategy.runnable=false` 并提示先解决冲突；摘要与异常处理明确“不要执行任何方案”。

### 4. demo_case.json + spec_template.json override

- 叠加示例 override（新增 `K5`、`K6`，容差改为 2.5，增加示例假设）后仍为 `optimal`：硬可行 118、完全可行 96，推荐方案不变，`binding_constraints` 为 `["K1","K5","K6","R_budget"]`，`response_metrics.tolerance=2.5`，`assumptions` 含 `Example assumption`。

### 5. 变体合同与诚实回退（测试内构造的虚构变体 `fictional-variant-002`）

- 输入写法：参数用 `domain: {min: 40, max: 80, step: 20}` 字典（`temp_c`，符号 `T`）与离散 `values: [1, 2, 4]`（`flow`）；响应用 `response_definition`，表达式直接写参数 `name`：`10 + 0.1 * temp_c + (2 if flow == 4 else 0)`，容差/不确定度为 `{"value": 0.5}` / `{"value": 0.2}`；资源用 `resource_contract` + `price_items` + `booking_contract`；约束拆成 `hard_constraints`（H1：`temp_c <= 70`）与 `soft_constraints`（S1：`flow >= 2`）；候选用 `candidate_plan_versions`；另有 2 条 `required_validation` 与 8 个 `output_contract.required_fields`。
- 求解：9 个网格点、硬可行 6、完全可行 4（`feasible_fraction` 0.4444）；推荐 `temp_c=60`、`flow=4` → `sigma_cp = 18 MPa`，成本 6.2 USD（E1 1.2 + L1 5.0）；近优带 0.5 内 1 个方案（占 0.25）；候选 `v1` 可行，`v2` 违反 H1 后被修复到 `(60, 4)`（距离 1.0 步）。
- 顶层 `constraints` 精简列出 `H1、S1、D_temp_c、R_budget`，`status_on_recommended` 均为 `satisfied`；`validation.status=all_automated_checks_passed`（2 条精简 `required_checks` + 5 条只含 `{id, status}` 的 `automated_checks`，末项为 `D_all_parameters`，`violated`/`violated_soft` 均为空）。
- `solve` 自动映射（或 `--contract`）一次写出最终结果：8 个合同字段全部 `mapped`、`contract_gaps=[]`、`verification: passed`（`best_plan`→`recommended_plan`、`stop_criteria`→`search_strategy`、`plan_audit`→`candidate_plans`、`validation_checks`→`validation`、`risk_list`→`risks`）；随后 `verify` 退出码 0。
- 诚实回退：`{"case_id": "broken-1", "parameters": [{"name": "x", "min": 5, "max": 1}]}` 经 `solve --out` 写出 `status: undetermined`、`case_id: broken-1`、`diagnostics.error: InputError: invalid case specification: parameter x: min > max`、`validation.status: not_run`、`provenance.change_records` 含 `fallback:` 记录，退出码 1 且无 traceback；`--spec` 指向缺失文件时同样写出回退结果并退出码 1；缺失输入文件时 `solve`（未给 `--out`）与 `inspect` 均退出码 1 且无 traceback。

### 6. 健壮解析与失败隔离（测试内构造的虚构变体 `fictional-r3-003`）

- 输入写法：参数取值/边界/步长写作带单位字符串（`["40 degC", "60 degC", "80 degC"]`、`"10 min"`/`"30 min"`、步长 `"10 min"`）；响应表达式带 `^` 与首部 `yield_pct = `；约束用中文/文本与 `rule` 字段（`T + 0.2*hold ≤ 76`、`hold >= 10 AND T <= 70`）；历史行与候选 `setpoints` 也用带单位字符串；`sources` 用 `citation`+`quote` 结构。
- 解析：参数域归一为数值 `[40, 60, 80]` 与 `(10, 30, 10)`；响应表达式规范为 `40 + 0.5*T - 0.002*(T - 60)**2 - 0.1*hold`；两条约束均为 `expr` 且 `≤`→`<=`、`AND`→`and`；历史与候选参数归一为 `{"temp": 60, "hold": 20}`；证据条目的 `item` 取 `quote`、`source` 取 `citation`。
- 求解：9 个网格点、硬可行 6、完全可行 6（`feasible_fraction` 0.6667）；推荐 `temp=60 degC`、`hold=10 min` → `yield_pct = 69 %`；约束清单 `C1、C2、D_hold` 全部 `satisfied`，`validation.status=all_automated_checks_passed`（4 条 `automated_checks`）；候选 `p1` 为 `feasible`；结果 JSON 约 21.9KB。
- 失败隔离：把 `_validation_block` 替换为抛错函数后求解仍为 `optimal`，仅 `validation.status=not_run` 并附 `error`；把 `compose_result` 替换为抛错函数后 `solve_case(..., compose=True)` 仍保留 `optimal` 推荐方案，只在 `diagnostics.warnings` 记录 `contract mapping skipped: ...` 并在 `provenance.change_records` 追加一条以 `solve:` 开头的记录。
- 体积对照（自造样例 `demo_case.json`）：结果 69513 B（早期基线）→ 74686 B（完整复制约束原文的写法）→ 72356 B（精简后的 `constraints` 1300 B + `validation` 742 B）；完整约束原文与来源保留在 `diagnostics.constraints_applied`。

### 7. organizer_case.json（组织方风格虚构案例、自动合同映射与基线）

- 输入写法：嵌套 `bounded_parameter_optimization` 作用域 + `sources` 字典证据（`title`/`locator`/`quote`）；参数 `temp_c` 40–80 步长 10、`flow` [1,2,3]、`mode` [batch, continuous]；响应用 `yield_pct = (45 if mode == 'batch' else 42) + 0.5*temp_c - 0.004*(temp_c-60)^2 + 2*flow` 并声明 `min=60`、`max=95`；硬约束 H1 用 `{"constraint": "yield_pct >= 65"}`、H3 用单 `=` 表达式 `flow = 3 or temp_c <= 60`、H4 为带 `=` 条件的 implies；资源用 `budget: {per_run: 60, total: 400}`、`price_items` 单价 `"$0.50/kWh"`/`"2.5 USD/mL"`/数值 12 与 `booking_contract: {max_runs: 6, max_total_hours: 2}`；候选 v1/v2/v3、校验 V1–V3、`output_contract.required_fields` 14 个字段（含 `basis_and_risks`、`confirmation_items`、`best_plan`、`key_parameters`、`cost_and_time`、`candidate_plan_audit`、`validation_checks`）。
- 规范化：假设抽入 `hypothesis_text`；`yield_pct` 表达式清洗为 `(45 if mode == 'batch' else 42) + 0.5*temp_c - 0.004*(temp_c-60)**2 + 2*flow`（`^`→`**`）；响应上下限转为 `R_response_limit`（`yield_pct <= 95`）与 `R_response_limit_2`（`yield_pct >= 60`）；H1 解析为 `expr` 表达式 `yield_pct >= 65`（响应名别名生效），H3 为 `flow == 3 or temp_c <= 60`，H4 为 `implies(mode == 'continuous' -> temp_c <= 60)`；资源解析出单次预算 60、总预算 400、预约 `max_runs=6`/`available_hours=2.0`、三项单价 0.5/2.5/12；证据首条为“Fictional catalyst study 2025: Yield rises up to 60 degC then plateaus”（来源 Table 2）；`validate_spec` 无错误。
- 求解：30 个网格点、硬可行 16、完全可行 11（`feasible_fraction` 0.3667）；推荐 `temp_c=60`、`flow=3`、`mode=batch` → `yield_pct=81 %`，成本 38.85 USD，机时 1.8 h，紧约束 `R_time`；近优带 2.0 内 2 个方案（占完全可行 0.1818）；关键参数 `temp_c`（impact_ratio 0.7945）、`mode`（0.2055）、`flow`（0.137）；10 条 `constraints`（H1–H4、S1、D_temp_c、R_budget、R_time、R_response_limit、R_response_limit_2）在推荐点全部 `satisfied`。
- 候选与基线：`v1` 可行、`v2` 违反后修复（1.0 步到 `(60,3,batch)`）、`v3` 可行但违反软约束 S1；同模型基线 `naive_unconstrained_grid_opt` 选 `(80,3,batch)` 预测 89.4%（成本 46.85，超 `temp_c` 上限 10 且超时 0.3 h），`ignore_budget_contract` 选 `(70,3,batch)` 预测 85.6%（成本 42.85，超时 0.05 h），二者 `feasible_in_original=false`。
- 合同与可复核：`solve` 默认自动映射 14 个合同字段（`basis_and_risks`→`basis_and_risks`、`confirmation_items`→`confirmations`、`best_plan`→`recommended_plan`、`key_parameters`→`parameters`、`cost_and_time`→`resources`、`candidate_plan_audit`→`candidate_plans`、`validation_checks`→`validation` 等），`contract_gaps=[]`，`provenance.verification.passed=true`，结果 JSON 75,575 B；重复求解字节级一致；`--no-contract` 关闭自动映射、`compose` 可随后补齐。

### 8. 末轮精修（缺失 fills 与 `fictional-r5-domain` 变体）

- 缺失 `--fills`：`compose` 传入不存在的 fills 路径时打印 `warning: fills file not found ...; continuing without fills`，仍完成 3 个合同字段映射（`gaps: lab_contact_note`）、`verification: passed`、退出码 0，并写出结果文件。
- 顶层 `domain` 字典回退：`domain` 写成“参数名 → 域对象/取值列表”（`temp_c` 40–60 步长 10、`mode` 取 `batch/continuous/fed`），在没有参数列表时解析出 2 个参数；约束 `op: in` 映射为 `allowed`、`op: not in` 映射为 `forbidden`，`unsupported_constraints` 为空。
- 求解：9 个网格点；推荐 `temp_c=60`、`mode=batch` → `yield_pct = 80 %`（`continuous` 得 85、`fed` 得 90 但分别被 C1/C2 排除），C1/C2 与 `D_temp_c` 均为 `satisfied`。
- 缺省字段卫生：`required_validation` 条目缺 `method`/`owner` 时规范为空字符串（结果 `required_checks` 不出现这两个键），缺文本的 `risks` 条目 `text` 规范为空字符串，不再出现 `"null"`/`"None"` 字符串。

### 已知限制

- 只做有限域精确枚举（网格点上限 200000，单参数步长水平上限 20000）；无步长的连续参数默认取 5 个等距水平并记入假设，可能漏掉水平之间的更优点。
- 替代模型仅支持二次/线性 OLS（带贪心共线性剔除）与最近邻/均值回退，不含高斯过程或贝叶斯优化；外推会被标记为风险，历史中未出现的类别水平无法预测。
- 容差未声明时近优区间与停止阈值默认取预测最优的 2%；成本与机时是输入合同价的计划估算，不是报价。
- 不可行诊断只在硬约束上做删减法求 MUS，放宽建议由最小超限见证点生成，是否放宽须由人确认。
- 搜索计划是固定模板（第 1 轮确认 + 相异备选，后续轮按同等预算预留），不执行真实实验、不回写测量值。
- 输出合同字段映射依赖字段名/描述关键词，未匹配项在 `contract_gaps` 中明确列出而非猜测填充；变体输入只覆盖文档列出的别名与嵌套位置，未识别的键名不会猜测。
- 表达式清洗与容错（`math.`/`ln()`、比较短语、单 `=`、响应名别名、响应上下限自动约束）只覆盖文档列出的形式；未知参数/变量或无法解析的约束会保留为 `unsupported` 并进入 risks/confirmations，不会被猜测执行。
- 证据与来源只引用 `/input` 中实际可读的文本或 PDF 文本；扫描版 PDF、图片或缺失原文不会凭空补齐。
- 错误回退只保证写出诚实结果（`status: undetermined` + `diagnostics.error`，CLI 退出码 1），不会自动修正输入。
- 测试仅覆盖自造合成样例与本地 CLI，未在官方赛题数据上运行。

### 复现命令

```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py demo
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /skills/weekly-skill/assets/fit_case.json --out /tmp/fit_result.json
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py verify --case /skills/weekly-skill/assets/fit_case.json --result /tmp/fit_result.json
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /skills/weekly-skill/assets/organizer_case.json --out /tmp/organizer_result.json
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py verify --case /skills/weekly-skill/assets/organizer_case.json --result /tmp/organizer_result.json
```
