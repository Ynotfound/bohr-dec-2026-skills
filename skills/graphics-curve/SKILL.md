---
name: graphics-curve
description: 科研绘图·曲线图片的数据恢复与可编辑重绘。当输入是一张科研曲线图或竖向柱状图的位图以及配套 meta.json，需要把图中的曲线/柱形恢复为可计算的数值表，并重绘为可继续编辑的矢量图时使用本技能；覆盖二维折线图与竖向柱状图，x 轴为线性刻度，y 轴支持线性、对数与按坐标框高度比例三种刻度。内置纯 Python 标准库实现：图像解码、坐标框与刻度线检测、刻度匹配与坐标标定、按图例颜色提取曲线/柱形、输出 data.csv + 可编辑 figure.svg + result.json，并做 CSV 与 SVG 往返校验。
keywords: chart digitization, curve recovery, editable SVG, plot data extraction, 曲线数据恢复, 可编辑重绘
---

# 科研绘图·曲线图片的数据恢复与可编辑重绘（graphics-curve）

把一张曲线图/柱状图位图恢复为数值表（`data.csv`）并重绘成可编辑的矢量图（`figure.svg`），同时给出结构化报告（`result.json`）。本技能只做一件事：**从像素估计数据 + 用真实矢量元素重画**，不依赖任何第三方库，结果确定可复现。

## 何时触发

- 用户提供一张科研折线图/竖棒柱状图的截图或位图，要求“把数据读出来”“还原曲线”“转成 CSV/Excel”。
- 用户要求把位图重绘成可编辑图形（SVG/PPT 风格），且不能把原图贴回去。
- 输入目录包含 `/input/chart.png`（或 jpg）、`/input/meta.json`、`/input/case.json`、`/input/task.md`，要求产出 `/app/output/data.csv`、`/app/output/figure.svg`、`/app/output/result.json`。

## 目录结构

- `scripts/digitize.py`：命令行入口，子命令 `pipeline`（默认）、`verify`、`inspect`、`demo`。
- `scripts/curvelib.py`：核心流水线（meta 宽松解析、坐标标定、颜色分割、折线/柱形提取、SVG 渲染、往返校验）。
- `scripts/imgio.py`：PNG 与基线 JPEG 解码器（有 Pillow 时优先用 Pillow，无则走纯标准库解码）。
- `scripts/synthviz.py`：合成图表渲染器，仅用于自造样例与自测。
- `assets/demo_specs.json`：3 个虚构样例规格（对数折线、线性双折线、高度比例分组柱状图）。
- `references/contract.md`：输入输出契约、meta 字段别名、override 用法。
- `references/algorithms.md`：算法步骤、标定层级、误差与限制说明。

## 标准工作流

1. 读取 `/input/task.md`、`/input/case.json`、`/input/meta.json`，确认 case_id、期望输出字段（output_contract）与图像路径。
2. 运行流水线（默认把 `/app/output` 作为输出目录）：

   ```bash
   python /skills/graphics-curve/scripts/digitize.py /input/chart.png /input/meta.json /app/output --case /input/case.json
   ```

   若图像或 meta 文件名不同，按实际路径替换；`--result` 可覆盖 result.json 路径，`--override` 可提供人工修正（见 references/contract.md）。
3. 查看 `/app/output/result.json`：
   - `status` 为 `completed` / `partial` / `error`；`partial` 表示给出了可用但降级的结果，必须读 `summary.warnings` 与 `uncertainties` 并在最终答复中说明。
   - `verification.ok` 为 CSV 与 SVG 往返一致性校验结果，`max_px_deviation` 应远小于 1 像素。
4. 可选：再次独立校验 `python /skills/graphics-curve/scripts/digitize.py verify /app/output`（返回 JSON，退出码 0 表示通过）。
5. 把 `result.json` 中 `contract_required_fields` / `contract_missing_fields` 作为交付前自检清单；若 task.md 另有额外文件要求，按 task.md 补充，但不要改动已有三个产物的字段含义。

## 输出契约

- `data.csv`：UTF-8，表头固定为 `series,x,y`；折线图按像素列给出密集采样点，柱状图每个柱一个点（x 对齐到刻度类别值，y 为柱顶对应数值）。
- `figure.svg`：真实可编辑矢量图，含 `polyline`（折线）或 `rect`（柱形）、`text` 标题与轴标签；**绝不内嵌原始位图**（无 `<image>`、无 base64）。每个数据系列是独立 `g` 节点并带 `data-series` 属性。
- `result.json`：保留 `case_id` 与 output_contract 要求的字段，并额外给出 `axes`（刻度值、像素位置、标定方法与残差）、`series`、`artifacts`（相对路径）、`verification`、`uncertainties`、`notes`、`method`。
- 退出码：0 成功（含降级的 partial）；1 分析异常；2 输入错误（图像无法解码或 meta 非法，此时也会写出带 `status: error` 的 result.json 与仅表头的 data.csv）；3 校验失败。

## 自测与示例

```bash
# 渲染 3 个虚构样例并端到端跑流水线，打印 ours 与 naive 基线对比表
python /skills/graphics-curve/scripts/digitize.py demo /tmp/gc-demo

# 检查单次输出
python /skills/graphics-curve/scripts/digitize.py verify /tmp/gc-demo/logline/ours
```

`demo` 会在目标目录生成每个样例的 `chart.png`、`meta.json`、`truth.json`、`ours/` 与汇总文件 `summary.json`，并把结果与朴素基线（按像素线性标定、RGB 精确匹配、不做图例/连通域过滤）对比。仓库自带单测位于 `tests/test_graphics_curve_skill.py`（23 项，全部通过）。

## 关键机制一览

- **meta 宽松解析**：中英文键名、大小写、下划线、`x_axis`/`xAxis`/`横轴`、`ticks` 为列表/字典/像素-数值混合等写法均可识别；见 references/contract.md。
- **标定层级**：meta 给出的 `tick_px` → 图像检测刻度线与轴值配对最小二乘 → `height_ratio`（坐标框底=0、顶=1 或 100%）→ 显式 `vmin`/`vmax` → 归一化兜底并给出警告。
- **排除式颜色分割**：以每个系列在图例中出现的颜色为基准，投影到背景色方向建立主掩码（容差较松的次掩码兜底），再按列提取折线连通域、按列分组提取柱形，剔除图例色块与噪点并补洞。
- **往返校验**：解析生成的 figure.svg 中的折线与柱形，映射回像素后与 data.csv 逐点比对，超差即判失败。

## 边界与限制

- 恢复值是**视觉估计**（约 0.5–1 像素级误差），不是原始实验测量值；最终答复需明确这一点。
- 图像支持 PNG 与非渐进基线 JPEG；渐进式 JPEG、动图、损坏文件会抛出明确的 `ImageError` 并返回退出码 2。
- 仅支持二维折线图与竖向柱状图；x 轴仅线性刻度；平滑/阶梯插值、透明填充面积、误差棒、双 y 轴、散点或饼图不在处理范围内。
- 无刻度、无坐标框或颜色与系列无法区分时自动降级：`status` 变为 `partial`，`uncertainties` 说明原因，不编造数据。
