# 规则与判据

本文说明读数表字段、坐标标定、峰值趋势、柱与误差棒、比例尺和单位换算的判定规则。对应脚本为 `scripts/figio.py`、`figcal.py`、`figread.py`、`figscan.py`。文中数字来自自造样例或合成图，不代表官方评分。

## 1. 读数表字段

顶层：`version`、`figure_id`、`case_id`、`note`、可选 `options`（`px_sigma` 默认 0.5、`smooth_window` 5、`min_prominence_rel` 0.08、`rdp_tol` 0.01）和 `panels`。`panels` 必须是非空列表，每个面板有唯一的字符串 `id`。

面板字段：

- `id`、`kind`（如 `line`、`spectrum`、`bar`、`micrograph`）、`caption_locator`。
- `x_axis`、`y_axis`，双轴时加 `y2_axis`：`{"label", "unit", "scale", "ticks": [[px, label], ...]}`；分类轴用 `categories` 列表。`scale` 取 `linear`、`log10`、`log2`、`ln`、`auto`、`categorical`、`index`。
- `series`：`{"name", "legend", "axis": "y"|"y2", "pixels": [[px, py], ...]}`。`legend` 缺失或无法确认时不要填，保留系列并接受 `legend_missing` 警告；该系列不应用于数值结论。
- `bars`：`{"name", "top_px", "baseline_px", "error_px": {"top", "bottom"}, "err_kind": "sd"|"se"|"ci"|"unspecified", "err": 印刷数值（可选）}`。
- `annotations`：如 `{"type": "significance", "symbol": "*", "pair": ["ctrl", "drug"], "p_definition": "p<0.05, two-sided t-test", "p_definition_locator": "...", "locator": "..."}`。没有题注定义时不得赋数值阈值。
- `scale_bar`：`{"px", "label": "2 um", "locator"}`；`measurements`：`{"label", "px", "to_unit", "locator"}`。

## 2. 坐标轴标定（figcal.py）

模型：`linear` 为 value = a·px + b；`log10`/`log2`/`ln` 为 log_base(value) = a·px + b；`auto` 同时拟合 linear 与 log10 后比较；`categorical` 与 `index` 不做数值像素标定。

刻度读取：标签用 `parse_number` 解析；同一像素重复、标签沿像素非单调、对数轴出现非正数都会抛 `FigError`（README 中的 `error:`，退出码 2）。像素升序排列后，系数由 OLS 求得，残差换算回像素单位并取最大绝对值。默认 `tol_px = 1.5`。

| 情况 | calibrated | 规范代码 | 级别 |
| --- | --- | --- | --- |
| 少于 2 个刻度锚点 | False | `insufficient_anchors` | error |
| `auto` 且只有 2 个锚点（线性与 log10 都精确穿过） | False | `ambiguous_scale` | warning |
| `auto`，两模型残差均 ≤ tol 且相差 < 0.05 px | False | `ambiguous_scale` | warning |
| `auto`，最佳模型残差仍 > tol | False | `inconsistent_ticks`，附 `suspect_ticks`（留一法） | error |
| `auto`，最佳模型合格且次优残差 > max(3·tol, 3·最佳) | True | `scale_discriminated` | info |
| 声明 linear/log，但残差 > tol | True | `inconsistent_ticks`，附 `suspect_ticks` | warning |
| 声明模型残差 > max(3·tol, 3·另一模型残差) | True | `scale_conflict` | warning |

不确定度：`total_px = sqrt(px_sigma² + residual_px_rms²)`（仅当锚点数 > 2；两锚点拟合残差恒为 0）。线性轴 `σ = |a|·total_px`；对数轴 `σ = |a|·ln(base)·|v|·total_px`，同一像素误差在高值端更大。`round_with_sigma` 先舍入不确定度到至多 2 位有效数字，再把数值舍入到同一小数位。像素位于刻度跨度 `[min px, max px]` 之外时 `is_extrapolated` 为真，面板记 `extrapolated_points`。

误差帽 `convert_errorbar(y_cal, center_px, top_px, bottom_px)`：线性轴 upper = |v(top) − v(center)|，lower = |v(center) − v(bottom)|，二者相对差 > 1e-9 时记 `asymmetric_error`（info）；对数轴的 upper 与 lower 分别取差值，必然不对称，记 `log_errorbar_asymmetric`（info），必须分开报告，不得合成单一对称误差。

比例尺 `parse_scale_bar`：标签须为数字加长度单位（`µ`/`μ` 归一为 `u`），`units_per_px = length / px`，`sigma = units_per_px · px_sigma / px`。测量 `value = px_len · units_per_px`，`sigma = px_len · bar.sigma`；给出 `to_unit` 时按单位表换算，失败记 `unit_not_convertible` 警告并保留原单位。

## 3. 曲线、峰值与趋势（figread.py）

- 平滑：居中滑动平均，窗口取奇数且至少 3；点数 < 3 或窗口 ≤ 1 时不平滑。
- 找峰：平滑序列的内部局部极大（`sm[i] > sm[i−1]` 且 `sm[i] ≥ sm[i+1]`）；突出度 = sm[i] − max(左基准, 右基准)，基准向两侧延伸到第一个高于峰值的点或序列端点；保留突出度 ≥ `min_prominence_rel × (max − min)` 的峰。若左右邻点在原始数据上构成开口向下抛物线，则取顶点作为细化 `x`/`y`，同时保留原始网格 `x_grid`/`y_grid` 与 `method`。峰按突出度降序排列。
- 趋势：点数 < 2 → `undetermined`；极差 ≤ `flat_rel × max(|均值|, 极差, 1e-12)` → `flat`；相邻差全正/全负 → `monotonic_increasing`/`monotonic_decreasing`；内部最大值两侧升幅与降幅均 ≥ 10% 极差 → `peaked`；内部最小值两侧均 ≥ 10% → `valley`；其余 `non_monotonic` 并计数方向变化。
- 线性拟合：n ≥ 3 且 x 方差非零时返回 OLS 斜率、截距、r²；否则 None。
- RDP 关键点：x、y 各自归一化到 [0,1] 后递归取最大垂距点，垂距 > `tol`（默认 `rdp_tol=0.01`）才保留；首尾点必留。输出 `index` 指向排序后的标定点，另含 `x`、`y`、`px`、`py`、`evidence_class: inferred`。
- 面板规范：`legend_missing`(warning)、`empty_series`(warning，状态 undetermined)、`series_unusable`(error，y 轴未标定，数值扣留)、`extrapolated_points`(warning)、`x_uncalibrated`(error，x 值扣留)、`unsorted_curve`(info，排序后继续)、`axis_missing`(warning)、`bar_uncalibrated`(error)、`baseline_missing`(error，对数轴无基线)、`bar_on_log_axis`(warning)、`err_kind_unspecified`(warning)、`asymmetric_error`/`log_errorbar_asymmetric`(info)、`p_definition_missing`(warning)、`measurement_invalid`(error)、`unit_not_convertible`(warning)。
- 面板状态：存在 error 且没有任何可用数值输出 → `unable`；存在 error 或 warning → `partial`；否则 `success`。读数表报告汇总各面板状态、警告与错误计数。

## 4. 数字与单位（figio.py）

`parse_number` 接受有限数值和字符串；字符串支持 Unicode 负号、上标指数（`10⁻³`）、`×`/`·`/`⋅`（`2.5×10⁴`）、科学计数 `e/E`、千分位逗号 `1,200`，`decimal_comma=True` 时按小数点逗号解析 `1,5` 与 `1.234,5`。布尔、None、非有限数、空串、无法解析文本与超范围指数都抛 `FigError`。

单位表覆盖维度：voltage、current、length、time、frequency、temperature（`K`、`degC`、`degF`）、dimensionless、arbitrary（`a.u.`）、percent、power、pressure、field、resistance、concentration、mass。别名含 `µ`/`μ` 前缀、`°C`/`℃`、`°F`/`℉`、`Å`、`Ω`、`AU`/`A.U.`/`a.u`、`sec`、`hr`。`convert_unit` 返回 `(value, factor)`：绝对温度跨 K/°C/°F 用仿射换算；维度不同或 `a.u.` 与其它单位之间报错。`convert_delta` 对温差与不确定度只乘比例（degF 差 ×5/9，degC/K 差 ×1），不加偏移。

## 5. 证据等级与状态

- `direct`：来源上印出的文字或数值，如刻度标签、题注原文、表格单元格、`err` 印刷值；所引证据条目必须带 `text` 或 `quote`，否则审计报 `direct_without_text`。
- `inferred`：由像素读数或题注规则推得，如标定后的曲线值、峰值、趋势、柱高、误差帽、比例尺长度；需给 `locator` 与不确定度说明。
- `undetermined`：信息不足或相互矛盾，例如两锚点 `auto` 轴、被裁剪面板、缺少图例且无法归属的系列；`value` 必须为 null，并写 `reason`。
- 状态词：`success`、`partial`、`unable`、`refused`；非 `success` 必须有非空 `status_reason`。
