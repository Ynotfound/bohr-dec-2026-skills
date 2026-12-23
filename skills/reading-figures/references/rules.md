# 规则与判据

本文说明读数表字段、坐标标定、峰值趋势、散点、柱与误差棒、箱线图、热图、题注覆盖、质量标记、比例尺和单位换算的判定规则。对应脚本为 `scripts/figio.py`、`figcal.py`、`figread.py`、`figextra.py`、`figscan.py`。文中数字来自自造样例或合成图，不代表官方评分。

## 1. 读数表字段

顶层：`version`、`figure_id`、`case_id`、`note`、可选 `options`（`px_sigma` 默认 0.5、`smooth_window` 5、`min_prominence_rel` 0.08、`rdp_tol` 0.01）和 `panels`。`panels` 必须是非空列表，每个面板有唯一的字符串 `id`。

面板字段：

- `id`、`kind`（`line`、`spectrum`、`scatter`/`scatter_plot`、`bar`、`boxes`、`heatmap`/`matrix`、`micrograph` 等）、`caption_locator`。`heatmap` 类面板跳过 `axis_missing`，其数值由色条标定。
- `x_axis`、`y_axis`，双轴时加 `y2_axis`：`{"label", "unit", "scale", "ticks": [[px, label], ...]}`；分类轴用 `categories` 列表。`scale` 取 `linear`、`log10`、`log2`、`ln`、`auto`、`categorical`、`index`。
- `series`：`{"name", "legend", "axis": "y"|"y2", "pixels": [[px, py], ...]}`。`legend` 缺失或无法确认时不要填，保留系列并接受 `legend_missing` 警告，该系列不应用于数值结论；多个系列共用同一 `legend` 标记者标 `legend_ambiguous` 与 `legend_conflict`，不得任选归属。右轴系列（`axis: "y2"`）只对照 `y2_axis`，缺少该校准时标 `series_unusable` 并扣留数值。
- `bars`：`{"name", "top_px", "baseline_px", "error_px": {"top", "bottom"}, "err_kind": "sd"|"se"|"ci"|"unspecified", "err": 印刷数值（可选）}`。`err_kind` 接受常见别名（`std`/`stdev`/`标准差`、`sem`/`标准误`、`95% CI`/`置信区间` 等）。
- `boxes`：`{"name", "axis": "y"|"y2", "median_px", "q1_px", "q3_px", "whisker_low_px", "whisker_high_px", "outliers_px": [px, ...], "locator"}`；须线与离群点分开记录。
- `heatmap`：`{"row_labels": [...], "col_labels": [...], "colorbar": {"label", "unit", "scale", "ticks": [[px, label], ...]}, "cells": [{"row", "col", "bar_px", "printed"（可选印刷值）, "locator"}], "missing_cells": [{"row", "col"}]}`；`colorbar` 也可写在面板顶层，`row`/`col` 可用标签或 0 起始下标。
- `annotations`：如 `{"type": "significance", "symbol": "*", "pair": ["ctrl", "drug"], "p_definition": "p<0.05, two-sided t-test", "p_definition_locator": "...", "locator": "..."}`。没有题注定义时不得赋数值阈值；`locator` 缺失或 `pair` 指向不存在的组会分别警告。
- `quality`：`{"resolution_px": [w, h], "blurry": true, "overexposed": false, "clipped": "right" 或 ["top", ...], "note": "..."}`，描述预览分辨率、模糊、过曝和裁剪。
- `scale_bar`：`{"px", "label": "2 um", "locator"}`；`measurements`：`{"label", "px", "to_unit", "locator"}`。有测量却无 `scale_bar` 时标 `scale_bar_missing` 并扣留物理尺寸。
- 顶层 `captions`：`[{"panel", "locator", "quote", "kind"}]`，与各面板 `caption_locator` 一起核对题注覆盖。

## 2. 坐标轴标定（figcal.py）

模型：`linear` 为 value = a·px + b；`log10`/`log2`/`ln` 为 log_base(value) = a·px + b；`auto` 只比较 linear 与 log10；显式声明 `log2`/`ln` 时同时拟合该底、linear 与 log10，最终采用声明模型，并把几何更好的替代模型记入 `alternatives`，差距过大时另记 `scale_conflict`；`categorical` 与 `index` 不做数值像素标定。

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

比例尺 `parse_scale_bar`：先折叠全角数字与符号（如 `５`、`．`、`％`），再把 `µ`/`μ` 归一为 `u`，中文长度单位（`微米`、`纳米`、`毫米` 等）经单位表归一；标签须为数字加长度单位，`units_per_px = length / px`，`sigma = units_per_px · px_sigma / px`。测量 `value = px_len · units_per_px`，`sigma = px_len · bar.sigma`；给出 `to_unit` 时按单位表换算，失败记 `unit_not_convertible` 警告并保留原单位。

## 3. 曲线、峰值与趋势（figread.py）

- 平滑：居中滑动平均，窗口取奇数且至少 3；点数 < 3 或窗口 ≤ 1 时不平滑。
- 找峰：平滑序列的内部局部极大（`sm[i] > sm[i−1]` 且 `sm[i] ≥ sm[i+1]`）；突出度 = sm[i] − max(左基准, 右基准)，基准向两侧延伸到第一个高于峰值的点或序列端点；保留突出度 ≥ `min_prominence_rel × (max − min)` 的峰。若左右邻点在原始数据上构成开口向下抛物线，则取顶点作为细化 `x`/`y`，同时保留原始网格 `x_grid`/`y_grid` 与 `method`。峰按突出度降序排列。
- 趋势：点数 < 2 → `undetermined`；极差 ≤ `flat_rel × max(|均值|, 极差, 1e-12)` → `flat`；相邻差全正/全负 → `monotonic_increasing`/`monotonic_decreasing`；内部最大值两侧升幅与降幅均 ≥ 10% 极差 → `peaked`；内部最小值两侧均 ≥ 10% → `valley`；其余 `non_monotonic` 并计数方向变化。
- 线性拟合：n ≥ 3 且 x 方差非零时返回 OLS 斜率、截距、r²；否则 None。
- RDP 关键点：x、y 各自归一化到 [0,1] 后递归取最大垂距点，垂距 > `tol`（默认 `rdp_tol=0.01`）才保留；首尾点必留。输出 `index` 指向排序后的标定点，另含 `x`、`y`、`px`、`py`、`evidence_class: inferred`。
- 面板规范：`legend_missing`/`legend_ambiguous`/`legend_conflict`(warning)、`series_name_missing`(warning)、`empty_series`(warning，状态 undetermined)、`series_unusable`(error，y 轴未标定或右轴缺 `y2_axis`，数值扣留)、`extrapolated_points`(warning)、`x_uncalibrated`(error，x 值扣留)、`unsorted_curve`(info，排序后继续)、`axis_missing`/`axis_unit_missing`(warning)、`bar_uncalibrated`(error)、`baseline_missing`(error，对数轴无基线)、`baseline_nonzero`(info，柱高已减基线)、`bar_on_log_axis`/`bar_category_mismatch`(warning)、`err_kind_unspecified`/`err_kind_unknown`(warning)、`errorbar_incomplete`(warning，扣留误差)、`errorbar_printed_mismatch`(warning，印刷误差与像素误差帽不一致)、`asymmetric_error`/`log_errorbar_asymmetric`(info)、`annotation_locator_missing`/`annotation_target_missing`/`p_definition_missing`(warning)、`measurement_invalid`/`scale_bar_missing`(error)、`measurement_locator_missing`/`unit_not_convertible`(warning)。
- 面板状态：存在 error 且没有任何可用数值输出 → `unable`；存在 error 或 warning → `partial`；否则 `success`。读数表报告汇总各面板状态、警告与错误计数，`counts` 另给 `panels`、`usable_panels`、`series`、`bars`、`boxes`、`heatmap_cells`、`measurements`、`captions`。

### 3.1 散点面板（figextra.correlation）

`kind` 为 `scatter` 或 `scatter_plot` 时不做排序、找峰、趋势与 RDP：`summary.trend` 固定为 `undetermined`，改由 `summary.correlation.pearson_r`（6 位有效数字）与 `summary.linear_fit` 回答问题。点数 < 3 或 x/y 方差为 0 时 `pearson_r` 为 null、`evidence_class` 为 `undetermined` 并写原因，不编造相关系数；相关不等于因果，斜率仍须带单位。

### 3.2 箱线图（figextra.build_boxes）

把中位线、四分位线、上下须与离群点像素按 `axis` 指定的 `y_axis`/`y2_axis` 换算；每条记录含 `median`、`q1`、`q3`、`iqr`、`whisker_low`、`whisker_high`、`outliers`（每项 `{value, sigma, px}`）及各自 `_sigma`/`_px`，`evidence_class` 为 `inferred`。`outliers_present` 是 info，离群点不计入须；`iqr_sigma = hypot(σ_q3, σ_q1)`。轴未标定记 `box_uncalibrated`(error，统计量扣留)；缺中位或四分位记 `box_incomplete`(warning，中位缺失时该箱 `undetermined`)；`q3 < q1` 或上下须次序矛盾记 `box_order_inconsistent`(warning)；须或离群点位于刻度锚点外记 `extrapolated_points`(warning)。

### 3.3 热图（figextra.build_heatmap）

先用 `colorbar` 的 `ticks` 做轴标定（支持 linear/log/auto 与 `px_sigma`），写入 `axes.colorbar`，再把每个单元格的 `bar_px` 换算为数值。同时有印刷值 `printed` 时按 `tol = max(2.5·σ_pixel, 0.5%·|pixel|, 1e-9)` 交叉核对，一致记 `printed_agrees: true`；不一致记 `printed_pixel_mismatch`(warning)。印刷值存在时最终 `value` 取印刷值、`evidence_class` 为 `direct` 并保留 `pixel_value`/`pixel_sigma`；仅像素时取像素值、`evidence_class` 为 `inferred`；两者皆无记 `heatmap_cell_invalid`(error)。`summary` 给 `n_cells`、`n_expected`、`min`/`max`（含行列）、`mean` 与 `missing_cells`。缺少色条记 `colorbar_missing`(error)、色条无法标定记 `heatmap_uncalibrated`(error) 并扣留数值；重复格记 `heatmap_duplicate_cell`(error，保留先读入者)；未读取的应有格记 `heatmap_missing_cells`(warning，列出行列)；无色条或无数值格记 `heatmap_empty`(warning，状态 `undetermined`)；色条像素外推记 `extrapolated_points`(warning)。

### 3.4 题注覆盖与图像质量（figextra.check_captions / check_quality）

顶层 `captions` 校验每条含已知面板 `panel`、`locator` 与 `quote`：非列表或条目非法记 `caption_invalid`(warning)，面板不在 `panels` 记 `caption_panel_unknown`，缺 `locator`/`quote` 分别记 `caption_locator_missing`/`caption_quote_missing`。若某面板既无 `caption_locator` 又无题注条目，则给该面板加 `caption_missing`(warning) 并把 `success` 降为 `partial`；报告另存 `captions` 与 `caption_panel_map`。`quality` 记录在面板输出中：`blurry` 为真或 `resolution_px` 最短边 < 300 记 `low_resolution`(warning)，`overexposed` 记 `overexposed`(warning)，`clipped` 非空记 `panel_clipped`(warning)，测量缺 `locator` 记 `measurement_locator_missing`(warning)。质量标记不重建缺失刻度或特征，只在证据与不确定度中降级说明。

### 3.5 柱与误差棒补充

柱类别不在分类 `categories` 中记 `bar_category_mismatch`(warning)；`err_kind` 经别名归一，无法识别记 `err_kind_unknown`(warning) 并按 `unspecified` 说明；`error_px` 缺上或下帽记 `errorbar_incomplete`(warning) 并扣留误差；同时记录印刷 `err` 时与像素换算的单侧误差比较，超出 `max(2.5σ, 0.5%·|err|, 1e-9)` 记 `errorbar_printed_mismatch`(warning)。

## 4. 数字与单位（figio.py）

`parse_number` 接受有限数值和字符串；字符串先经 `normalize_fullwidth` 折叠全角数字与 `．，＋－％＾＊`（如 `１２．５` → `12.5`、`－３` → `-3`），再支持 Unicode 负号、上标指数（`10⁻³`）、`×`/`·`/`⋅`（`2.5×10⁴`）、科学计数 `e/E`、千分位逗号 `1,200`，`decimal_comma=True` 时按小数点逗号解析 `1,5` 与 `1.234,5`。布尔、None、非有限数、空串、无法解析文本与超范围指数都抛 `FigError`。

单位表覆盖维度：voltage、current、length、time、frequency、temperature（`K`、`degC`、`degF`）、dimensionless、arbitrary（`a.u.`）、percent、power、pressure、field、resistance、concentration、mass。别名含 `µ`/`μ` 前缀、`°C`/`℃`、`°F`/`℉`、`Å`、`Ω`、`AU`/`A.U.`/`a.u`、`sec`、`hr`，以及中文写法：`毫伏`/`微伏`/`千伏`、`毫安`/`微安`、`毫米`/`微米`/`纳米`/`厘米`、`毫秒`/`微秒`/`分钟`/`小时`、`赫兹`/`千赫兹`、`开尔文`/`摄氏度`/`华氏度`、`任意单位`/`无量纲`/`百分比`、`瓦`/`毫瓦`、`帕`/`千帕`、`特斯拉`/`欧姆`/`摩尔每升`、`克`/`毫克` 等；`canonical_unit` 也先折叠全角字符再查表。`convert_unit` 返回 `(value, factor)`：绝对温度跨 K/°C/°F 用仿射换算；维度不同或 `a.u.` 与其它单位之间报错。`convert_delta` 对温差与不确定度只乘比例（degF 差 ×5/9，degC/K 差 ×1），不加偏移。

## 5. 证据等级与状态

- `direct`：来源上印出的文字或数值，如刻度标签、题注原文、表格单元格、`err` 印刷值；所引证据条目必须带 `text` 或 `quote`，否则审计报 `direct_without_text`。
- `inferred`：由像素读数或题注规则推得，如标定后的曲线值、峰值、趋势、柱高、误差帽、比例尺长度；需给 `locator` 与不确定度说明。
- `undetermined`：信息不足或相互矛盾，例如两锚点 `auto` 轴、被裁剪面板、缺少图例且无法归属的系列；`value` 必须为 null，并写 `reason`。
- 状态词：`success`、`partial`、`unable`、`refused`；非 `success` 必须有非空 `status_reason`。
