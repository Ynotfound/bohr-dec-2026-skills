# 规则表、判定码与算术定义

本文件是 `scripts/feas_checks.py` 的规则依据。所有检查基于 `fr.plan.v1` 与归一化资源契约（见 `schema.md`）。缺失信息永远不等于满足：缺字段、缺上限、缺库存或审批未定时，判定为 `unknown` 或 `conditional` 并记录定位，不默认通过。

## 1. 决策、严重级别与结论

- `decision`：`fail`（明确违反）、`conditional`（可执行但必须先满足条件）、`unknown`（材料不足无法判断）。
- `severity`：`blocking`（硬约束阻塞开工）、`major`（评审必须修正/确认）、`minor`（证据或完整性提醒，不改变结论）。
- 七类检查：`assumptions_variables`、`controls`、`equipment_materials`、`time_cost`、`parameter_range`、`risks_exceptions`、`ethics_safety`。
- 类别状态：有 `blocking` 失败 → `fail`；有 `major` 未知 → `unknown`；有 `major` 非阻塞失败或 `conditional` → `conditional`；否则 `pass`（`minor` 仍是 `pass` 但保留发现）。
- 版本结论（按顺序判定）：
  1. 任一 `blocking` 失败 → `infeasible`；
  2. 任一 `major`/`blocking` 未知 → `insufficient_information`；
  3. 任一 `major` 非阻塞失败或 `major` 条件 → `conditionally_feasible`；
  4. 否则 `feasible`。
- 整体 `status`：无候选方案 → `needs_input`；存在关键未知、`insufficient_information` 版本，或所有来源都既无引文也无可读文件（全部来源缺失）→ `partial`；否则 `complete`；输入读取或解析失败 → `failed`。个别来源文件缺失不单独改变状态（仍记入 `source_gaps` 与 `uncertainty`）。

## 2. 判定码

### 假设与变量（H / V）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| H0 | major | fail | 无假设 |
| H1 | minor | fail | 假设过短或缺少比较/预测方向 |
| V0 | major | fail | 无变量 |
| V1 | major | fail | 无自变量 |
| V2 | major | fail | 无因变量 |
| V3 | major | fail | 变量缺单位或测量方法（未操作化），聚合一条 |
| V4 | minor | fail | 变量缺取值范围或水平，聚合一条 |
| V5 | minor | fail | 未列出混杂/控制变量 |

### 对照组（C）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| C0 | major | fail | 无任何对照 |
| C1 | major | fail | 缺阴性/空白/溶剂对照 |
| C2 | major | fail | 缺阳性/参比对照（如标准物质、已知抑制剂） |
| C3 | minor | fail | 对照未说明排除的混杂或目的，聚合一条 |
| C4 | major | fail | 对照引用的材料缺失、不在契约或未列入方案材料表 |

### 设备与材料（E / M）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| E0 | major | fail | 未列设备 |
| E1 | major | unknown | 设备不在资源契约中，可用性未核实 |
| E2 | blocking/ major | fail | 设备状态不可用/维修/缺货（或计划使用其他不可用设备）：无可用替代设备为 `blocking`；契约声明可用替代设备时为 `major` 条件（必须替换，机时/占用/费率按替代设备复算） |
| E3 | blocking | fail | 设备占用（固定+每样本×n）超过可用机时−已预订机时 |
| E4 | minor | fail | 方案设备缺型号/量程（契约有而方案未写），聚合一条 |
| E6 | major | unknown | 设备未声明可用机时，无法核对占用 |
| M0 | major | fail | 未列材料 |
| M1 | major | unknown | 材料不在契约中，价格与库存未核实 |
| M2 | blocking/ major | fail | 材料缺货/停用：无可用替代料为 `blocking`；契约声明可用替代料时为 `major` 条件（必须替换，库存/单价/货期按替代料复算，不因原缺货误报 M3/M7） |
| M3 | blocking | fail | 材料需求量（固定+每样本×n）超过现库存 |
| M4 | major | unknown | 材料数量未给出 |
| M5 | major | unknown | 材料缺单价，成本无法完整核算 |
| M6 | major | fail | 方案自报单价与契约单价冲突（按契约价复算并保留两值） |
| M7 | blocking/ major | fail | 采购货期使最早开工晚于计划开工：若导致完成晚于截止 → `blocking`，否则 `major` 条件 |
| M8 | major | unknown | 材料库存/可用状态未声明，无法核对 |
| M9 | major | fail | 契约声明保存条件但方案未写明对应保存方式（聚合一条） |

### 时间与成本（T）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| T0 | major | unknown | 缺样本量，无法核算变量成本、时间、库存与样本量 |
| T1 | major | unknown | 缺步骤或步骤时长，活跃工时无法完整计算 |
| T2 | blocking | fail | 活跃工时超过 `time_cap_hours` |
| T3 | blocking | fail | 日历排期完成日晚于 `deadline_days` |
| T4 | blocking | fail | 复算总成本超过 `budget_cap` |
| T5 | major | unknown | 存在缺失单价，成本不完整（聚合一条） |
| T6 | major | fail | 样本量不在有限参数域内，或低于 `min_samples` |
| T7 | blocking | fail | 样本量超过可用样本数 |
| T10 | major | fail | 方案自报成本与按契约复算总成本不一致 |
| T11 | major | fail | 方案自报日历天数与复算完成日不一致 |
| T12 | major | fail | 方案自报工时与复算活跃工时不一致 |

### 参数范围（P）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| P0 | major | fail | 未列关键参数 |
| P1 | blocking | fail | 参数值不在有限参数域内 |
| P2 | blocking | fail | 参数值超出所属设备量程 |
| P3 | major | unknown | 参数值缺失或非数值且无枚举域 |
| P4 | minor | fail | 参数缺单位，聚合一条（若名称可推断则记假设） |
| P5 | minor | fail | 参数缺依据/来源（basis），聚合一条 |
| P6 | minor | fail | 输入未声明该参数有限域，只能做量程检查，聚合一条 |
| P7 | major | fail | 参数单位与设备量程单位不一致，无法直接比较 |

### 风险与异常（K）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| K0 | major | fail | 无风险/异常条目 |
| K1 | major | fail | 具体风险缺检测判据/信号（逐条） |
| K2 | major | fail | 具体风险缺处置/替代路径（逐条） |
| K3 | minor | fail | 具体风险缺止损点/升级节点（逐条） |
| K4 | minor | fail | 具体风险覆盖的常见失败类别少于 3 类 |
| K5 | major | fail | 仅含泛化风险条目（如“注意安全”），无具体失效模式 |

### 伦理与安全（A）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| A0 | major | conditional | 检出危害/动物/人体/个人数据/生物安全触发项，或方案直接要求审批（`required_for` 匹配方案用料/设备或方案声明 `required_approvals`），对应审批为待批、状态未定或输入未提供条目；列出需确认的审批与最晚提交日。已批准审批的 `valid_days` 短于复算完成日只写入 `uncertainty`/`confirmations`（`approval_validity`），不改变裁决 |
| A1 | blocking | fail | 所需审批被拒、撤销或已过期 |
| A2 | blocking | fail | 审批周期使完成日晚于截止日 |
| A3 | major | fail | 检出危险材料但方案未声明工程防护/PPE（通风橱、生物安全柜、护目镜、手套等） |

### 一致性与完整性（X）
| 码 | 级别 | 决策 | 含义 |
| --- | --- | --- | --- |
| X1 | major | fail | 方案自相矛盾：同一参数名在同一限定组内重复出现且换算后取值冲突（同量纲单位换算等价如 `30 min` 与 `0.5 h` 不算冲突；按 `group`/`arm`/`condition`/`treatment`/`stage`/`phase`/`step`/`timepoint`/`cohort`/`branch` 限定词区分的不算冲突；文本与数值混用不算冲突）（归 `parameter_range` 类，target 为规范化参数名），或 `sample_size` 字段与参数表中的样本量取值不一致（带 per group/per arm/each group/每组 语义的按组样本量不计入总数冲突）（归 `time_cost` 类，target 为 `sample_size`）；无法确定按哪个值核算 |

## 3. 算术定义（有理数精确计算）

设样本量为 `n`（缺失时变量部分记为未知，仍计算单位费率与固定成本）。全部金额使用契约币种；输出数值字段四舍五入到 6 位小数，同时给出 `_exact` 规范有理数字符串（如 `4159/5`），`verify` 以 `_exact` 为准。

**成本**　`C(n) = c_fix + c_var * n`
- 材料：`fixed_qty * price` 计入固定，`qty_per_sample * price` 计入变量；单价取契约，方案自报单价冲突时记 M6。
- 设备：步骤挂到设备后的占用分钟分别求和为 `fixed_min`、`var_min`，`fixed_hours = fixed_min / 60`，`var_hours = var_min / 60`（若方案设备条目显式给出 `occupancy_hours`/`hours_used`/`per_sample_hours` 则累加）。费率：`per_hour` 直接使用；`per_day` 按 `price / hours_per_day`；材料默认 `per_unit`，设备缺省 `per_hour`（记假设）。

**活跃工时**　按 `parallel_group` 分组（未声明的步骤各自成组）：组内固定分钟取最大值、每样本分钟取最大值；组间求和。
`T_fix_min = Σ_g max_fixed(g)`，`T_var_min = Σ_g max_per_sample(g)`，`T_active(n) = (T_fix_min + T_var_min * n) / 60`（小时）。令 `T_active ≤ time_cap_hours` 得 `max_n_time = floor((cap * 60 − T_fix_min) / T_var_min)`。

**设备占用**　设备 `e`：`H_e(n) = (fixed_min_e + var_min_e * n) / 60 + 显式固定/每样本小时`。
- 已预订 `booked = booked_hours`；若同时给出 `bookings`，取 `max(booked_hours, bookings 合计)` 作保守假设（记入 assumptions）。
- 免费机时 `free = available_hours − booked`。要求 `H_e(n) ≤ free`，违反记 E3 并列超额与 `max_n_e = floor((free*60 − fixed_min_e)/var_min_e)`。
- 设备状态 `unavailable`/`out_of_stock`/`maintenance` 记 E2；若契约给出可用替代设备（`substitute`），按替代设备复算可用机时、已预订、占用与费率，E2 记 major/conditional；无可用替代才 blocking。`available_hours` 缺失记 E6。

**库存**　材料 `m`：`Q_m(n) = fixed_qty + qty_per_sample * n ≤ stock`，违反记 M3 并列超额。`max_n_stock = floor((stock − fixed_qty)/qty_per_sample)`（`qty_per_sample = 0` 且 `fixed_qty > stock` 时上限为 −1）。`stock` 缺失记 M8。若材料为 out_of_stock/unavailable 且契约给出可用替代料（`substitute`），按替代料复算库存/单价/货期，M2 记 major/conditional，不再对原缺货报 M3/M7；无可用替代才 blocking。

**样本量**　`n` 缺失记 T0；`n < min_samples` 或不在 `sample_size` 有限域内记 T6；`n > sample_availability` 记 T7。

**最大允许样本量**　收集预算、时间、各设备、各库存、可用样本数约束的整数上限（向上取整前的精确分数取 floor），`max_n` 取最小值，`binding` 列出所有等于该值的约束名；任一约束为 −1 时 `max_n = −1`。最小样本量只检查契约给出的 `min_samples`（`n < min_samples` 记 T6）；契约未声明时不做最小样本量下限检查，不默认填 6。

**日历排期**
- `order_day`：方案 `order_day`，否则契约 `order_day`，否则 0（记假设）。
- 采购：仅当材料需要采购（状态 `needs_purchase`/`on_order`/`out_of_stock`，或 `required > stock`，或 `procurement_required=true`）时，`procurement_ready = order_day + max(lead_time_days)`；否则货期不延迟（记说明）。
- 审批：除触发项匹配外，`required_for` 指向方案实际使用的材料/设备 ID/名称，或方案直接声明 `required_approvals` 时也纳入所需审批（直接匹配无需触发关键词；缺失条目记 A0 与 `approval:<id>` 待确认）。所需审批为 `pending` 时 `approval_ready = order_day + lead_days`；`approved`/`not_required` 为 0；`denied`/`expired` 记 A1。已批准审批若 `valid_days` 小于复算完成日，仅追加 `uncertainty` 与 `approval_validity` 确认项，不改变裁决。
- `plan_start = 方案 start_day/planned_start_day`，否则 0。`scheduled_start = max(plan_start, procurement_ready, approval_ready)`。
- 等待天数：各步骤 `wait_days + wait_min/1440` 按并行组取最大后按组求和（顺序等待）。
- 活跃天数：`ceil(T_active_hours / hours_per_day)`，`hours_per_day` 缺省 8（记假设）。
- `finish_day = scheduled_start + wait_days + active_days`，`slack_days = deadline_days − finish_day`。`finish_day > deadline_days` 记 T3（超额 = −slack）。若采购使 `procurement_ready > plan_start` 且采购是绑定延迟（`> approval_ready`），记 M7：导致误期时 `blocking`，否则 `major` 条件。
- 若契约给出 `start_date`/`deadline_date` 而缺少数值天，按 ISO 日期差换算 `deadline_days`；方案给出 `start_date` 时换算 `plan_start`。
- 方案自报 `estimated_cost`/`estimated_hours`/`estimated_days` 与复算不一致时分别记 T10/T12/T11（`major`，不改复算值）。

**参数**
- 有限域：域支持枚举列表与 `min/max/step`（按步长展开，可带 `unit`）；按规范化参数名匹配，精确无命中时用 token 子集模糊匹配（如 `temp` 匹配 `chamber_temp`）；比较时按域 `unit` 对同量纲单位换算（如 `0.5 h` 对 `30 min`），`value` 不在域内记 P1。无域声明记 P6（仅做量程检查）。
- 设备量程：参数显式 `equipment` 或唯一与其单位匹配的设备；单位不一致记 P7；`value < lo` 或 `> hi` 记 P2。缺值且无枚举域记 P3。
- 缺少 `unit` 记 P4（若名称后缀可推断则记假设）；缺少 `basis` 记 P5。参数列表为空记 P0。
- 重复参数：按 `(规范化参数名, 限定组)` 分组（限定组取 `group`/`arm`/`condition`/`treatment`/`stage`/`phase`/`step`/`timepoint`/`cohort`/`branch`）；同一组内出现换算后不等的取值记 X1（`major/fail`，`parameter_range`），不静默取其一。比较规则：无单位或单位相同直接比较数值；同量纲单位（时间 s/min/h/day、质量 ng/ug/mg/g/kg、体积 ul/ml/l、长度 nm/um/mm/cm/m）换算后相等不算冲突，否则冲突；量纲不同或文本与数值混用不算冲突；重复且完全相同的取值不算冲突。`sample_size`/`n_samples`/`total_samples` 参数并入样本量字段；若与显式 `sample_size` 或其他样本量取值不同记 X1（`major/fail`，`time_cost`）；带 per group/per arm/each per group、`/group`、`/arm`、`each group`、每组、每臂、每个处理等按组语义或带 `group` 限定的样本量不计入总数冲突；样本量按显式字段（否则首个样本量参数）继续复算。

**对照**　按 `type` 与名称关键词识别阴性（空白/溶剂/vehicle/negative/blank）与阳性（阳性/参比/reference/positive/标准物质/CRM）；缺阳性记 C2，缺阴性记 C1，两者皆缺只记 C0。对照材料必须同时存在于契约与方案材料表，否则 C4。

**风险**　条目无具体失效模式（空或仅“注意安全/安全/risk”等泛词）记 K5；具体条目缺判据/处置/止损分别记 K1/K2/K3。有具体条目时统计常见类别覆盖：污染与质控、设备故障/排期、材料批次/缺货、样本不足/损失、参数越界、超时；少于 3 类记 K4。

**伦理与安全**　由方案使用材料的 `hazard`、方案文本与契约危害字段筛查触发项（危险化学品、动物、人体样本、个人数据、生物安全/转基因）。匹配审批条目：`required_for` 与触发类型相交、或 `type`/名称命中对应审批类别；此外，`required_for` 匹配方案实际使用的材料/设备 ID/名称，或方案声明 `required_approvals` 时直接纳入所需审批（无需触发关键词，缺失审批条目记 `approval:<id>` 待确认）。按状态生成 A0/A1/A2，并计算审批周期对排期的影响；已批准但 `valid_days` 短于完成日的审批只写入 `uncertainty` 与 `confirmation(type=approval_validity)`；检出危险材料但方案文本未出现工程防护/PPE 关键词时记 A3。未检出触发项且无直接要求时安全类别为 `pass`，但仍写入“关键词筛查未命中需人工确认”的不确定性与 `limitations`。

**材料保存条件**　契约资源给出 `storage_condition` 时，检查方案文本是否出现条件中的温度片段（如 `4 degC`、`-80 degC`、`15-25 degC`）或保存关键词（避光/干燥/冷藏/冷冻/液氮/室温）；未出现记 M9。

**校验汇总（fr.validation.v1）**　`result.json` 顶层 `validation` 按方案列出 `budget`/`time_cap`/`deadline`/`sample_size`/`equipment`/`materials`/`parameters` 的 `status`（`pass`/`fail`/`unknown`/`not_declared`）、关键精确值、`hard_failures` 与 `all_hard_constraints_ok`；它只汇总引擎已有发现与算术，不替代 `plan_reviews` 与 `findings`。

## 4. 版本比较与选择

- 版本按 `version` 数值升序（缺省保持输入顺序）。相邻版本比较以规范化发现键 `code[:target]` 为单位：`resolved`（旧有新无）、`introduced`（新有旧无）、`persistent`（两边都有），并给出成本、工时、完成日、最大样本量、利用率差值。
- 若后一版本阻塞数增加或结论等级变差（`feasible < conditionally_feasible < insufficient_information < infeasible`），记入 `regressions` 并在 `latest_is_best=false`。
- 排序键：结论等级、阻塞数、major 数、成本（已知时）、方案 ID；`selected_version` 取排序首位。若被选版本不是排序最后的版本，理由中注明“不默认最新版本最好”。

## 5. 证据、确认项与边界

- 每条发现带 `location`（方案字段路径或契约/域路径）、`evidence`（契约资源字段与按关键词自动匹配的来源 ID/定位/引文片段）和 `remediation`。自动匹配只建立可核对链接，不新造引文。
- `conditions` 汇总所有必须满足的条件（`conditional` 或 `major` 非阻塞失败），写清动作、截止日（如适用）与定位；`confirmations` 额外列出安全、伦理、设备可用性、专家确认与规划边界声明。
- 资源、价格、排期与审批是组织方前瞻性规划契约，不代表真实实验室、供应商报价、设备预订、安全批准或未来实测结果。不自动做 OCR、自由文本抽取、任意单位换算推导（仅规范常见别名，以及 X1 比较时的同量纲换算）、人类语义判定或跨来源科学冲突裁决；这些情况写入 `uncertainty` 与 `limitations`，由执行 Agent 结合原文补齐。
- 完整性与截断：来源引文上限 4000 字符、方案文本上限 120000 字符，超长截断并分别标记 `quote_truncated`/`text_truncated`；只有明确指向本地文件的 `file`/`path` 引用（排除 URL、`doi:`、`10.xxxx/` 标识、空串）才尝试读取：可解码文本记 `file_read=true` 并作为引文；二进制文件（PDF/DOCX/图片等扩展名，或含 PDF 头/NUL 字节/替换字符比例过高）记 `file_binary=true`，只保留定位、不做文本抽取也不算缺失；本地文件不存在记 `file_missing=true`，进入 `source_gaps` 并在 `uncertainty` 中说明；个别缺失不改变 `complete` 状态，仅当所有来源都既无引文也无可读文件时整体状态降为 `partial`；重复契约资源条目冲突写入 `contract_conflicts`、warnings 与 `resource_contract.duplicate_conflicts`。这些不改变可计算部分的算术，但会进入 `uncertainty`/`limitations`。
- `verify` 的映射重算对比允许受限增量补充（详见 `schema.md` §6）：`uncertainty`/`limitations` 可追加条目，`confirmations`/`sources` 可追加新条目或补写来源说明/引文前缀；引擎原有条目与引文正文须保留，否则报错。
