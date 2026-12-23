# 复核流程与自测

本文给出从读数表到最终 `result.json` 的复核顺序、规范代码的处理方式、与朴素捷径的对照结果，以及随附虚构 Fig. S1 与 Fig. 2 样例的实测数字。以下均为自造样例，不代表官方评分。

## 1. 操作顺序

1. 读实际输入 `/input/case.json`、`task.md` 与材料，抄下 `output_contract` 的必填字段、必答问题 ID、状态词表、证据等级与题面单位。
2. 按[规则与判据](rules.md)建立读数表：原始像素坐标、刻度标签、轴类型、图例、柱基线、误差帽、比例尺与每项 `locator`；不写算好的答案，不填无法确认的图例或轴类型。
3. 运行 `read <sheet.json> --out report.json`，查看总状态 `counts`、全局 `flags`、每个面板的 `flags`/`status`/`axes`，以及 `series`、`bars`、`boxes`、`heatmap`、`measurements`、`quality`、`captions`。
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
| `axis_missing` / `axis_unit_missing` / `empty_series` | warning | 轴、轴单位或系列缺失；不得编造单位，相关题目 `undetermined` |
| `legend_ambiguous` / `legend_conflict` | warning | 多个系列共用图例标记，归属不明；不得任选，相关数值入缺口 |
| `bar_category_mismatch` | warning | 柱名不在分类轴 `categories` 中；核对分组与图例 |
| `err_kind_unknown` | warning | `err_kind` 别名无法识别，按 `unspecified` 说明，不擅称 SD/SE/CI |
| `errorbar_incomplete` | warning | 误差帽缺上边或下边，误差被扣留；不得只报半侧 |
| `errorbar_printed_mismatch` | warning | 印刷 `err` 与像素误差帽不一致；复核读数，在答案中说明差异 |
| `annotation_locator_missing` / `annotation_target_missing` | warning | 显著性标记缺定位或 `pair` 指向未知组；核对题注与分组，不赋阈值 |
| `scale_bar_missing` / `box_uncalibrated` / `heatmap_uncalibrated` / `colorbar_missing` | error | 缺少标定，相关物理尺寸、箱统计或热图格数值被扣留 |
| `box_incomplete` / `box_order_inconsistent` | warning | 箱线分位缺失或次序矛盾；缺失统计量不补造，复核四分位分配 |
| `outliers_present` | info | 离群点单独记录，不计入须线；报告时分开说明 |
| `heatmap_duplicate_cell` / `heatmap_cell_invalid` | error | 热图格重复（保留先读入者）或行列/读数非法，该格不可用 |
| `heatmap_missing_cells` / `printed_pixel_mismatch` / `heatmap_empty` | warning | 热图缺格、印刷值与色条读数不一致或无可标定格；缺格不得补造 |
| `low_resolution` / `overexposed` / `panel_clipped` | warning | 低分辨率、过曝或裁剪面板；降级说明并在不确定度中注明，不重建缺失特征 |
| `measurement_locator_missing` | warning | 测量条目缺 `locator`；补定位后再用于证据 |
| `caption_missing` / `caption_invalid` / `caption_panel_unknown` / `caption_locator_missing` / `caption_quote_missing` | warning | 题注覆盖缺口或题注条目格式问题；相关面板状态降为 `partial`，题注推断需说明 |

5. 构造 `result.json`（见[输出契约](contract.md)）：保留全部原始字段与 `case_id`，逐题写 `value`、`unit`、`evidence_class`、`evidence`、`locator`、`uncertainty`、`recompute`；`undetermined` 的 `value` 为 `null` 并写 `reason`；`direct` 只用于有印刷文字证据的条目。
6. 运行 `audit result.json --case case.json --sheet reading.json --out audit.json`。退出码 3 表示有 error 级问题：按 `issues` 的 `path` 与 `code` 修正，再重跑；`warning` 如 `locator_panel_mismatch`、`extrapolated_claim` 也应逐项核对。
7. `ok=True` 后把 `verification` 填为 `{checked, issues, recomputed, ok, method}`（分别等于答案数、审计问题数、成功重算数）并再次 `audit` 确认仍为 0 error；`ok=true` 时若计数与再次审计不符会报 `verification_inconsistent` 或 `verification_*_mismatch`。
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

`demo` 生成的 Fig. S1 示例结果：读数表报告 `status=partial`（5 面板、5 系列、3 柱、1 测量；3 warnings、1 error，面板 E 为 `unable`）；审计 `ok=True`，9 条答案、9 条有证据、8 条被重算、0 error、0 warning。重算值：Q1 `log10`；Q2a 471.65 nm；Q2b 8.532 a.u.；Q3a 32.0 mV；Q3b 3.0 mV；Q4 1680.0 nm；Q5 `monotonic_increasing`；Q7 1.0 uA；Q6 因两锚点歧义保持 `undetermined`。展示的规范：`legend_missing`（面板 A 第三系列）、`baseline_nonzero`（面板 B）、`scale_discriminated`（面板 C）、`ambiguous_scale` 与 `series_unusable`（面板 E）。

虚构 Fig. 2 样例（`assets/example_case_b.json` 与 `example_reading_b.json`，含散点、箱线、热图、带非零基线与不对称误差棒的柱状图、低分辨率裁剪显微图，以及中文标签/单位和全角刻度 `０`）由 `demo2` 端到端演示。实测：读数表报告 `status=partial`（`counts`：5 面板、5 可用面板、2 系列、3 柱、3 箱、3 热图格、1 测量、4 题注；5 warnings、0 errors）。面板 a 判别为 `log10`（`scale_discriminated`）；面板 b 离群点 75 mV 单独记录（`outliers_present`）；面板 c 缺格（基因B, 处理）记 `heatmap_missing_cells`；面板 d 三根柱均 `baseline_nonzero`，“给药”组 95% CI 上下不对称记 `asymmetric_error`；面板 e 记 `axis_missing`、`low_resolution`、`panel_clipped` 与 `caption_missing`。审计 `ok=True`：11 条答案、11 条有证据、9 条被独立重算（direct 2 条、inferred 8 条、undetermined 1 条），0 error、0 warning。重算值：R1 `log10`；R2 Pearson r 0.90846；R3 中位数 40.0 mV（σ 0.25）；R4 IQR 20.0 mV（σ 0.35）；R5 热图印刷格 1.0 a.u.（direct，σ 0.0115129）；R6 缺失格保持 `undetermined`；R7 热图最大值 3.162 a.u.（σ 0.036）；R8 柱高 36.0 mV（σ 0.14）；R9 上误差 4.0 mV；R10 显著性定义 `p<0.05, 双侧 t 检验`（direct）；R11 由 80 px 对应 5 微米比例尺把 36 px 直径换算为 2250.0 nm（σ 14.0）。

`demo2` 的 `baseline_b` 对 Fig. 2 给出 `rows=6`、`over_5pct=6`，相对误差升序为 0.1111、0.2222、0.25、0.5、1.0、32.4：对数轴按线性内插（面板 a，px=250 处标签 0.1 被读成 3.34，最大相对误差 32.4）；柱顶当柱高（面板 d 对照/给药/洗脱 0.25/0.1111/0.2222）；误差帽全宽当单侧误差（对照 1.0、给药 0.5）。

## 3. 自测与确定性

回归测试位于仓库 `tests/test_reading_figures_skill.py`，43 项 unittest 全部通过（实测 6.0 秒左右）。在原有 20 项（数字解析与异常、单位换算含仿射温度与维度冲突、有效数字舍入、线性/对数标定与自动判别、两锚点歧义、声明冲突、异常刻度留一法、误差棒、比例尺与测量、峰值与抛物线细化、趋势分类、RDP、样例报告与规范、乱序与外推、读数表校验错误、合成 PNG 扫描与朴素对照、坏 PNG/JSON 诊断、审计清洁与变异、CLI 退出码、demo 确定性与打包）之外，新增 23 项覆盖：全角数字与中文单位、声明 `log2`/`ln` 及其冲突、`err_kind` 别名/缺帽/印刷误差交叉核对、柱类别不匹配、散点相关与退化数据、箱线分位/离群点/顺序矛盾、热图色条与印刷格核对/缺格/重复格、题注覆盖与质量标记、标注定位与目标、双轴缺 `y2_axis`、审计新重算种类 `correlation`/`fit`/`box`/`heatmap_cell`/`heatmap_stat`、`extrapolated_claim`、结构字段与 `verification` 一致性、`locator_panel_mismatch`、CLI 未知选项与非有限 `--px-sigma`、路径含空格与中文、`demo2` 两次运行逐字节一致、打包与文档检查。运行：

```sh
python -B -X utf8 -m unittest discover -s tests -p test_reading_figures_skill.py -v
```

测试只在临时目录写文件。`demo` 在两个新临时目录各跑一次，`result.json`、`report.json`、`audit.json`、`baseline.json`、`scan.json`、`synthetic_spectrum.png`、`synthetic_spec.json` 逐字节一致；`demo2` 同样在两处运行，`result_b.json`、`report_b.json`、`audit_b.json`、`baseline_b.json` 逐字节一致，且 JSON 为 LF、无 BOM。

## 4. 常见问题

- `recompute_mismatch`：先查单位与容差；声明值应与 `value_with_sigma` 的舍入结果一致，不要超前多写小数。
- `uncalibrated_source` 或 `recompute_failed`：来源面板有未解决 error 规范或 `recompute` 指向不存在的面板/系列；改为 `undetermined` 并写原因，或修正来源。
- `scan` 报 `found N horizontal and M vertical line candidates` 或 `could not find a long horizontal and vertical axis line`：位图有网格线、多曲线、粗边框或抗锯齿；改用读数表。
- `read_png` 报调色板、位深或隔行不支持：导出为 8 位灰度/RGB 非隔行 PNG，或直接使用读数表。
- `verification_inconsistent` 或 `verification_*_mismatch`：修改答案或读数表后未重跑审计，或 `checked`/`recomputed`/`issues` 与本次计数不符；重新运行 `audit` 并把计数改为实际值。
- `printed_pixel_mismatch`：热图某格印刷值与色条换算值差超过 `max(2.5σ, 0.5%, 1e-9)`；核对 `bar_px`、色条刻度与 `printed`，答案仍按印刷值 `direct` 报告并在不确定度/说明中写明差异，不要静默选一个。
- `extrapolated_claim`：答案超出刻度锚点范围；确认是否读数错误，若确为外推须在 `uncertainty.note` 与 `locator` 说明。
- 所有示例与测试数字只反映自造材料，不代表官方评分，也不构成对平台基础 Agent 的收益估计。
