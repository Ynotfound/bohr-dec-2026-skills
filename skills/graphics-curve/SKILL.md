---
name: graphics-curve
description: "科研绘图·曲线图片的数据恢复与可编辑重绘。当给定一张科研折线图或竖向柱状图的位图（PNG/JPG）与配套 meta.json，需要把图中的曲线或柱形恢复为可计算的数值表（data.csv），并把结果重绘为可继续编辑的矢量图（figure.svg），同时输出结构化报告（result.json）时使用。覆盖二维折线图与竖向柱状图，x 轴为线性刻度，y 轴支持线性、对数（含 log10/log2/ln）与按坐标框高度比例三种刻度；仅依赖 Python 标准库，离线可运行；自动发现输入文件与输出目录，任何情况下都会写出三个产物文件并以退出码 0 结束，降级情况记录在 result.json 的 warnings/uncertainties 中。"
keywords: chart digitization, curve recovery, editable SVG, plot data extraction, 曲线数据恢复, 可编辑重绘
---

# 科研绘图·曲线图片的数据恢复与可编辑重绘（graphics-curve）

把一张曲线图/柱状图位图恢复为数值表（`data.csv`）并重绘成可编辑的矢量图（`figure.svg`），同时给出结构化报告（`result.json`）。本技能只做一件事：**从像素估计数据 + 用真实矢量元素重画**，不依赖任何第三方库（仅 Python 3 标准库），结果确定可复现。

## 何时触发

- 输入是一张科研折线图/竖棒柱状图的截图或位图，需要把曲线/柱形数据读出来并恢复为 `data.csv`。
- 要求把位图重绘为可编辑矢量图（`figure.svg`），且不能把原始位图嵌回去。
- 评测环境通常把本技能挂载在 `/skills/weekly-skill`（即本文件所在目录），输入位于 `/input` 附近（如 `/input/chart.png`、`/input/图.png`、`/input/meta.json`、`/input/case.json`、`/input/task.md`），要求产出 `data.csv`、`figure.svg`、`result.json`。

## 目录结构

- `digitize.py`（包根目录入口，等价于 `scripts/digitize.py`）：命令行入口，默认子命令为 `pipeline`，另有 `auto`、`verify`、`inspect`、`demo`。
- `scripts/digitize.py`：命令行实现。
- `scripts/curvelib.py`：核心流水线（meta 宽松解析、坐标标定、颜色分割、折线/柱形提取、SVG 渲染、往返校验）。
- `scripts/imgio.py`：PNG 与基线 JPEG 解码器（有 Pillow 时优先用 Pillow，无则走纯标准库解码）。
- `scripts/synthviz.py`：合成图表渲染器，仅用于自造样例与自测（产物不会放进技能包）。
- `assets/demo_specs.json`：3 个虚构样例规格（对数折线、线性双折线、高度比例分组柱状图）。
- `references/contract.md`：输入输出契约、meta 字段别名、override 用法。
- `references/algorithms.md`：算法步骤、标定层级、误差与限制说明。

## 标准工作流

先定位技能目录与输入文件（不同评测环境挂载路径可能不同）：

```bash
S=/skills/weekly-skill            # 即本 SKILL.md 所在目录；若不存在请换成实际目录
ls -la /input 2>/dev/null || true # 查看真实输入文件名（图片可能是任意 png/jpg 名称）
```

1. 读取 `/input/task.md`、`/input/case.json`（若存在）、`meta.json`，确认 case_id、期望输出字段（output_contract）与图像路径。
2. 运行流水线（三种等价写法，任选其一，均从任意当前目录可运行、离线、仅标准库）：

   ```bash
   # 显式参数：<图片> <meta.json> <输出目录>
   python3 -B "$S/digitize.py" /input/chart.png /input/meta.json /app/output

   # 目录入口：图片与 meta 文件名任意，自动发现
   python3 -B "$S/digitize.py" --input-dir /input --out /app/output

   # 全自动：依次扫描 GC_INPUT_DIR、/input、/app/input、/data/input、./input、当前目录，
   # 输出写到 /app/output（不存在 /app 时为 ./output；也可用 GC_OUTPUT_DIR 指定）
   python3 -B "$S/digitize.py"
   ```

   若图像或 meta 文件名不同，按实际路径替换；`--case` 指定 case.json（默认自动尝试 meta 同目录与 `/input/case.json`），`--result` 可覆盖 result.json 路径，`--override` 可提供人工修正（见 references/contract.md）。
3. 查看输出目录（默认 `/app/output`）中的 `result.json`：
   - `status` 为 `completed` / `partial` / `error`；`partial` 表示给出了可用但降级的结果，必须读 `summary.warnings` 与 `uncertainties` 并在最终答复中说明；`error` 时三个产物仍会写出（`data.csv` 仅表头），并带 `error` 字段说明原因。
   - `verification.ok` 为 CSV 与 SVG 往返一致性校验结果，`max_px_deviation` 应远小于 1 像素。
   - `output_files` 列出应交付的文件名（`data.csv`、`figure.svg`、`result.json`）。
4. 可选：再次独立校验 `python3 -B "$S/digitize.py" verify /app/output`（返回 JSON，退出码 0 表示通过）。
5. 把 `result.json` 中 `contract_required_fields` / `contract_missing_fields` 作为交付前自检清单；若 task.md 另有额外文件要求，按 task.md 补充，但不要改动已有三个产物的字段含义。

## 输出契约

- `data.csv`：UTF-8，表头固定为 `series,x,y`；折线图按像素列给出密集采样点，柱状图每个柱一个点（x 对齐到刻度类别值，y 为柱顶对应数值）。
- `figure.svg`：真实可编辑矢量图，含 `polyline`（折线）或 `rect`（柱形）、`text` 标题与轴标签、刻度文字与图例；**绝不内嵌原始位图**（无 `<image>`、无 base64）。每个数据系列是独立 `g` 节点并带 `data-series` 属性，节点坐标与 `data.csv` 数值一一对应。
- `result.json`：保留 `case_id` 与 output_contract 要求的字段（契约中出现但未产出的字段自动补 `null` 并记录在 `contract_missing_fields`），并额外给出 `axes`（刻度值、像素位置、标定方法与残差）、`series`、`artifacts`（相对路径）、`output_files`、`verification`、`uncertainties`、`notes`、`method`。
- 退出码：**流水线无论成功、降级还是输入错误均以 0 退出**（错误记录在 `result.json` 的 `status`/`error` 中，避免评测流程因非零退出中断）；`verify` 在往返校验不通过时返回 3。

## 自测与示例

```bash
# 渲染 3 个虚构样例并端到端跑流水线，打印 ours 与 naive 基线对比表
python3 -B "$S/digitize.py" demo /tmp/gc-demo

# 检查单次输出
python3 -B "$S/digitize.py" verify /tmp/gc-demo/logline/ours
```

`demo` 会在目标目录生成每个样例的 `chart.png`、`meta.json`、`truth.json`、`ours/` 与汇总文件 `summary.json`，并把结果与朴素基线（按像素线性标定、RGB 精确匹配、不做图例/连通域过滤）对比。仓库自带单测位于 `tests/test_graphics_curve_skill.py`（31 项，全部通过）。

## 关键机制一览

- **meta 宽松解析**：中英文键名、大小写、下划线、`x_axis`/`xAxis`/`横轴`、`axes` 列表、`ticks` 为列表/字符串/复合字典、`colors` 颜色池、全局 `chart_type`、`range` 字符串、对数/自然对数/以 2 为底对数、分类刻度标签（自动映射为序数 0..n-1）等写法均可识别；见 references/contract.md。
- **标定层级**：meta 给出的 `tick_px` → 图像检测刻度线与轴值配对最小二乘 → `height_ratio`（坐标框底/顶按 0 与 1 或 100%，若给出范围则尊重范围）→ 显式 `vmin`/`vmax`（含范围字符串）→ 归一化兜底并给出警告。
- **排除式颜色分割与颜色救援**：以每个系列在图例中出现的颜色为基准，投影到背景色方向建立主掩码（容差较松的次掩码兜底）；若某系列在指定颜色下完全找不到像素，自动从图中发现替代颜色并记录警告；再按列提取折线连通域（含误差棒端帽尖峰剔除与断点插值）、按列分组提取柱形，剔除图例色块与噪点。
- **往返校验**：解析生成的 figure.svg 中的折线与柱形，映射回像素后与 data.csv 逐点比对，超差记录警告并降级为 `partial`。

## 边界与限制

- 恢复值是**视觉估计**（约 0.5–1 像素级误差），不是原始实验测量值；最终答复需明确这一点。
- 图像支持 PNG 与非渐进基线 JPEG；渐进式 JPEG、动图、损坏文件或缺失输入不会让脚本崩溃：仍写出三个产物文件并在 `result.json` 记 `status: error`，退出码 0。
- 仅支持二维折线图与竖向柱状图；x 轴仅线性刻度；平滑/阶梯插值、透明填充面积、双 y 轴、散点或饼图不在处理范围内；误差棒仅在提取时作为噪声抑制，不会单独恢复误差棒数值。
- 无刻度、无坐标框或颜色与系列无法区分时自动降级：`status` 变为 `partial`，`uncertainties` 说明原因，不编造数据。
