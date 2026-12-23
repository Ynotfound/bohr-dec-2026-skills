# 提交说明：experiment-optimize

- 对应赛题：Bohrium December 2026 Skill 挑战，`challenge-ec02b694` —— Constrained Optimization of Experimental Parameters（实验参数的约束优化）。
- 声明：本文所有运行数字均来自本 Skill 自带的自造合成样例（`assets/*.json`，均标记 `fictional: true`），仅用于复现与对照，**自造样例，不代表官方评分**，也不代表任何真实实验结果。

## 好任务

赛题场景是实验参数的约束优化：在离散/连续参数域上，根据解析公式或有限历史数据预测实验响应，同时满足硬/软约束、成本与机时预算合同，审计已有候选方案，诊断不可行冲突，并给出可执行的分轮实验计划与输出合同字段映射。它同时考察建模正确性、约束与预算语义、对“无解”的诚实处理、对不确定性的表达以及结果可复核性，适合用零依赖、确定性的本地工具完成，而不需要真实仪器或在线服务。

## 好作品

- 交付物：`SKILL.md`、`references/input-spec.md`（输入字段与 spec override）、`references/methods.md`（算法与判定规则）、`references/output-schema.md`（输出字段）、`assets/` 四个虚构样例与模板、`scripts/` 七个 Python 标准库脚本、测试文件、许可证与仓库地址。
- 核心设计：先用 `opt_normalize` 将自由格式 case 规范化为可校验 spec（可叠加 override，保留未支持约束告警与历史数据清洗），再由 `opt_model` 在有限网格上以 Decimal 精确计算成本/时间/响应/约束，由 `opt_solver` 一次性产出推荐方案、近优区间、成本-响应前沿、候选审计与修复、不可行 MUS 与放宽建议、分轮搜索与预算核对、敏感性、风险/确认/异常与内部复核；`compose` 把规范字段映射到输出合同，`verify` 通过重算逐项核对。
- 脚本：`opt_expr.py`（AST 白名单安全表达式）、`opt_io.py`（数值/单位/合同字段映射）、`opt_normalize.py`、`opt_model.py`、`opt_solver.py`、`opt_report.py`、`optplan.py`（CLI：`inspect/solve/compose/verify/demo`）。全部仅用标准库，无随机数、无本机时钟、无本地化格式依赖，同一输入重复运行输出一致。
- 测试：测试文件共 25 个 unittest 用例，覆盖表达式安全、单位换算、规范化校验、约束语义、求解结果、替代模型拟合、冲突诊断、搜索计划、基线、compose/verify、CLI、资产与卫生检查。运行命令与结果：`python -B -X utf8 tests/test_experiment_optimize_skill.py` → `Ran 25 tests ... OK`（约 4.5 秒，允许额外 0.1 秒级波动）。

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

### 已知限制

- 只做有限域精确枚举（网格点上限 200000，单参数步长水平上限 20000）；无步长的连续参数默认取 5 个等距水平并记入假设，可能漏掉水平之间的更优点。
- 替代模型仅支持二次/线性 OLS（带贪心共线性剔除）与最近邻/均值回退，不含高斯过程或贝叶斯优化；外推会被标记为风险，历史中未出现的类别水平无法预测。
- 容差未声明时近优区间与停止阈值默认取预测最优的 2%；成本与机时是输入合同价的计划估算，不是报价。
- 不可行诊断只在硬约束上做删减法求 MUS，放宽建议由最小超限见证点生成，是否放宽须由人确认。
- 搜索计划是固定模板（第 1 轮确认 + 相异备选，后续轮按同等预算预留），不执行真实实验、不回写测量值。
- 输出合同字段映射依赖字段名/描述关键词，未匹配项在 `contract_gaps` 中明确列出而非猜测填充。
- 测试仅覆盖自造合成样例与本地 CLI，未在官方赛题数据上运行。

### 复现命令

```bash
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py demo
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /skills/weekly-skill/assets/fit_case.json --out /tmp/fit_result.json
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py verify --case /skills/weekly-skill/assets/fit_case.json --result /tmp/fit_result.json
```
