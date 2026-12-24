---
name: graphics-curve
description: "科研绘图·曲线图片的数据恢复与可编辑重绘。给定一张二维折线图或竖棒柱状图的位图（PNG/JPG）与配套坐标说明（meta.json，或 case.json 内嵌的 meta / 内嵌 base64 图片），把图中曲线/竖棒恢复为数值表 data.csv（表头固定 series,x,y），重绘为可编辑矢量图 figure.svg（文字为 <text>，数据为 <polyline>/<rect> 等真实矢量图元，不嵌入原始位图），并输出平台统一约定的 /app/output/result.json（含 case_id 并满足该案例 output_contract 的字段）。x 轴为线性刻度；y 轴支持线性、对数（log/log10/log2/ln）与按坐标框高度比例三种刻度；仅依赖 Python 3 标准库（有 Pillow 时自动优先使用），离线、确定性、可从任意工作目录运行；任何情况下都会写出三个产物并以退出码 0 结束，降级信息记录在 result.json 的 uncertainties 中。"
keywords: chart digitization, curve recovery, editable SVG, plot data extraction, 曲线数据恢复, 可编辑重绘
---

# 科研绘图·曲线图片的数据恢复与可编辑重绘（graphics-curve）

把一张折线图/竖棒图位图恢复为数值表（`data.csv`）并重绘成可编辑矢量图（`figure.svg`），同时给出结构化报告（`result.json`）。只做一件事：**从像素估计数据 + 用真实矢量元素重画**。仅用 Python 3 标准库（装了 Pillow 会优先用 Pillow 解码图片），不联网、不使用外部数据。

## 目录结构

- `digitize.py`（包根目录，入口；等价于 `scripts/digitize.py`）
- `scripts/digitize.py`：命令行入口（参数解析、输入/输出自动发现、base64 内嵌图片解码、异常兜底）
- `scripts/curve_core.py`：核心流水线（meta 宽松解析、刻度/刻度标签检测与坐标标定、颜色分割、折线与竖棒提取、SVG 渲染、往返校验、output_contract 字段映射）
- `scripts/imgio.py`：PNG 与基线 JPEG 解码（有 Pillow 时用 Pillow，否则纯标准库）
- `references/contract.md`：输入 meta 字段别名、三个产物的格式约定、命令行参数
- `references/algorithms.md`：算法步骤、标定优先级、误差来源与限制
- `SUBMISSION.md`：提交说明（好任务 / 好作品 / 好效果）

下文用 `$S`（或 `<skill>`）指本文件（SKILL.md）所在目录。平台通常将 Skill 挂载在 `/skills/weekly-skill`；若该路径不存在，请用 `ls /skills /app/skills` 找到含 `SKILL.md` 的目录。`python3` 不可用时改用 `python`，两种写法等价。

## 标准工作流（按顺序执行）

**第 0 步 准备工作目录与路径（10 秒）**

```bash
mkdir -p /app/work /app/output
S=/skills/weekly-skill
ls "$S/digitize.py" 2>/dev/null || S=$(dirname "$(ls -d /skills/*/SKILL.md /app/skills/*/SKILL.md 2>/dev/null | head -n 1)")
cd /app/work
```

**第 1 步 读取任务材料（`/input`）**

```bash
ls -la /input
[ -f /input/task.md ] && cat /input/task.md
[ -f /input/case.json ] && cat /input/case.json
[ -f /input/meta.json ] && cat /input/meta.json
```

要点：

- 位图是 `/input` 下任意 `.png` / `.jpg` / `.jpeg` 文件（文件名不固定，以 `ls` 为准）；输入材料以题目给出的「PNG/JPG 图片 + 配套坐标说明」为准。
- 坐标说明的常见形态：`meta.json`；或 `case.json`（内含 `meta` / `chart` / `data` 等包装字段，或同目录另有 `meta.json`）；或 `meta.json` 用 `image` 字段指明图片文件名。脚本都能识别。
- `task.md` / `case.json` 里的 `output_contract`（字段列表，或 `{字段: 说明}` 字典）定义了 `result.json` 必须包含的输出字段；记录下 `case_id` 与这些字段名，第 3 步要核对。
- 若 `/input` 下只有 `case.json` 且图片以 base64 / data-URI 内嵌在 `image` 字段中，也无需手工解码，脚本会自动解码到临时文件并在运行结束后删除。

**第 2 步 运行主命令（一步产出全部三个文件）**

优先按题目约定的显式调用方式：

```bash
python3 -B "$S/digitize.py" <图片路径> <meta.json 路径或 case.json> /app/output
```

例如：

```bash
python3 -B "$S/digitize.py" /input/chart.png /input/meta.json /app/output
```

如果 `/input` 里没有 `meta.json`（元数据在 `case.json` 里或图片内嵌），或者不想逐个猜文件名，直接用自动发现模式（效果相同）：

```bash
python3 -B "$S/digitize.py" --input-dir /input --out /app/output
```

零参数兜底（同样会输出到 `/app/output`）：

```bash
python3 -B "$S/digitize.py"
```

说明：

- 脚本在 `--input-dir`（或自动找到的输入目录）内向下最多 3 层扫描「一张位图 + 一个 meta/case JSON」；若只有位图没有脚本可读的 JSON，仍会按默认线性轴 + 自动颜色发现尽量恢复；若只有 `case.json`，会把其中内嵌的 meta 当作元数据。
- 兼容写法：图片与 meta 顺序写反、`--image <图片> --meta <meta.json> --out <目录>`、`-o <目录>`、`digitize.py /input /app/output`、`--quiet` 关闭 stdout 摘要；`--case <case.json>` 可显式指定 case 文件。
- 若 `/input` 下有多个用例子目录（每个子目录一套图 + meta），对每个子目录各运行一次：`python3 -B "$S/digitize.py" --input-dir /input/<用例目录> --out /app/output`（若平台要求分目录输出，把 `--out` 换成对应目录）。
- 运行结束会打印 `case_id`、`status`、标定方式与每个系列的点数；无论成功、降级还是输入缺失/损坏，退出码都是 0，三个产物一定存在。

**第 3 步 核对产物与 `result.json`（必须）**

```bash
ls -la /app/output
python3 -B "$S/digitize.py" verify /app/output
cat /app/output/result.json
```

确认以下各项：

1. `/app/output` 下同时存在 `data.csv`、`figure.svg`、`result.json`；`verify` 输出 JSON 中 `ok` 为 `true`（退出码 0）。
2. `result.json` 的 `case_id` 与 `/input/case.json`（或 `task.md`）中的 id 一致；`status` 为 `completed` / `partial` / `error`，且与 `uncertainties` 中的说明一致。
3. 若 `case.json` / `task.md` 给出了 `output_contract`：检查 `contract_required_fields` 是否覆盖全部要求字段、`contract_missing_fields` 是否为空。脚本已把常见字段（`case_id`、`status`、`data_csv`、`figure_svg`、`chart_type`、`title`、`series_names`、`n_points`、`axes`、`series`、`verification`、`uncertainties` 等）映射为真实值；对无法自动映射的字段会先填 `""` 并列入 `contract_missing_fields`，若缺失字段显而易见（如平台额外约定的键名），按 `task.md` 原意从已有产物补充进 `result.json`，然后用 `python3 -B "$S/digitize.py" verify /app/output` 再确认一次。
4. `data.csv` 首行必须是 `series,x,y`；`figure.svg` 中不得出现 `<image>`、`data:image` 或 base64 位图；文字的编辑性以 `<text>` 为准、数据对象以带 `data-series` 属性的 `<polyline>` / `<rect>` 为准。
5. `result.json` 的 `uncertainties` / `warnings` 如实反映降级情况。不要为了“看起来更好”去改动 `data.csv` 的数值或伪造字段。

核对完成后向用户简要汇报：`case_id`、`status`、坐标标定方式（`axes.x.method` / `axes.y.method`）、每个系列的点数与颜色、`verify` 是否通过、有哪些降级或不确定项。

## 行为保证

- **退出码恒为 0**：无论成功、降级还是输入缺失/损坏，脚本都会写出三个产物（失败时 `data.csv` 只有表头、`figure.svg` 为含错误说明的有效 SVG、`result.json` 的 `status` 为 `error`）；错误兜底时也会尽量保留 `case_id` 与 `output_contract` 字段。
- **SVG 可编辑**：`figure.svg` 的坐标轴框、刻度线、刻度标签、轴名称、标题、图例均为 `<line>` / `<text>` / `<rect>`；数据在 `<g id="data">` 中，折线是带 `data-series` 属性的 `<polyline>`，竖棒是带 `data-series` 属性的 `<rect>`；图例在 `<g id="legend">`。不含 `<image>`、`data:image` 或 base64 位图。
- **诚实的 status**：正常完成时 `status` 为 `completed`；某个系列在图中没有找到像素、`verify` 往返校验不通过或数据为空时降为 `partial`；图片 / meta 无法读取时为 `error`。
- **result.json 契约**：固定写入 `case_id`、`task`、`status`、`error`、`summary`、`axes`、`series`、`artifacts`、`verification`、`uncertainties`、`notes`、`output_files`、`files`、`method`，并按输入中的 `output_contract` 补齐所需字段（同时保留 `output_contract`、`contract_required_fields`、`contract_missing_fields` 供核对）。
- **诚实的标注**：`data.csv` 的数值是从像素标定得到的视觉估计（误差约 1 像素对应量），`result.json` 中 `series[].source` 为 `image`、`series[].method` 为 `visual_estimation`，并在 `uncertainties` 中说明误差来源；不要改动或虚构数值。
- **确定性**：同一输入两次运行输出逐字节一致；不依赖网络、系统时间或随机数；不修改输入目录。

## 支持范围与限制

- 支持：二维折线图（多系列、图例、网格、折线断续、PNG/JPG）与竖棒图（单系列或分组、正值/负值、基线在 0 或坐标框底、含浮动柱兜底）；x 轴线性；y 轴线性、对数（`log`/`log10`/`log2`/`ln`）或按坐标框高度比例（`height_ratio`）。
- 标定优先级：meta 显式像素刻度（`meta_tick_px`）→ 检测到的刻度线（`detected_ticks`）→ 刻度标签中心（`tick_label_centers`）→ 坐标框高度比例（`frame_height_ratio`）→ meta 范围映射（`frame_range`）→ 像素归一化兜底（`fallback_normalized`）；实际使用的 `method` 与残差 `resid_px` 记录在 `result.json` 的 `axes` 中。
- 刻度与标签解析：小数、负数（含 Unicode 负号 `−`）、科学计数法（`1e-3`、`1.5×10⁻²`、`10^3`）、上标（`10⁻³`、`10³`）、`$...$` 包裹的 LaTeX 风格数字与 `10^{n}` 上标写法、千分位逗号、百分号、`k` 后缀、分数（`3/4`）；`ticks` / `tick_values` 可为数值或字符串列表，也可为 `{"value": ..., "px": ...}` 形式的字典列表（给出 `px` / `pixel` 时直接用于像素标定）。
- 颜色：`#rgb` / `#rrggbb`、`rgb(...)` / `rgba(...)`（含空格与斜杠写法）、`[r,g,b]`、常见 CSS 颜色名以及 `C0`..`C9` / `tab10` 别名；缺颜色时会自动在图中发现主色并在 `uncertainties` 中说明。
- 图表类型：`series[].type` / 顶层 `chart_type` 可写 `line` / `bar`；未显式声明时按「竖棒是否触及基线」自动判断折线或竖棒，并在 `notes` 中记录。
- 缺少刻度与范围时会退化为按坐标框范围或像素归一化标定，此时数值仅供相对比较，`uncertainties` 会明确提示。
- 不支持的图形（饼图、散点、横向条形图、3D、堆叠面积等）不在本技能范围；若误用，`result.json` 会给出警告，请以 `status` 与 `uncertainties` 为准。

更多细节见 `references/contract.md` 与 `references/algorithms.md`。
