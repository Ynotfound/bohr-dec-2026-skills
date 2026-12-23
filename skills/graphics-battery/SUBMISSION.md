# SUBMISSION — graphics-battery

题目：科研绘图·电池充放电与循环性能作图（challenge-c855eb23）。
包内所有样例数据、期望值与运行数字均为**自造样例，不代表官方评分**。

## 好任务

- 评测方直接检索提交包并运行 `python -X utf8 plot_cycles.py <数据.csv> <要求.json> <输出目录>`，不需要临场写代码；`plot_cycles.py` 位于包根目录，样例图 `示例出图/figure.svg` 与脚本相邻，单例限时 120 秒。
- 输入覆盖真实电池测试导出文件的常见变体：UTF-8 逗号/分号/制表符与 BOM、列顺序任意；工步列可为英文缩写（CC_Chg/CV_Chg/CC_DChg/Rest）、泛化标签（Charge/Discharge/Rest）或中文（恒流充电/恒压充电/恒流放电/静置），也可缺省而由电流正负号判断；电压/电流/容量单位可写在列名里（V/mV/uV、A/mA/uA、Ah/mAh/uAh、mAh/g、Ah/g）；容量可单列（按工步重置）或充/放电双列（按循环累计）；充电含 CC+CV 两段需要拼成一条从 0 比容量起步的连续曲线；静置必须严格剔除。
- 要求 JSON 覆盖 active_mass/active_mass_unit、cycles 子集、retention_base_cycle、retention_of（discharge/charge）、coulombic_efficiency 方向与 width_cm（8.3 或 17.1）等字段，评分重点正是缺循环、缺半循环、空值/占位符时“不插值、不臆造，只给可证明的点”。
- 输出契约明确：SVG 内文本用 `svg.fonttype='none'` 保留可检索文字，Arial 5–7 pt，线性坐标，必须有 `chg-<n>`/`dchg-<n>`/`cyclabel-<n>` 及可选 `cyclead-<n>`/`retention`/`ce` 分组，且所有有效点必须落在坐标范围内。

## 好作品

- 入口：根目录 `plot_cycles.py`（65,146 字节，版本 1.0.0），默认 matplotlib 渲染，缺 matplotlib 或渲染异常时可回退到纯标准库 SVG 渲染器（`PLOT_CYCLES_RENDERER=stdlib` 可强制）。
- 结构：`scripts/make_samples.py` 生成 6 组虚构场景（含缺循环、缺半循环、缺列、中文表头、mV/Ah/mg 单位、宽图 17.1 cm 等）；`scripts/verify_figure.py` 独立解析 SVG 并核对字体/刻度/裁剪框/点列/分组/指标；`scripts/demo_bench.py` 一键回归；`references/rules.md` 与 `references/contract.md` 写明识别规则与字段契约；`assets/` 给出虚构样例与说明；`示例出图/` 为随包样例 SVG 与指标。
- 流水线：字节解码与表头识别（单位别名、列角色、容量方向）→ 行分类（工步关键字或电流符号，静置剔除）→ 容量累计（单列重置分块/双列按循环累加，CC+CV 拼接、半循环校验）→ 指标计算（保持率与库仑效率仅用实际存在的循环；缺基准/缺半循环时跳过并写入 warnings，不外推）→ 三联图模型（充放电曲线、容量保持率、库仑效率）→ 确定性渲染（`svg.hashsalt` 固定、Date 置空，重复运行字节一致）。
- 工程细节：任何输入错误或坏请求都会写 `metrics.json` 的错误状态并返回退出码 2；渲染成功时为 `ok` 或 `partial`（有缺失警告），列出 plotted/skipped_cycles、逐循环容量与曲线端点、各项 warning，便于平台写 `/app/output/result.json` 时保留字段与 case_id。

## 好效果

以下均为本包随附工具在自造样例上的实际运行数字（自造样例，不代表官方评分）：

- 单元测试：`tests/test_graphics_battery_skill.py` 共 23 个 unittest，全部通过（覆盖布局/卫生、SVG 校验、缺循环残留、单位换算、保持率与库仑效率定义、确定性、篡改检测、错误处理与基线对比）。
- 回归基准 `python -B -X utf8 scripts/demo_bench.py`：`cases=6 renderers=matplotlib verify_failures=0 deterministic=6/6 checks_total=1763`。
- 逐项判定（自造期望值）：`items_total=177 ours=177 (acc=1.0000) naive=87 (acc=0.4915)`，朴素基线在同批样例上只得 49.15%。分项：容量 54/54（基线 11，0.2037）、库仑效率 27/27（基线 3，0.1111）、曲线分组 46/46（基线 34，0.7391）、循环标签 23/23（基线 17，0.7391）、容量保持率 27/27（基线 22，0.8148）。
- 单场景（items / 我方 / 基线 / 耗时 / SVG 校验 / 确定性）：example 36 / 36 / 17 / 4.607s / ok / True；dual_chinese_wide 32 / 32 / 12 / 3.001s / ok / True；no_step_current_sign 25 / 25 / 14 / 2.986s / ok / True；negative_discharge_mV 28 / 28 / 13 / 3.046s / ok / True；partial_missing 28 / 28 / 19 / 2.760s / ok / True；charge_base_retention 28 / 28 / 12 / 2.900s / ok / True。
- 耗时：`timing_s mean=3.217 median=2.993 min=2.760 max=4.607`，最慢一例 4.607 秒，远低于 120 秒/例限制。
- 随包示例 `示例出图/`：由 `assets/example.csv`（3,778 字节，6 个循环、含缺循环 4 与若干空值/N/A）与 `assets/example_request.json` 生成，`figure.svg` 28,395 字节、`metrics.json` 4,130 字节；`cycles_present=[1,2,3,4,5,6]`，按请求只画 `[1,2,5]`（请求中不存在的 9 被跳过且无残留标签），状态 `partial`、4 条警告；演示运行结果 `verify=ok det=True`。
- 限制与边界：默认渲染依赖环境中预装的 matplotlib（无 matplotlib 时自动回退到标准库渲染器，仍满足 gid/刻度契约但版式较简）；仅支持线性坐标的电压–比容量、循环–保持率、循环–库仑效率三联图，不画对数轴或 dQ/dV 曲线；Wh 能量列等不支持单位会被忽略并给出警告；区间缺失不做任何插值；交付包只保留文本文件，PNG 仅运行时尽力生成，不随包分发；CSV 解析按文本表格启发式，不含 Excel/二进制格式。
