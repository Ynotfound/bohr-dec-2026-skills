---
name: graphics-curve
description: "科研绘图·曲线图片的数据恢复与可编辑重绘。给定一张二维折线图或竖棒柱状图的位图（PNG/JPG）与配套 meta.json，把图中曲线/竖棒恢复为数值表 data.csv（表头固定 series,x,y），把结果重绘为可编辑矢量图 figure.svg（文字为 <text>，数据为 <polyline>/<rect> 等真实矢量图元，不嵌入原始位图），并输出平台统一约定的 result.json。x 轴为线性刻度；y 轴支持线性、对数（log/log10/log2/ln）与按坐标框高度比例三种刻度；仅依赖 Python 3 标准库（有 Pillow 时自动优先使用），离线、确定性、可从任意工作目录运行；任何情况下都会写出三个产物并以退出码 0 结束，降级信息记录在 result.json 的 uncertainties 中。"
keywords: chart digitization, curve recovery, editable SVG, plot data extraction, 曲线数据恢复, 可编辑重绘
---

# 科研绘图·曲线图片的数据恢复与可编辑重绘（graphics-curve）

把一张折线图/竖棒图位图恢复为数值表（`data.csv`）并重绘成可编辑矢量图（`figure.svg`），同时给出结构化报告（`result.json`）。只做一件事：**从像素估计数据 + 用真实矢量元素重画**。仅用 Python 3 标准库（装了 Pillow 会优先用 Pillow 解码图片），不联网、不使用外部数据。

## 目录结构

- `digitize.py`（包根目录，入口；等价于 `scripts/digitize.py`）
- `scripts/digitize.py`：命令行入口（参数解析、自动发现输入/输出、异常兜底）
- `scripts/curve_core.py`：核心流水线（meta 宽松解析、刻度检测与坐标标定、颜色分割、折线与竖棒提取、SVG 渲染、往返校验）
- `scripts/imgio.py`：PNG 与基线 JPEG 解码（有 Pillow 时用 Pillow，否则纯标准库）
- `references/contract.md`：输入 meta 字段别名、三个产物的格式约定、命令行参数
- `references/algorithms.md`：算法步骤、标定优先级、误差来源与限制
- `SUBMISSION.md`：提交说明（好任务 / 好作品 / 好效果）

下文的 `<skill>` 指本文件（SKILL.md）所在目录。评测环境里它可能是 `/app/skills/...`、`/skills/...` 等任意路径，请先用 `ls` 确认，不要假设固定挂载点。`python3` 不可用时改用 `python`，两种写法等价。

## 标准工作流

**第 1 步 探查输入（10 秒）**

```bash
ls -la /input
cat /input/meta.json
```

`meta.json` 给出：`x_axis` / `y_axis`（`label`、`scale`：`linear` / `log` / `height_ratio`、`ticks` 或 `tick_labels`），以及 `series`（每项的 `name`、`color`、`type`：`line` / `bar`）。若同目录有 `case.json`，其中可能带 `case_id` 与需要写入 `result.json` 的字段清单，脚本会自动读取。图片可能是 `chart.png`、`chart.jpg` 或任意其他文件名：先看 `ls` 结果里实际有哪些位图；即使 meta.json 里写了 `image` 字段，脚本也会按它挑图。

**第 2 步 运行推荐主命令（一步产出全部三个文件）**

```bash
python3 -B "<skill>/digitize.py" --input-dir /input --out /app/output
```

这一条命令对文件名不敏感：脚本在 `--input-dir` 目录（必要时向下 2 层）里自动挑选「一张位图 + 一个 meta.json / case 文件」，把 `data.csv`、`figure.svg`、`result.json` 写进 `--out` 目录。目录名不确定时，可改为**不带任何参数**：

```bash
python3 -B "<skill>/digitize.py"
```

零参数兜底：脚本依次在 `GC_INPUT_DIR`、`/input`、`/app/input`、`/app/work`、`/data/input`、`/workspace`、`./input`、`./data`、当前目录（向下 2 层）中寻找输入；输出目录依次取 `--out`、`GC_OUTPUT_DIR`、存在时的 `/app/output`，否则 `./output`。若存在多个输入目录（例如每个用例一个子目录），对每个用例目录重复第 2 步，用 `--input-dir <用例目录> --out <输出目录>` 指定即可。

其他等价写法（按需选用，不必同时执行）：

```bash
python3 -B "<skill>/digitize.py" <图片路径> <meta.json 路径> <输出目录>
python3 -B "<skill>/digitize.py" --image <图片> --meta <meta.json> --out <输出目录>
python3 -B "<skill>/digitize.py" --input-dir /input --out /app/output --case <case.json> --quiet
```

图片与 meta 顺序写反、只传一个目录（`digitize.py /input /app/output`）、`--out` 写成 `-o` 都能识别；`--quiet` 关闭 stdout 上的摘要输出。

**第 3 步 检查产物并汇报**

```bash
ls -la <输出目录>          # 必须有 data.csv、figure.svg、result.json 三个文件
python3 -B "<skill>/digitize.py" verify <输出目录>   # 可选：打印往返校验 JSON，ok=true 时退出码 0
```

读取 `result.json` 的 `status`（`completed` / `partial` / `error`）、`axes.x/y`（`method`、`n_ticks`、`resid_px`、`tick_values`）、`series` 与 `uncertainties`，向用户简要汇报：每个系列恢复了多少个点、坐标标定方式、有哪些降级或不确定项。

## 行为保证

- **退出码恒为 0**：无论成功、降级还是输入缺失/损坏，脚本都会写出三个产物（失败时 `data.csv` 只有表头、`figure.svg` 为含错误说明的有效 SVG、`result.json` 的 `status` 为 `error`），把原因写进 `result.json`。
- **SVG 可编辑**：`figure.svg` 的坐标轴框、刻度线、刻度标签、轴名称、标题、图例均为 `<line>` / `<text>` / `<rect>`；数据在 `<g id="data">` 中，折线是带 `data-series` 属性的 `<polyline>`，竖棒是带 `data-series` 属性的 `<rect>`；图例在 `<g id="legend">`。不含 `<image>`、`data:image` 或 base64 位图。
- **诚实的 status**：正常完成时 `status` 为 `completed`；某个系列在图中没有找到像素、`verify` 往返校验不通过或数据为空时降为 `partial`；图片/meta 无法读取时为 `error`。`result.json` 保留平台约定字段（`case_id`、`status`、`axes`、`series`、`artifacts`、`verification`、`uncertainties` 等），若 meta/case 给出 `output_contract` 或必填字段清单，会一并写入 `output_contract` / `contract_required_fields` / `contract_missing_fields`。
- **诚实标注**：`data.csv` 的数值是从像素标定得到的视觉估计（误差约 1 像素对应量），`result.json` 的 `source` 为 `image`、`method` 为 `visual_estimation`，并在 `uncertainties` 中说明误差来源；不要改动或虚构数值。
- **确定性**：同一输入两次运行输出逐字节一致；不依赖网络、系统时间或随机数。

## 支持范围与限制

- 支持：二维折线图（含多系列、图例、网格、PNG/JPG、折线断续）与竖棒图（单系列或分组、正值/负值、基线在 0 或坐标框底、含浮动柱兜底）；x 轴线性；y 轴线性、对数（`log`/`log10`/`log2`/`ln`）或按坐标框高度比例（`height_ratio`）。
- 刻度标签解析：支持小数、负数（含 Unicode 负号 `−`）、科学计数法（`1e-3`、`1.5×10⁻²`、`10^3`）、上标（`10⁻³`、`10³`）、千分位逗号、百分号、`k` 后缀与 `10/100/...` 这类 log 刻度；同一轴刻度可混写。
- 颜色：`#rrggbb`、`rgb(r,g,b)`、`[r,g,b]`、颜色名以及 `C0`..`C9`/`tab10` 别名均可；缺颜色时会自动在图中发现主色并在 `uncertainties` 中说明。
- 缺少刻度与范围时会退化为按坐标框范围或像素归一化标定（`method` 记录为 `frame_range` / `fallback_normalized`），此时数值仅供相对比较。
- 不支持的图形（饼图、散点、横向条形图、3D、堆叠面积等）不在本技能范围；若误用，`result.json` 会给出警告，请以 `status` 与 `uncertainties` 为准。

更多细节见 `references/contract.md` 与 `references/algorithms.md`。
