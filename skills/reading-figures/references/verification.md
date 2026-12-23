# 复核流程与自测

本文给出从读数表到最终 `result.json` 的复核顺序、代码给出规范时的处理方式、与朴素捷径的对照结果，以及随附自造样例的实测数字。以下均为自造样例，不代表官方评分。

## 1. 操作顺序

1. 读实际输入 `/input/case.json`、`task.md` 与材料，抄下 `output_contract` 的必填字段、必答问题 ID、状态词表、证据等级与题面单位。
2. 按[规则与判据](rules.md)建立读数表：原始像素坐标、刻度标签、轴类型、图例、柱基线、误差帽、比例尺与每项 `locator`；不写算好的答案，不填无法确认的图例或轴类型。
3. 运行 `read <sheet.json> --out report.json`，查看总状态与每个面板的 `flags`、`status`、`axes`、`series`、`bars`、`measurements`。
4. 逐项处理规范代码，再决定该面板能回答什么；不能回答的题目记 `undetermined` 并把缺口写进 `missing`。

| 规范代码 | 级别 | 处理 |
| --- | --- | --- |
| `legend_missing` | warning | 系列身份未核实；保留但不用于数值答案，缺口入 `missing` |
| `ambiguous_scale` | warning | 两锚点无法区分线性/对数；补第三刻度或声明轴类型，否则相关题目 `undetermined` |
| `inconsistent_ticks` | error/warning | 查 `suspect_ticks` 与刻度像素、标签方向；无法排除则 `undetermined` |
| `scale_conflict` | warning | 声明的轴类型与几何冲突；核对题注/刻度后重填 |
| `series_unusable` / `bar_uncalibrated` | error | 轴未标定，数值被扣留；不得绕过工具手算声称 `inferred` |
| `x_uncalibrated` | error | x 值被扣留；仅报告 y 或标 `undetermined` |
| `extrapolated_points` | warning | 有读数位于刻度跨度外；说明外推并放大不确定度 |
| `unsorted_curve` | info | 已按 x 排序，`index` 均指排序后位置 |
| `baseline_nonzero` | info | 柱高已减基线；在证据里写明基线读数 |
| `baseline_missing` | error | 对数轴柱状图缺基线，柱高未定义 |
| `bar_on_log_axis` | warning | 对数轴柱长与数值不成比例，需核对图型或改用点读 |
| `err_kind_unspecified` | warning | 误差棒类型未记录；报告时注明 unspecified，不擅称 SD/SE |
| `asymmetric_error` / `log_errorbar_asymmetric` | info | 上下误差分别报告 |
| `p_definition_missing` | warning | 显著性符号无题注定义，不赋数值阈值 |
| `unit_not_convertible` / `measurement_invalid` | warning/error | 单位不可换算或测量条目非法，保留原单位或列入缺口 |
| `axis_missing` / `empty_series` | warning | 轴或系列缺失，相关题目 `undetermined` |

5. 构造 `result.json`（见[输出契约](contract.md)）：保留全部原始字段与 `case_id`，逐题写 `value`、`unit`、`evidence_class`、`evidence`、`locator`、`uncertainty`、`recompute`；`undetermined` 的 `value` 为 `null` 并写 `reason`；`direct` 只用于有印刷文字证据的条目。
6. 运行 `audit result.json --case case.json --sheet reading.json --out audit.json`。退出码 3 表示有 error 级问题：按 `issues` 的 `path` 与 `code` 修正，再重跑。
7. `ok=True` 后把 `verification` 填为 `{checked, issues, recomputed, ok, method}` 并再次 `audit` 确认仍为 0 error。
8. 交付到 `/app/output`，确认没有临时路径、没有 `__pycache__`、文本为 UTF-8 无 BOM。

## 2. 与朴素捷径的对照

`baseline <sheet.json>` 将常见捷径与标定结果比较，任何相对误差超过 5% 的行都算不合格：

- `bar_by_top_value`：把柱顶读数直接当柱高（忽略非零基线）。
- `error_bar_full_span`：把误差帽全宽当作单侧误差或对称误差。
- `axis_model`：把自动识别的对数轴当线性轴，用首末刻度直线内插。
- `peak_height`：忽略基线/轴类型，直接按线性刻度读峰高。

自造 Fig. S1 样例（`assets/example_case.json` 与 `example_reading.json`）实测：`rows=8`，`over_5pct=8`：

| 面板 | 捷径 | 相对误差 |
| --- | --- | ---: |
| B | `bar_by_top_value`（ctrl / drug / wash） | 0.25 / 0.125 / 0.2222 |
| B | `error_bar_full_span`（三组） | 1.0 / 1.0 / 1.0 |
| C | `axis_model` | 4.05 |
| C | `peak_height` | 0.1297 |

合成光谱图（`synthetic_spectrum.png`，640×420，x 线性 380–720 nm，y log10 0.05–200，真值峰中心 532 nm、峰高 45.5 a.u.）实测：

| 方法 | 相对 RMSE | 峰位 nm（误差） | 峰高 a.u.（误差） |
| --- | ---: | --- | --- |
| 标定扫描（`scan`，515 点） | 0.00729 | 531.01（0.99） | 44.779（0.721） |
| 朴素框边线性（`naive_frame_calibration`） | 47.7266 | 531.538（—） | 82.018（36.518） |

`demo` 生成的示例结果：读数表报告 `status=partial`（5 面板、5 系列、3 柱、1 测量；3 warnings、1 error，面板 E 为 `unable`）；审计 `ok=True`，9 条答案、9 条有证据、8 条被重算、0 error、0 warning。重算值：Q1 `log10`；Q2a 471.65 nm；Q2b 8.532 a.u.；Q3a 32.0 mV；Q3b 3.0 mV；Q4 1680.0 nm；Q5 `monotonic_increasing`；Q7 1.0 uA；Q6 因两锚点歧义保持 `undetermined`。虚构样例展示的规范：`legend_missing`（面板 A 第三系列）、`baseline_nonzero`（面板 B）、`scale_discriminated`（面板 C）、`ambiguous_scale` 与 `series_unusable`（面板 E）。

## 3. 自测与确定性

回归测试位于仓库 `tests/test_reading_figures_skill.py`，20 项 unittest 覆盖：数字解析与异常、单位换算（含仿射温度、温差、维度冲突、未知单位）、有效数字舍入、线性/对数标定与自动判别、两锚点歧义、声明冲突、异常刻度留一法、误差棒（线性对称/不对称、对数不对称）、比例尺与测量、峰值与抛物线细化、趋势分类、RDP 关键点、样例读数表报告与规范、乱序与外推、读数表校验错误、合成 PNG 扫描与朴素对照、坏 PNG/JSON 诊断、审计清洁结果与 20 余种变异、CLI 退出码、两次演示逐字节一致、打包文件检查。运行：

```sh
python -B -m unittest discover -s tests -p test_reading_figures_skill.py -v
```

测试只在临时目录写文件。`demo` 在两个新临时目录各跑一次，`result.json`、`report.json`、`audit.json`、`baseline.json`、`scan.json`、`synthetic_spectrum.png`、`synthetic_spec.json` 逐字节一致，且 JSON 为 LF、无 BOM。

## 4. 常见问题

- `recompute_mismatch`：先查单位与容差；声明值应与 `value_with_sigma` 的舍入结果一致，不要超前多写小数。
- `uncalibrated_source` 或 `recompute_failed`：来源面板有未解决 error 规范或 `recompute` 指向不存在的面板/系列；改为 `undetermined` 并写原因，或修正来源。
- `scan` 报 `found N horizontal and M vertical line candidates` 或 `could not find a long horizontal and vertical axis line`：位图有网格线、多曲线、粗边框或抗锯齿；改用读数表。
- `read_png` 报调色板、位深或隔行不支持：导出为 8 位灰度/RGB 非隔行 PNG，或直接使用读数表。
- 所有示例与测试数字只反映自造材料，不代表官方评分，也不构成对平台基础 Agent 的收益估计。
