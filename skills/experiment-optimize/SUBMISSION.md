# 提交说明：experiment-optimize

- 对应赛题：Bohrium December 2026 Skill 挑战，`challenge-ec02b694` —— Constrained Optimization of Experimental Parameters（实验参数的约束优化）。
- 声明：本文所有运行数字均来自本 Skill 自带的自造合成样例（`assets/*.json`，均标记 `fictional: true`），仅用于复现与对照，**自造样例，不代表官方评分**，也不代表任何真实实验结果。

## 好任务

赛题场景是实验参数的约束优化：在离散/连续参数域上，根据解析公式或有限历史数据预测实验响应，同时满足硬/软约束、成本与机时预算合同，审计已有候选方案，诊断不可行冲突，并给出可执行的分轮实验计划与输出合同字段映射。它同时考察建模正确性、约束与预算语义、对“无解”的诚实处理、对不确定性的表达以及结果可复核性，适合用零依赖、确定性的本地工具完成，而不需要真实仪器或在线服务。

## 好作品

- 交付物：`SKILL.md`、`references/input-spec.md`（输入字段与 spec override）、`references/methods.md`（算法与判定规则）、`references/output-schema.md`（输出字段）、`assets/` 四个虚构样例与模板、`scripts/` 七个 Python 标准库脚本、测试文件、许可证与仓库地址。
- 核心设计：先用 `opt_normalize` 将自由格式 case 规范化为可校验 spec（可叠加 override，保留未支持约束告警与历史数据清洗），再由 `opt_model` 在有限网格上以 Decimal 精确计算成本/时间/响应/约束，由 `opt_solver` 一次性产出推荐方案、近优区间、成本-响应前沿、候选审计与修复、不可行 MUS 与放宽建议、分轮搜索与预算核对、敏感性、风险/确认/异常与内部复核；`solve --contract` 可在同一次运行内完成合同字段映射与复核；`compose` 把规范字段映射到输出合同，`verify` 通过重算逐项核对；任何输入或内部错误都不会以 traceback 崩溃，而是写出 `status=undetermined` 的诚实结果（`diagnostics.error` 记录原因，合同字段保持 null 并列入 `contract_gaps`），此时 CLI 退出码为 1，避免把回退误当成功；`--contract` 的映射或复核阶段若抛错只记警告，不会丢弃已求出的方案。
- 脚本：`opt_expr.py`（AST 白名单安全表达式）、`opt_io.py`（数值/单位/合同字段映射）、`opt_normalize.py`、`opt_model.py`、`opt_solver.py`、`opt_report.py`、`optplan.py`（CLI：`inspect/solve/compose/verify/demo`，`solve` 支持 `--contract` 与错误回退）。全部仅用标准库，无随机数、无本机时钟、无本地化格式依赖，同一输入重复运行输出一致。
- 测试：测试文件共 27 个 unittest 用例，覆盖表达式安全、单位换算、规范化校验、约束语义、求解结果、替代模型拟合、冲突诊断、搜索计划、基线、compose/verify、CLI、合同别名与变体输入、带单位数值/`^` 与 Unicode 表达式/引文式证据解析、失败隔离（validation 汇总或 `--contract` 映射抛错时不丢方案）、错误回退、资产与卫生检查。运行命令与结果：`python -B -X utf8 tests/test_experiment_optimize_skill.py` → `Ran 27 tests ... OK`（约 10-15 秒，随机器波动）。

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
- `solve --contract` 一次写出最终结果：8 个合同字段全部 `mapped`、`contract_gaps=[]`、`verification: passed`（`best_plan`→`recommended_plan`、`stop_criteria`→`search_strategy`、`plan_audit`→`candidate_plans`、`validation_checks`→`validation`、`risk_list`→`risks`）；随后 `verify` 退出码 0。
- 诚实回退：`{"case_id": "broken-1", "parameters": [{"name": "x", "min": 5, "max": 1}]}` 经 `solve --out` 写出 `status: undetermined`、`case_id: broken-1`、`diagnostics.error: InputError: invalid case specification: parameter x: min > max`、`validation.status: not_run`、`provenance.change_records` 含 `fallback:` 记录，退出码 1 且无 traceback；`--spec` 指向缺失文件时同样写出回退结果并退出码 1；缺失输入文件时 `solve`（未给 `--out`）与 `inspect` 均退出码 1 且无 traceback。

### 6. 健壮解析与失败隔离（测试内构造的虚构变体 `fictional-r3-003`）

- 输入写法：参数取值/边界/步长写作带单位字符串（`["40 degC", "60 degC", "80 degC"]`、`"10 min"`/`"30 min"`、步长 `"10 min"`）；响应表达式带 `^` 与首部 `yield_pct = `；约束用中文/文本与 `rule` 字段（`T + 0.2*hold ≤ 76`、`hold >= 10 AND T <= 70`）；历史行与候选 `setpoints` 也用带单位字符串；`sources` 用 `citation`+`quote` 结构。
- 解析：参数域归一为数值 `[40, 60, 80]` 与 `(10, 30, 10)`；响应表达式规范为 `40 + 0.5*T - 0.002*(T - 60)**2 - 0.1*hold`；两条约束均为 `expr` 且 `≤`→`<=`、`AND`→`and`；历史与候选参数归一为 `{"temp": 60, "hold": 20}`；证据条目的 `item` 取 `quote`、`source` 取 `citation`。
- 求解：9 个网格点、硬可行 6、完全可行 6（`feasible_fraction` 0.6667）；推荐 `temp=60 degC`、`hold=10 min` → `yield_pct = 69 %`；约束清单 `C1、C2、D_hold` 全部 `satisfied`，`validation.status=all_automated_checks_passed`（4 条 `automated_checks`）；候选 `p1` 为 `feasible`；结果 JSON 约 21.9KB。
- 失败隔离：把 `_validation_block` 替换为抛错函数后求解仍为 `optimal`，仅 `validation.status=not_run` 并附 `error`；把 `compose_result` 替换为抛错函数后 `solve_case(..., compose=True)` 仍保留 `optimal` 推荐方案，只在 `diagnostics.warnings` 记录 `contract mapping skipped: ...` 并在 `provenance.change_records` 追加一条以 `solve:` 开头的记录。
- 体积对照（自造样例 `demo_case.json`）：结果 69513 B（早期基线）→ 74686 B（完整复制约束原文的写法）→ 72356 B（精简后的 `constraints` 1300 B + `validation` 742 B）；完整约束原文与来源保留在 `diagnostics.constraints_applied`。

### 已知限制

- 只做有限域精确枚举（网格点上限 200000，单参数步长水平上限 20000）；无步长的连续参数默认取 5 个等距水平并记入假设，可能漏掉水平之间的更优点。
- 替代模型仅支持二次/线性 OLS（带贪心共线性剔除）与最近邻/均值回退，不含高斯过程或贝叶斯优化；外推会被标记为风险，历史中未出现的类别水平无法预测。
- 容差未声明时近优区间与停止阈值默认取预测最优的 2%；成本与机时是输入合同价的计划估算，不是报价。
- 不可行诊断只在硬约束上做删减法求 MUS，放宽建议由最小超限见证点生成，是否放宽须由人确认。
- 搜索计划是固定模板（第 1 轮确认 + 相异备选，后续轮按同等预算预留），不执行真实实验、不回写测量值。
- 输出合同字段映射依赖字段名/描述关键词，未匹配项在 `contract_gaps` 中明确列出而非猜测填充；变体输入只覆盖文档列出的别名与嵌套位置，未识别的键名不会猜测。
- 错误回退只保证写出诚实结果（`status: undetermined` + `diagnostics.error`，CLI 退出码 1），不会自动修正输入。
- 测试仅覆盖自造合成样例与本地 CLI，未在官方赛题数据上运行。

### 复现命令

```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py demo
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /skills/weekly-skill/assets/fit_case.json --out /tmp/fit_result.json
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py verify --case /skills/weekly-skill/assets/fit_case.json --result /tmp/fit_result.json
```
