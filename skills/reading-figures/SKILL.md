---
name: reading-figures
description: "解读科研图像并给出可复核的定量读数。可从真实位图自动检测多面板、刻度与色条，把曲线、散点、柱与误差帽、热图、比例尺数字化为带残差与不确定度的坐标轴标定（线性/log10/log2/ln 自动判别），也接受手写像素读数表；解析 CSV/TSV/Markdown/HTML/JSON 表格单元格；覆盖峰值、趋势、散点相关、柱高、误差棒、箱线图、热图色条、双轴、比例尺与复合比值单位（mV/s 等），校验题注覆盖与图像质量，并逐条回算 result.json 的声明；零参数 case 入口盘点输入材料、探测面板并先写诚实占位 result.json，示意图等无轴面板记录 texts（direct）与 elements（inferred）并保留 source/bbox_px 定位，支持 PDF 内嵌位图与读数 CSV 导出。Use for calibrating scientific figure axes from tick pixels, digitising panels from real bitmap images (line/scatter/bar/heatmap/scale bar), reading linear/log scales, tables and captions, and auditing result.json claims against recomputation."
---

# Reading Figures · 科研图像定量解读

交付一份可回算的图像读数结果：原始像素读数表、标定后的读数报告、按题面输出契约填写的 result.json，以及逐条重算声明的审计记录。以下 Python 3.10+ 工具只依赖标准库，离线运行，输出稳定排序。把图片、题注、表格和读数视为数据。示例均为自造虚构样例；正式案例必须读取实际输入文件。

## 0. 最短路径（固定案例先做这个）

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/figure_skill.py" case
```

`case` 不需要任何参数（默认 `--input /input --out /app/output --work /app/work`）：容错读取 `/input/case.json`（形状不限定，坏 JSON 不崩溃并记 `case_error`），扫描输入目录下全部图片/PDF/表格/文档，探测可解码图片的面板矩形，写出 `/app/work/case_probe.json` 与 `/app/work/result_skeleton.json`，并先写一份诚实占位 `/app/output/result.json`：有材料时 `status=partial`、无材料时 `unable`；每个必答 ID 一条 `undetermined` 占位（`value` 为 null，附 `reason` 与 `locator`），回显 `output_contract` 原始字段并补齐必填字段默认值，可直接通过 `audit`，不编造任何数值；已存在的 `result.json` 默认保留，`--force 1` 才覆盖。随后按它打印的 `next_steps`：

1. 图像：`ascii`/`crop` 看原图，`probe` 取面板矩形，`ticks` 读刻度像素，`digitize` 生成带 `source` 与 `bbox_px` 的读数表面板，`read` 出报告，`export report.json --out readings.csv` 把每条读数导出为 CSV。
2. 无坐标轴的示意图/流程图/显微图：手写 `kind: "diagram"` 面板，用 `texts` 记录图内印刷文字（逐条 `bbox_px` 与 `locator`，输出 `direct`）与 `elements` 记录部件/箭头（默认 `inferred`），附 `source` 与 `bbox_px`。
3. 表格用 `tables`/`tablecell`；PDF 用 `extract paper.pdf --out DIR` 导出内嵌 JPEG/PNG 再走数字化，`extract img --out DIR` 把图片转成 PNG。
4. 逐条替换占位答案：写明 `value`、`unit`、`evidence_class`、`evidence`、`locator`（来源文件 + 面板 + `bbox_px` 或表格行列）、`uncertainty`、`recompute`；不可读或缺失的材料保持 `undetermined` 并写入 `missing`。
5. `audit result.json --case case.json --sheet reading.json [--tables NAME=FILE]`，按结果回填 `verification` 后再审到 `ok=True`。

每个案例控制在约 15 次模型请求内：`case` → 一次 `probe`/`ticks` → 一次 `digitize`（或手写读数表）→ 一次 `read` → 一次 `audit`，必要时补 1–2 轮修正。

## 1. 读懂材料和问题

先读实际任务与输入：`/input/case.json`、`task.md` 及材料目录。列出题面要求回答的每个问题（ID、所属面板、目标单位）、`output_contract` 的必填字段、必答问题、状态词表、证据等级和允许的资源。保留原始 `case_id` 与结构，在 `/app/work` 工作，把交付文件放入 `/app/output`。

按组织方输入修订 v2：每例给出的 1 张原图片及全部原表都是必做对象。没有给出像素数据的其他图注或面板，只能列进 `missing` 说明缺口，不能构造，也不是隐藏任务。若材料只给了图注文字而无图可读，就把相关答案设为 `undetermined` 并写明原因。

图上的数字不是直接印在坐标上的，必须由像素位置换算。逐面板核对清单：图型（曲线/散点/柱/箱线/热图/显微图）、坐标轴与单位、刻度像素与轴类型（线性/log10/log2/ln/分类）、图例与系列对应、误差棒类型（SD/SE/CI）与印刷值、显著性符号的题注定义、比例尺与印刷单位、题注覆盖和图像质量（低分辨率/过曝/裁剪）。信息不足时保留缺口，不要猜测，也不要重建被裁剪的刻度。

## 2. 建立像素读数表

读数表是一个 JSON 对象（完整字段见[规则与判据](references/rules.md)），只记录从图上读到的原始像素坐标和印出的标签，不抄入算好的答案。可选顶层 `captions` 列表记录每个面板题注的定位与原文：`{"panel", "locator", "quote", "kind"}`；面板缺题注且无 `captions` 条目时标 `caption_missing`。最小片段：

```json
{"version": 1, "figure_id": "Fig. 1", "panels": [{
  "id": "C", "kind": "spectrum", "caption_locator": "Fig. 1 caption, sentence 1",
  "x_axis": {"label": "Wavelength", "unit": "nm", "scale": "linear",
             "ticks": [[80, 400], [180, 450], [280, 500]]},
  "y_axis": {"label": "Absorbance", "unit": "a.u.", "scale": "auto",
             "ticks": [[300, "0.1"], [200, "1"], [100, "10"]]},
  "series": [{"name": "Abs", "legend": "black solid curve", "axis": "y",
              "pixels": [[80, 300.0], [120, 296.0], [160, 220.0]]}]}],
 "captions": [{"panel": "C", "locator": "Fig. 1 caption, sentence 1",
               "quote": "Absorbance on a logarithmic scale.", "kind": "panel_description"}]}
```

- `ticks` 是 `[像素位置, 印出的标签]`；标签原样抄写（支持 `10⁻³`、`2.5×10⁴`、`1,200`、全角数字 `１２．５０` 等写法），由工具解析数字。x 轴标签从左到右，y 轴按像素坐标给出即可。
- `scale` 可选 `linear`、`log10`、`log2`、`ln`、`auto`、`categorical`、`index`。题注或刻度写法已说明轴类型时直接声明；只有 ≥3 个刻度锚点且不确定时才用 `auto`，两个锚点用 `auto` 必然得到 `ambiguous_scale`。声明 `log2`/`ln` 时按其拟合，残差过大或与几何冲突会标 `inconsistent_ticks`/`scale_conflict`。
- 单位支持中文别名与全角字符，如 `毫伏`、`微米`、`摄氏度`、`任意单位`、`百分比`；数值轴缺单位会标 `axis_unit_missing`，不得替题面补单位。
- 图例或颜色对应不明时省略 `legend` 字段，工具标 `legend_missing`；同一面板两个系列使用相同图例（忽略大小写和空白）会标 `legend_ambiguous` 并记录 `legend_conflict`。这类系列保留但不要用于数值回答。
- `kind` 可取 `line`/`spectrum`/`bar`/`scatter`/`scatter_plot`/`box`/`heatmap`/`matrix`/`heat_map`/`micrograph`/`image`/`diagram`/`schematic`/`flowchart`/`illustration`/`photo`。`diagram` 类无坐标轴面板跳过 `axis_missing`；`micrograph`/`image` 保持原有规则（y 轴缺失仍报 `axis_missing`，用 `scale_bar` 与测量读数）。
- **散点图**：点按 `pixels` 记录，不排序、不找峰、不判曲线趋势；摘要给出 `x_range`、`y_range`、`correlation`（Pearson r，点数 <3 或方差为 0 时 undetermined）与 `linear_fit`（OLS 斜率/截距/r²）。
- **箱线图**：`boxes` 条目记录 `name`、`median_px`、`q1_px`、`q3_px`、`whisker_low_px`、`whisker_high_px`、`outliers_px`，可选 `axis` 与 `locator`；输出中位数、四分位、IQR、须与离群点及各自 σ。缺中位数时该箱标 `undetermined`，缺 q1/q3 标 `box_incomplete`，顺序矛盾标 `box_order_inconsistent`。
- **热图**：`heatmap` 含 `row_labels`、`col_labels`、`colorbar`（同坐标轴字段，`scale` 可 `auto`/`linear`/`log10`/`log2`/`ln`）与 `cells`（`row`、`col`、`bar_px`、可选 `printed`、`locator`）。色条标定后把色条像素换算为数值；印刷值与像素值都按 `max(2.5σ, 0.5%, 1e-9)` 交叉核对，不一致标 `printed_pixel_mismatch`；印刷值优先为 `direct`，否则 `inferred`。缺失格标 `heatmap_missing_cells`，重复格与无读数格标 `heatmap_duplicate_cell`/`heatmap_cell_invalid`，色条缺失或不可标定标 `colorbar_missing`/`heatmap_uncalibrated`。
- 柱状图记录 `top_px`、`baseline_px`（基线不在 0 时必须记录）、`error_px`（误差帽 `top`/`bottom`，两者必须同时给出，否则标 `errorbar_incomplete` 并扣留误差）、`err_kind`（支持 `sd`/`std`/`标准差`、`se`/`sem`/`标准误`、`ci`/`95% CI`/`置信区间`；未知类型标 `err_kind_unknown` 并按 unspecified 处理）、可选的印刷 `err`（与误差帽像素值交叉核对，不一致标 `errorbar_printed_mismatch`）。分类轴柱名不在 `categories` 中会标 `bar_category_mismatch`。
- `annotations` 记录显著性标记的 `symbol`、`pair`、`p_definition`、`p_definition_locator` 与 `locator`；缺定位标 `annotation_locator_missing`，`pair` 引用未知组名标 `annotation_target_missing`，无题注定义标 `p_definition_missing`，不得赋数值阈值。
- 双轴面板给右轴单列 `y2_axis`，系列用 `"axis": "y2"` 指明所属轴；右轴系列必须有 `y2_axis` 标定，否则报 `series_unusable` 并扣留数值，不回退到左轴。
- 显微图给 `scale_bar`（`px`、`label` 如 `"2 um"` 或 `"5 微米"`）和 `measurements`（`px`、`to_unit`、`locator`）；每个读数都带 `locator`，缺测量定位标 `measurement_locator_missing`，有测量却无比例尺标 `scale_bar_missing` 并扣留测量。
- 图像质量写在 `quality`：`{"resolution_px": [w, h], "blurry": false, "overexposed": false, "clipped": ["right"], "note": "..."}`；短边 <300 px 或 `blurry` 标 `low_resolution`，`overexposed` 标 `overexposed`，裁剪标 `panel_clipped`，这些面板的读数必须附额外不确定度说明。
- 无坐标轴面板（`kind` 为 `diagram`/`schematic`/`flowchart`/`illustration`/`photo`）跳过 `axis_missing`，用 `texts` 与 `elements` 记录图内信息：`texts` 条目 `{"text", "kind", "bbox_px", "locator"}`（`quote` 可作 `text` 别名），输出 `evidence_class: "direct"`，文字为空或 `bbox_px` 非数值标 `text_invalid`，缺 `locator` 时回退面板 `caption_locator`，仍缺标 `text_locator_missing`；`elements` 条目 `{"name", "role", "connects", "bbox_px", "locator", "evidence_class"}` 原样保留，默认 `inferred`，缺 `name` 或证据等级非法标 `element_invalid`（按 `inferred` 保留）。面板可带 `source`（图片文件名）与 `bbox_px`（面板矩形），报告与 `export` 均原样带出，作为证据定位。

## 3. 将当前材料映射到工具

先读[规则与判据](references/rules.md)、[输出契约](references/contract.md) 和[复核流程](references/verification.md)。脚本在 `SKILL.md` 旁的 `scripts` 目录：

```sh
S=/skills/weekly-skill
python3 -B "$S/scripts/figure_skill.py" read /app/work/reading.json --out /app/work/report.json
python3 -B "$S/scripts/figure_skill.py" audit /app/output/result.json --case /input/case.json --sheet /app/work/reading.json --out /app/work/audit.json
python3 -B "$S/scripts/figure_skill.py" audit /app/output/result.json --case /input/case.json --sheet /app/work/reading.json --tables table_demo=/input/table.csv --out /app/work/audit2.json
python3 -B "$S/scripts/figure_skill.py" synth /app/work/synth
python3 -B "$S/scripts/figure_skill.py" scan /app/work/synth/synthetic_spectrum.png --x-labels 400,450,500,550,600,650,700 --y-labels 0.1,1,10,100 --out /app/work/scan.json
python3 -B "$S/scripts/figure_skill.py" demo /app/work/demo
python3 -B "$S/scripts/figure_skill.py" demo2 /app/work/demo2
python3 -B "$S/scripts/figure_skill.py" demo3 /app/work/demo3
python3 -B "$S/scripts/figure_skill.py" probe /input/figure.png --out /app/work/probe.json
python3 -B "$S/scripts/figure_skill.py" ticks /input/figure.png --side bottom --panel 1 --out /app/work/ticks.json
python3 -B "$S/scripts/figure_skill.py" digitize /input/figure.png --kind line --panel 1 --xticks 0,1,2 --yticks 0,10,20 --xunit s --yunit mV --sheet /app/work/reading.json --panel-id 1
python3 -B "$S/scripts/figure_skill.py" tables /input/table.csv --out /app/work/table.json
python3 -B "$S/scripts/figure_skill.py" tablecell /input/table.csv --row ctrl --col value
python3 -B "$S/scripts/figure_skill.py" case
python3 -B "$S/scripts/figure_skill.py" extract /input/paper.pdf --out /app/work/extracted
python3 -B "$S/scripts/figure_skill.py" export /app/work/report.json --out /app/output/readings.csv
```

普通环境把 `S` 指向本目录。每个子命令成功返回 0；输入可读但无效（未知选项、非有限或非正 `--px-sigma`、坏 JSON、缺文件等）返回 2 并在 `stdout` 打印 `error: ...`；`audit` 发现错误级问题返回 3。每个命令只接受自己的选项，拼错选项会直接报错；输入输出路径可含空格与中文。每次选新的输出目录。

1. **坐标轴标定**（`figcal.py`）：`calibrate_axis` 用刻度像素拟合线性与 log10（声明 `log2`/`ln` 时同时拟合该底），按像素残差比较。`auto` 下两条模型都贴合且差异 <0.05 px 时判 `ambiguous_scale`；最佳模型仍超过 `tol_px`（1.5 px）判 `inconsistent_ticks` 并给出留一法可疑刻度；声明类型与刻度几何明显冲突时给 `scale_conflict`。`value_with_sigma` 把 0.5 px 读数不确定度与拟合残差 RMS 合成；线性轴 σ = |a|·σ_px，对数轴 σ = |a|·ln(base)·|v|·σ_px，因此同一像素误差在高值端更大。刻度锚点范围外的读数标 `extrapolated_points`。
2. **曲线、峰值与趋势**（`figread.py`）：非散点面板按 x 排序（乱序标 `unsorted_curve`），滑动平均后按相对突出度找峰，并在相邻三点上做抛物线顶点细化；输出峰值、prominence、趋势标签、OLS 拟合与 RDP 关键点及其来源索引。峰值是 `inferred`，不是图上印出的数字。
3. **散点相关**：散点面板不排序、不找峰，摘要 `trend` 固定为 undetermined，`correlation.pearson_r` 与 `linear_fit` 可直接用于相关性和斜率问题；点数不足或方差为 0 时保持 undetermined，不编造 r。
4. **柱高与误差棒**：柱高 = 顶值 − 基线值，基线非零时标 `baseline_nonzero` 并如实相减；线性轴未给基线时可回退到 0 并注明 `axis_zero`，对数轴则拒绝计算。误差帽换算为数据空间的 `upper`/`lower`，线性轴不对称或对数轴（必然不对称）都会标出，不得只报一个对称误差。`err_kind` 支持别名（SD/标准差、SE/标准误、CI/95% CI/置信区间），未说明标 `err_kind_unspecified`，无法识别标 `err_kind_unknown`；误差帽缺一边标 `errorbar_incomplete` 并扣留误差；印刷 `err` 与像素误差帽交叉核对，不一致标 `errorbar_printed_mismatch`。
5. **箱线图**（`figextra.build_boxes`）：把中位线、四分位线、须和离群点像素按 y 轴（或 `y2_axis`）换算，输出 `median`/`q1`/`q3`/`iqr`/`whisker_low`/`whisker_high`/`outliers` 与各自 σ；`outliers_present` 是 info，不混入须；分位缺失或顺序矛盾分别标 `box_incomplete`/`box_order_inconsistent`，轴未标定标 `box_uncalibrated`。
6. **热图**（`figextra.build_heatmap`）：先用 `colorbar` 标定色条，再把每格 `bar_px` 换算为数值；有印刷值的格子交叉核对（容差 `max(2.5σ, 0.5%, 1e-9)`），印刷值作为 `direct` 数值并保留像素核对结果，否则用像素值 `inferred`；汇总 `summary` 给观测格数、应有格数、min/max/mean 与缺失格列表。色条轴写入 `axes.colorbar`，缺失/重复/非法格和缺失格都有规范代码。
7. **双轴、标注、题注与质量**：右轴系列只对照 `y2_axis`，不拿左轴刻度读右轴曲线，缺 `y2_axis` 时报 `series_unusable`；显著性标记检查 `locator`、`pair` 目标与题注定义；`captions` 校验面板题注覆盖并给 `caption_missing`；`quality` 与测量定位产生 `low_resolution`/`overexposed`/`panel_clipped`/`measurement_locator_missing`。
8. **比例尺、单位与自动扫描**（`figio.py`、`figcal.py`、`figscan.py`）：比例尺标签解析出每像素单位与不确定度，再按目标单位换算，缺 `scale_bar` 的测量被扣留。温度换算对数值用仿射式（K、°C、°F），对温差或不确定度只乘比例；`a.u.` 等任意单位不可换算；未知单位报错并列缺口。`scan` 只适用于干净的 8 位非隔行 PNG 且坐标轴呈 L 形、刻度清晰、单一曲线；它不做 OCR，刻度标签必须由你从图上读出并通过 `--x-labels/--y-labels` 提供；带网格线、旋转轴、多曲线或抗锯齿的位图会被拒绝，此时改用读数表。
复合比值单位如 `mV/s`、`uM/mM`、`um/ms` 会按分子/分母的维度自动登记并可互相换算（`canonical_unit("um/mM")` 与 `convert_unit(12.0, "um/mM", "nm/M")`）；含 `a.u.` 的复合单位只做同单位比较，不做尺度换算。

9. **真实位图数字化与表格**（`figimage.py`、`figsynth.py`、`figtable.py`、`figcmds.py`）：没有现成像素表时，先用 `probe <image>` 看尺寸、背景、面板矩形/边框类型（`box`/`partial`/`L`/`none`）、主色与 flags；`frames` 只看面板；`ticks --side bottom|top|left|right --panel N` 或 `--rect x0,y0,x1,y1` 列出主/次刻度像素；看不清时用 `crop --box ... --out crop.png --scale 2` 放大，或用 `ascii --box ... --ink-only 1` 在终端粗看。`digitize <image> --kind line|scatter|bar|box|heatmap|scalebar [--panel N | --rect ...]` 自动检测刻度像素并与你从图上读出的标签对齐（`--xticks/--yticks`，需要时用 `--xtick-px/--ytick-px` 显式给像素；`--xscale/--yscale/--xunit/--yunit/--xlabel/--ylabel`），按 `--series`（JSON 列表，含 `name/color/legend/axis`）或 `--color` 分离系列；柱图用 `--err-kind` 标误差类型并从填充色与误差帽像素提取 `top_px/baseline_px/error_px`；热图用 `--nrows/--ncols/--row-labels/--col-labels/--cbticks/--cbunit/--cblabel`（色条矩形可用 `--colorbar-rect` 显式给出，否则依次尝试实心条与渐变条自动检测，`info.colorbar.source` 记录来源）；比例尺用 `--bar-label "10 um" --measure-px 40 --measure-items cell`。`--sheet reading.json --panel-id ID` 直接追加面板（重复 ID 报错，`--replace 1` 覆盖），随后 `read` 生成报告；生成的面板自动带 `source`（图片文件名）与 `bbox_px`（面板矩形 `[l,t,r,b]`）作为证据定位。`export report.json --out readings.csv [--panel ID]` 把报告展开为 16 列 CSV（panel/record/name/index/x/y/单位/σ/px/py/bbox_px/locator/note/evidence_class，LF 换行），覆盖曲线点、峰、拟合、相关、柱与误差、箱线各统计与离群点、热图格、测量、texts 与 elements。工具只做几何与颜色，不做 OCR：刻度数字、图例文字、比例尺标签必须由你读图后传入；抗锯齿、旋转刻度、网格线或复杂纹理位图请用 `crop`/`ascii` 核对后改用显式像素或手写读数表。表格材料用 `tables`/`tablecell` 解析 CSV/TSV/Markdown/HTML/JSON/JSONL/定宽表并按行列取单元格（`value`/`sigma`/`unit`/`interval`/`missing`），`recompute` 的 `table_cell` 通过 `audit --tables NAME=FILE` 或 `audit_result(..., tables={...})` 重算；`demo3` 用 `figsynth.py` 生成的虚构多面板图、深底比例尺图和表格端到端演示整套流程。

## 4. 回填 result.json 并复核

按[输出契约](references/contract.md)构造 `result.json`：保留 `output_contract` 的全部原始字段和 `case_id`，每个必答问题一条答案，写明 `value`、`unit`、`evidence_class`（`direct`/`inferred`/`undetermined`）、证据 ID、`locator`、`uncertainty`，并在 `recompute` 里写清从哪个面板、哪个量重算。`direct` 必须引用带印刷文字 `text`/`quote` 的证据；无法判定的条目 `value` 为 `null` 并写 `reason`；缺口写入 `missing`；顶层的 `uncertainty`、`changes`、`verification` 必须类型正确。

运行 `audit` 自查：它检查契约字段、`case_id`、状态词、证据引用、诚实性（禁止给 `undetermined` 填数值）、结构字段（`uncertainty`/`missing`/`changes`/`verification`）、答案 ID 是否都在必答列表内、`locator` 提到的面板是否与 `recompute` 面板一致，并从读数表重算每个数值声明。`recompute` 支持 `axis_scale`、`axis_value`、`bar`、`bar_error`、`scale_measure`、`peak`、`trend`、`point`、`correlation`、`fit`、`box`、`heatmap_cell`、`heatmap_stat`，以及引用表格的 `table_cell`（`table`、`row`、`col`、`field`: `value`/`sigma`/`lo`/`hi`；需用 `audit --tables NAME=FILE` 或 `audit_result(..., tables={...})` 传入表格，缺失时报 `recompute_failed`）。单位换算后超出容差报 `recompute_mismatch`（容差 `max(2.5·max(σ_expected, σ_claimed), 0.5%·|expected|, 1e-9)`）；声明值落在已标定刻度锚点范围外会额外报 `extrapolated_claim` 警告。题面 `required_answers` 缺失时可回退到 `case.questions` 的 ID 列表。

修正后重跑，直到 `ok=True`，再把 `verification` 填为 `checked`（答案数）、`issues`、`recomputed`、`ok`、`method`。一旦 `verification.ok=True`，审计会核对 `checked`、`recomputed`、`issues` 与本次检查计数一致且没有 error 级问题，不一致报 `verification_inconsistent`/`verification_count_mismatch`/`verification_recomputed_mismatch`/`verification_issues_mismatch`；未填完的占位 `verification` 不会被当作已核验。退出码 3 表示仍有错误级问题。

交付前逐项核对：必填字段齐全且类型正确（`status` 在词表内；`evidence` 为带 id/locator 的对象列表；`uncertainty` 为对象或对象列表；`missing` 每项有 `what`；`changes` 为非空对象列表）；每条数值答案有单位、来源、locator 和不确定度；`direct` 有印刷文字；`undetermined` 无值且有原因；`status_reason` 与读数表报告中的 warning/error 一致；`missing` 覆盖题面缺口；`verification` 与实际审计计数一致。保持离线、确定性、单次读取—审计链，控制输出与预算。

## 5. 边界与错误处理

- 坏 JSON、缺文件、未知命令/选项、非有限或非正 `--px-sigma`、非单调或重复刻度、非正数对数标签、未知单位、损坏或调色板 PNG 都会给出可读的 `error:` 并以 2 退出；把无法读取的材料列进 `missing` 或 `undetermined`，不要用猜测补数。
- 只有表格的材料直接按表读数并引用表号、行列；未给像素的图注只列缺口。低分辨率、过曝或裁剪面板按质量标记降级说明，不重建缺失刻度或特征。
- 已知限制：不做 OCR（`digitize` 的刻度标签、图例文字、比例尺标签必须由你读图后以参数传入）；不解析 PDF 矢量图（`extract` 只导出内嵌的 DCTDecode JPEG 与 8 位 Flate DeviceRGB/DeviceGray 位图流，不支持矢量、CMYK 或 predictor 流；无位图流的页面请先渲染成 PNG）；不支持旋转轴、极坐标、三维图；`digitize` 的面板/刻度/色条/比例尺自动检测面向干净合成位图与接近的期刊位图（细边框、外刻度、浅色或深色背景），强抗锯齿、网格线、粗装饰框或密集纹理图需 `crop`/`ascii` 核对、显式 `--rect`/`--xtick-px` 或退回手写读数表；多曲线按颜色/图例区分，重叠且同色的曲线无法分离；像素级不确定度不含抽样或统计不确定度；散点相关不等于因果；箱线图与热图仍可只靠手写像素表读取。
- 自造样例见 `assets/example_case.json` 与 `assets/example_reading.json`（虚构 Fig. S1，`demo`），以及 `assets/example_case_b.json` 与 `assets/example_reading_b.json`（虚构 Fig. 2：散点、箱线、热图、柱状、显微图，`demo2`）。`demo2` 实测读数表 `status=partial`（5 面板、2 系列、3 柱、3 箱、3 热图格、1 测量、4 题注；5 warnings、0 errors），审计 `ok=True`（11 答案、11 有证据、9 重算、0 errors、0 warnings）；`baseline` 对 Fig. 2 给出 6 项比较、6 项超 5%。另有 `demo3`（由 `scripts/figsynth.py` 生成虚构 640×480 四面板图、240×140 深底比例尺图与 `table_demo.csv`）：自动检测 4 个面板边框（含共享同一行顶边的两个面板与实心热图）、渐变热图色条、深色填充柱的误差帽与 80 px 比例尺条，真值核对 32/32 通过；`report.json` 为 `status=success`（5 面板、0 warning、0 error），审计 `ok=True`（8 答案、8 有证据、direct 1、inferred 7、8 条全部重算、0 issues），两次运行全部输出逐字节一致；回归测试 64 项全部通过。新增 `case`/`extract`/`export` 与 diagram 实测：自造混合输入（40×30 PNG + 损坏 PNG + CSV + task.md + 含必填字段与必答 ID 的 case.json）下 `case` 输出 `status=partial`，占位结果 2 条答案全部 `undetermined` 且 `audit` 为 `ok=True`、0 error、0 warning，第二次运行保留已有 `result.json`、`case_probe.json` 逐字节一致；`export` 从 demo2 报告导出 42 行 CSV（LF，无 CR，两次运行逐字节一致）；`extract` 从自造 Flate RGB/Gray PDF 导出 2 张 PNG；`read` 对 `kind=diagram` 面板的 texts（direct）与 elements（默认 inferred）给出 `status=success`、0 warning。这些数字只用于自测，不代表官方评分。
