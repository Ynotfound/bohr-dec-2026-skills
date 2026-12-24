---
name: experiment-optimize
description: >-
  实验参数优化建议与实验方案设计（Constrained Optimization of Experimental Parameters）。
  当输入给出有限参数域、成本/时间/预约合同、响应解析表达式或历史数据、硬/软约束与 2-3 个版本化候选方案时，
  确定性地枚举可行域并推荐最优可行方案，审计并修复候选方案，诊断不可行冲突（MUS 与松弛选项），
  生成带预算与停止判据的分轮搜索计划、实验执行方案、敏感性分析、依据与风险、确认项，
  覆盖关键参数、响应指标、搜索策略与实验成本口径，并按 output_contract 组装、校验 /app/output/result.json。
  关键词：constrained optimization, experimental parameters, finite domain, budget contract,
  candidate plan audit, infeasibility, surrogate model, output_contract, basis and risks, confirmations,
  实验参数优化建议, 实验方案设计。
---

# experiment-optimize

确定性、只用 Python 标准库的实验参数约束优化 skill。输入一个 case JSON（加可选 spec override），
输出结构化 result.json 与可读 Markdown 报告。所有数字来自输入合同的精确计算（Decimal 优先）或
在历史数据上拟合的替代模型，不编造成本、价格、审批或实验结果。

## 触发条件

在以下情形使用本 skill（命中任意一条即可）：

- 任务要求在有限参数域（离散取值或带步长的数值区间）内推荐一组实验参数，使某个响应最大/最小。
- 输入包含成本明细/单价/预算/预约上限（max_runs、运行时长或时间预算）等资源合同，需要逐项算账。
- 输入包含硬约束与软约束：表达式约束、参数上下界、if/then 或 not_both 逻辑约束、线性约束、
  允许/禁止取值、总成本或总时间上限。
- 输入给出 2-3 个版本化候选方案（candidate plans），需要判定可行性、解释违反项并给出最近的可行修复。
- 输入没有解析响应公式，只有历史实验记录（含缺失、非数值或域外取值需要清洗），需要拟合替代模型并给出预测不确定度。
- 需要解释“为什么无解”：给出最小不可满足约束子集（MUS）、逐条松弛选项、所需最小改动与人工升级路径。
- 任务要求输出“实验参数优化建议”或“实验方案设计”，需要关键参数、响应指标口径、搜索策略、实验成本、
  可行域、依据与风险、确认项，或按实验方案设计模板给出假设、变量、对照、步骤、资源与判读标准。
- 任务要求分轮搜索计划（每轮新实验点、预算占用、停止判据、自适应规则）、实验执行方案或 output_contract 字段映射与校验。
- 输入可能把上述内容放在不同层级或同义键名下（如 objective/goal、budget/max_cost、booking/max_runs、
  bounded_parameter_optimization/hypothesis/response_definition/hard_constraints/soft_constraints/
  resource_contract/booking_contract/candidate_plan_versions/required_validation/参数内或顶层 domain 字典），
  表达式带 math./np. 前缀、ln()、比较短语或单个 `=`，预算/预约写成嵌套字典，证据以 sources 字典 + quote 给出；
  这些写法会先规范化再求解，未知参数或变量的约束降级为 unsupported 并写入风险与确认项。

不触发：连续黑箱优化且无有限域/无历史数据；纯文献调研或不需要约束可行性与成本核算的任务。

## 输入、输出与运行环境

| 项目 | 约定 |
| --- | --- |
| Skill 根目录 | `/skills/weekly-skill`（脚本在 `/skills/weekly-skill/scripts/optplan.py`） |
| 任务输入 | `/input/case.json`（案例数据）与 `/input/task.md`（任务说明与输出要求） |
| 工作目录 | `/app/work`（中间结果、报告、override 与 fills 文件） |
| 最终输出 | `/app/output/result.json`（UTF-8 JSON，无 NaN/Infinity，无时间戳；输入含 output_contract 时 `solve` 默认自动映射合同字段并写出最终结果，`--no-contract` 可关闭映射） |
| 运行依赖 | 仅 Python 3 标准库；脚本确定性、可离线重复运行 |
| 运行方式 | `python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py <subcommand> ...` |

输入输出资源限制：最多 50 个 UTF-8 文本文件、单文件 ≤500KB、总量 ≤2MB、无符号链接；
不要写入缓存或 `__pycache__`（一律加 `-B`）。

## 工作流

1. **读懂任务与输入**：读取 `/input/task.md`、`/input/case.json` 与 `/input` 下实际提供的科研材料
   （文本文件或 PDF 原文文本），确认 case_id、参数域、响应定义（解析表达式或历史记录）、资源合同
   （成本明细/预算/预约）、约束列表、候选方案、搜索预算与 output_contract；把响应、约束、价格和证据
   逐条对应到材料来源，不凭领域标签或文件名补造数据、价格或引文。不要读取或输出任何凭据、令牌或个人会话内容。
2. **规范化检查**：
   `python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py inspect --case /input/case.json`
   查看解析出的参数、约束、资源、响应、历史行数、候选方案、output_contract 字段、未支持约束与 validation 结果。
3. **必要时写 spec override**（`/app/work/spec.json`）：当输入有歧义、约束表述工具无法自动识别、
   需要补充人工假设或调整容差/搜索预算时，用 override 追加 `extra_constraints`、修改 `response.tolerance`、
   替换 `search` 或提供 `controls`/`assumptions`。参考 `references/input-spec.md` 与
   `/skills/weekly-skill/assets/spec_template.json`。无法自动识别的约束不要静默忽略：inspect 会列出
   unsupported constraints，必须在 override 中显式编码或在结果中声明。
4. **求解**（默认不带 `--spec`；仅当第 3 步确实写出了 `/app/work/spec.json` 才追加 `--spec /app/work/spec.json`）：
   `python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /input/case.json --out /app/output/result.json --report /app/work/report.md`
   （输入含 output_contract 时 `solve` 默认自动完成合同字段映射与复核，无需额外参数；`--contract` 仅作兼容保留，
   `--no-contract` 可先只输出规范结果供之后手动 `compose`；映射/复核若出错只记警告，不会丢弃已求出的方案）。
   求解器枚举有限域，逐点精确计算成本/时间/响应/违反项，
   推荐最优可行方案，生成 top alternatives、近优带（near-optimal band）与参数允许范围、
   成本-响应 Pareto 前沿、敏感性、候选方案审计与最近可行修复、不可行分析（MUS 与松弛）、
   分轮搜索计划与停止判据、实验执行方案（含 hypothesis 与 resources 清单）、顶层 `constraints` 清单
   （每条约束在推荐方案上的状态 satisfied/violated/violated_soft/not_evaluated）、
   `validation` 块（输入 required_validation 要求 + 自动复核的 automated_checks 及结论）、
   `basis_and_risks`（证据/风险/异常处理合并视图）与 `baseline_comparison`（朴素基线与候选审计对照）、
   风险/异常/确认项/假设/证据，并在 provenance 中做内部一致性校验。
   规范化阶段会清理 math./np. 前缀与 ln()、把响应上下限转为自动约束 `R_response_limit*`、支持 response 名称与
   附加响应别名、嵌套预算/预约字典、带单位的单价/数量字符串以及 sources 字典 + quote 证词格式；
   无法解析的约束降级为 unsupported 而非中断求解。
   `solve` 不会以 traceback 崩溃：输入损坏、参数域非法或任何内部错误时，仍向 `--out` 写出 `status: undetermined`
   的诚实结果（`diagnostics.error` 说明原因，合同字段保持 null 并列入 `contract_gaps`），但退出码为 1 且 stderr 明确
   说明求解失败——不要把 `undetermined` 当成功，按错误信息修正输入或 override 后重跑。
5. **按 output_contract 组装与补字段**（输入含 output_contract/output_fields/required_fields 等字段时）：
   `solve` 已默认自动映射合同字段（`--contract` 仅作兼容）；若已有 `--no-contract` 的规范结果或需要人工补字段，再用
   `python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py compose --case /input/case.json --result /app/work/result.json --fills /app/work/fills.json --out /app/output/result.json`
   （仅当确实写了 `/app/work/spec.json` 时才追加 `--spec /app/work/spec.json`）。
   `compose` 把规范结果字段映射到合同字段名（支持别名与中文名匹配、描述匹配，如 best_plan→recommended_plan、
   stop_criteria→search_strategy、plan_audit→candidate_plans、validation_checks→validation、risk_list→risks、
   basis_and_risks→basis_and_risks、confirmation_items→confirmations、cost_and_time→resources），
   `fills.json` 用于人工补充无法从结果推导的字段（例如联系人、审批备注）；`--fills` 可省略，若指定文件不存在，
   compose 只打印 warning 并按无 fills 继续（仍完成映射、复核并写出结果，缺字段留在 `contract_gaps`），不会直接失败。
   仍有缺口时输出 `contract_gaps` 并在标准输出给出 warning，如实保留 null 并在 `confirmations`/`assumptions` 说明，不要臆造。
6. **校验**：
   `python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py verify --case /input/case.json --result /app/output/result.json`
   （仅当写了 `/app/work/spec.json` 时才追加 `--spec /app/work/spec.json`）。
   校验会重新独立求解并比对 case_id、合同字段齐全性、status、推荐方案参数/响应/成本/违反项与候选方案状态；
   退出码 0 表示通过，非 0 表示需修复（例如先 compose 或重新 solve）。可重复运行，结果字节级一致。
7. **交付**：把通过校验的结果写到 `/app/output/result.json`；在最终回答中简要说明推荐方案、成本/时间、
   绑定约束、候选方案结论、不可行或不确定项，以及仍需人工确认的事项。

## 结果状态与处理

| status | 含义 | 结果中的关键内容 | 建议动作 |
| --- | --- | --- | --- |
| `optimal` | 存在满足全部硬约束与软约束的方案 | recommended_plan、top_alternatives、近优带、前沿、搜索计划 | 按搜索计划第 1 轮验证推荐方案 |
| `feasible_with_soft_violations` | 仅有违反软约束的可行方案 | recommended_plan 含 soft_violations，需在确认项中说明 | 交付时明确软约束让步并请负责人确认 |
| `no_feasible` | 有限域内无硬可行方案 | recommended_plan 为 null；infeasibility 给出 MUS、松弛选项与最小改动；search_strategy.runnable 为 false | 不要执行任何候选方案；按 relaxations 请约束负责人批准放宽 |
| `undetermined` | 响应无法计算（缺模型或表达式/历史不足），或输入非法/求解异常时的诚实回退（回退时 CLI 退出码为 1） | diagnostics 与 uncertainty（或 diagnostics.error）说明原因；无推荐方案 | 补齐历史数据或表达式、修正输入后重跑；回退结果中合同字段保持 null |

## 调用示例

```bash
# 1) 检查输入并查看规范化结果与警告
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py inspect --case /input/case.json

# 2) 直接求解并输出 JSON 与 Markdown 报告（输入含 output_contract 时自动映射合同字段）
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /input/case.json --out /app/output/result.json --report /app/work/report.md

# 2b) 关闭自动映射，只写出规范结果供后续手动 compose
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /input/case.json --out /app/work/result.json --report /app/work/report.md --no-contract

# 3) 带 spec override（仅在确实写出了 /app/work/spec.json 时使用；文件缺失会以退出码 1 回退）
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py solve --case /input/case.json --spec /app/work/spec.json --out /app/work/result.json --report /app/work/report.md

# 4) 按 output_contract 组装、补字段、写出最终结果（仅当有 /app/work/spec.json 时加 --spec；fills 文件缺失只告警，可省略 --fills）
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py compose --case /input/case.json --result /app/work/result.json --fills /app/work/fills.json --out /app/output/result.json

# 5) 校验结果可复现（仅当有 /app/work/spec.json 时加 --spec）
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py verify --case /input/case.json --result /app/output/result.json

# 6) 用内置虚构样例自检（打印报告并对照朴素基线）
python3 -B -X utf8 /skills/weekly-skill/scripts/optplan.py demo --out /app/work/demo_report.md
```

Python 内调用（直接复用模块）：

```python
import sys
sys.path.insert(0, '/skills/weekly-skill/scripts')
import opt_io, opt_solver
raw = opt_io.load_json('/input/case.json')
spec = opt_solver.build_spec(raw)
result, model = opt_solver.solve_case(raw, compose=True)  # compose=True 等价于 CLI 的自动合同映射（也兼容 --contract）
out = opt_solver.compose_result(spec, result, fills={'lab_contact_note': '待实验室负责人确认'})
assert opt_solver.verify_result(spec, out)['passed']
```

## 已知局限

- 仅处理有限离散域（列表、定值或带步长的区间）；连续域会被均匀取 5 个水平作为假设并写入 notes，不能替代连续优化器。
- 响应替代模型只支持带类别哑变量的二次/线性 OLS（贪心剔除共线项）、最近邻加权和均值回退；不拟合交互以外的非线性项，
  也不外推超出观测范围的数值参数（会标注 extrapolation=true）。
- 不支持的约束写法不会被猜测或忽略：未知参数/变量的 bound/allowed/implies/not_both/linear 约束会降级为 unsupported，
  与无法解析的表达式一起记录在 unsupported_constraints、risks 与 confirmations 中，需要人工在 spec override 里显式编码。
- 规范化只识别文档列出的键名/别名与表达式清洗规则（math./numpy/np. 前缀、ln()、≤/≥ 与比较短语、单个 `=`→`==`、
  首部单标识符赋值）；未列出的变体键名不会被猜测，需用 spec override 补充。
- 响应上下限（min/max）会转为自动约束 `R_response_limit`（多条时 `_2` 后缀）参与可行域；若上下限或别名约束写错，
  应在 spec override 修正后重算。
- 只使用 /input 下实际可读的文本或 PDF 文本证据；扫描版 PDF、图片或缺失原文的材料不会凭空补齐，
  证据条目只引用输入中实际出现的 locator 与 quote。
- 不做真实实验、不联网核价、不替代安全/伦理/采购审批；所有价格、预约、响应均按输入合同与假设计算，缺少的字段保持 null 并列为确认项。
- 候选方案修复以“水平步数距离”最小为目标（类别按 1 步计），在并列时由确定性排序决定，可能不是主观最优的替代方案。
- 成本明细的表达式数量使用有限精度十进制运算，个别项可能出现 1e-16 量级尾差，展示时统一四舍五入到分或合理有效位。
- 搜索计划假设每轮成本不超过第 1 轮成本，并在最坏情况下估算总开销；实际价格或预约变更时需更新 spec 后重新求解。
- 非法或无法解析的输入不会被“修好”：`solve` 会写出 `status: undetermined` 的回退结果并在 `diagnostics.error` 说明原因，
  不给推荐方案，也不猜测缺失字段；该回退退出码为 1，必须修正输入后重跑。
- 顶层 `constraints` 与 `validation` 块保持精简（约束条目只含 id/kind/severity/边界或截断后的表达式文本，`automated_checks`
  为 id+status），完整来源文本与约束原文在 `diagnostics.constraints_applied`；自检汇总不替代实验室的人工校验与审批。

## 参考文件与脚本

- `references/input-spec.md`：输入 case 与 spec override 的字段、别名与约束写法。
- `references/methods.md`：枚举、精确成本模型、替代模型拟合、MUS/松弛、搜索计划与基线对照的方法与公式。
- `references/output-schema.md`：result.json 顶层字段、状态与各子结构说明。
- `scripts/optplan.py`：命令行入口（`inspect`/`solve`/`compose`/`verify`/`demo`）。
- `scripts/opt_expr.py`、`opt_io.py`、`opt_normalize.py`、`opt_model.py`、`opt_solver.py`、`opt_report.py`：安全表达式、精确数值与单位、
  规范化与校验、模型与替代拟合、求解与组装校验、Markdown 报告。
- `assets/demo_case.json`、`fit_case.json`、`conflict_case.json`、`organizer_case.json`、`spec_template.json`：全部为虚构合成样例，仅用于自测与演示。
