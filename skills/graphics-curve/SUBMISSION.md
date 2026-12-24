# graphics-curve 提交说明

## 好任务

**任务对象**：二维折线图 / 竖棒柱状图的位图（PNG/JPG）→ 可辨认的数值表 + 可编辑矢量重绘。

**适用对象与场景**：历史科研资料只剩曲线图片、原始数据表与作图工程已经丢失时，需要重新调整坐标轴、配色或字体。本 Skill 从图片像素估读数据并重绘成可编辑 SVG，面向题目声明的「二维折线图或竖棒图」范围。

**典型输入**：
- 位图：`/input` 下的 PNG 或 JPG（线性 / 对数 / 按坐标框高度比例纵轴的折线图，或单系列 / 分组、含正负值的竖棒图）；
- 配套坐标说明：`meta.json`（轴名称、刻度、轴类型、系列名称 / 颜色 / 图表类型）；或 `case.json`（可内嵌 meta、可内嵌 base64 图片，并给出 `case_id` 与 `output_contract`）。

**期望产出**（写入 `/app/output`）：
- `data.csv`：表头固定 `series,x,y`，每行一个视觉估读点或竖棒值；
- `figure.svg`：文字为 `<text>`、数据对象为带 `data-series` 的 `<polyline>` / `<rect>`，不嵌入任何位图；
- `result.json`：平台统一约定字段（`case_id`、`status`、`axes`、`series`、`artifacts`、`verification`、`uncertainties` 等），并满足该案例 `output_contract` 要求的输出字段。

**明确不处理**：饼图、散点图、横向条形图、3D 图、堆叠面积图、自然照片 / 概念插画 / 复杂工程图纸的矢量化；也不承诺找回实验原始记录——恢复结果只是对图片的视觉估读，误差与降级情况都会如实写入 `result.json`。

**为什么值得做**：把「只能看」的位图变回「可改」的数据表与图稿，是科研资料整理中的高频刚需；明确边界、如实标注不确定性，比给出看似精确却无依据的数字更有价值。

## 好作品

**包内分工**：
- `SKILL.md`：入口与工作流（定位挂载目录 → 读取 `/input` 任务材料 → 运行主命令 → `verify` 并核对 `result.json` 契约 → 汇报）；含行为保证与支持范围。
- `digitize.py`（包根目录薄入口）与 `scripts/digitize.py`：命令行入口、参数解析、输入 / 输出自动发现、base64 内嵌图片解码、异常兜底。支持 `digitize.py <图片> <meta.json> <输出目录>`、零参数、`--input-dir` / `--out` / `--image` / `--meta` / `--case` / `--result` / `--quiet`、`verify`、`--help`；向下最多 3 层扫描 `/input` 等目录；meta 可来自 `meta.json`、`case.json` 或内嵌在包装字段中。
- `scripts/curve_core.py`：核心流水线。meta 宽松解析（多层包装合并、字段别名、LaTeX 风格与上标数字、CSS 颜色名与多种颜色写法）；坐标框与刻度检测；标定优先级 `meta_tick_px` → `detected_ticks` → `tick_label_centers` → `frame_height_ratio` → `frame_range` → `fallback_normalized`；互斥颜色分割 + 连通域过滤（剔除图例 / 标注色块）+ 逐列折线提取 + 竖棒提取（负值、浮动柱兜底、类别对齐）；未声明类型时按是否触及基线自动判定折线 / 竖棒；SVG 渲染；往返校验；`output_contract` 字段映射。
- `scripts/imgio.py`：纯标准库 PNG（1/2/4/8/16 位、灰度 / RGB / 调色板 / 带 alpha、非隔行）与基线 JPEG（SOF0/SOF1，灰度 / YCbCr，4:4:4 / 4:2:2 / 4:2:0）解码；有 Pillow 时优先用 Pillow。
- `references/contract.md`、`references/algorithms.md`：字段约定、命令行、算法与限制的详细说明；本文件为提交说明。

**主要判断规则**：
- 选图：meta 的 `image` 提示 > 首选命名（chart / figure / plot 等）> 目录首图；同目录另有 `case.json` 时自动关联以获取 `case_id` 与契约。
- 标定：优先使用 meta 给出的显式像素刻度；否则检测刻度线（先向外、后向内），再退到刻度标签中心；仍不足时按 y 轴类型退到坐标框高度比例、meta 范围映射或像素归一化。实际 `method` 与残差 `resid_px` 写入 `result.json` 的 `axes`，降级写入 `warnings` / `uncertainties`。
- 系列：按 meta 颜色建立互斥掩膜；未命中像素时先放宽容差，仍为空则自动发现图中主色并在 `warnings` 记录换色。
- 折线 / 竖棒：显式 `type` / `chart_type` 优先；未声明时，若一列中触及基线的竖棒列占比达到 50% 则判为竖棒，并在 `notes` 记录。
- 契约：`output_contract` 支持字段列表、`{字段: 说明}` 字典与嵌套字段描述；已知字段（`case_id`、`status`、`data_csv`、`figure_svg`、`chart_type`、`title`、`series_names`、`n_points`、`axes`、`series`、`verification`、`uncertainties` 等）映射为真实值，无法映射的字段填 `""` 并列入 `contract_missing_fields`，同时保留 `contract_required_fields` 与 `output_contract` 供核对。
- 失败兜底：退出码恒为 0，三个产物必写（错误说明 SVG、仅表头 CSV、`status=error` 的 result），并尽量保留 `case_id` 与契约字段。

**调用与复用**（任意 cwd 均可，仅用 Python 3 标准库，离线、确定性、兼容 Python 3.8+ 语法）：

```bash
S=/skills/weekly-skill
python3 -B "$S/digitize.py" /input/chart.png /input/meta.json /app/output
python3 -B "$S/digitize.py" --input-dir /input --out /app/output
python3 -B "$S/digitize.py" verify /app/output
```

换新案例时只需替换输入目录与输出目录；同一输入两次运行产物逐字节一致；不修改输入目录、不联网、不依赖系统时间或随机数。

## 好效果

以下均为**自造合成样例**上的实测结果（`tests/test_graphics_curve_skill.py`，仅用 Python 标准库，无第三方依赖、无网络）。**自造样例，不代表官方评分。**

**验证方式与规模**：在仓库根目录运行 `python -B -X utf8 -m unittest discover -s tests -p "test_graphics_curve_skill.py"`。本次提交实测 29 项测试全部通过（约 31 秒）。合成图由测试文件内置的纯标准库 PNG 写入器与 5x7 点阵字模绘制，包括：640x420 线性双系列折线图、含网格线变体、640x420 对数纵轴（含次刻度）双系列折线图、800x500 分组竖棒图（图例压在柱列区域）、640x420 含正负值的竖棒图。

**已实测通过的内容**：
- 线性与对数折线端到端：`axes.x.method` / `axes.y.method` 均为 `detected_ticks`，x/y 刻度值与 meta 一致；测试断言各系列逐点覆盖率 ≥ 0.95、归一化最大误差 < 0.02 全部通过。
- 竖棒：分组柱、正值柱、负值柱与仅给坐标框高度比例的柱图均通过；每个系列 5 根或 4 根柱全部检出，归一化最大误差 < 0.02；SVG 中带 `data-series` 的 `<rect>` 数量与 CSV 行数一一对应。
- SVG 可编辑性：`verify` 返回 `ok=true`；SVG 含标题、轴名称、刻度标签与图例的 `<text>`，折线为 `<polyline>`、竖棒为 `<rect>`，无 `<image>`、`data:image` 或 base64；`viewBox` 与原图尺寸一致。
- 入口与契约：根入口与 `scripts/digitize.py` 等价；三位置参数、参数顺序写反、零参数自动发现、`--input-dir` 与目录位置参数、`--image/--meta/--out`、`verify`、`--help` 均有测试；`output_contract` 的列表写法与「字段→说明」字典写法均有测试，已知字段映射为真实值、未知字段列入 `contract_missing_fields`；仅 `case.json`（meta 内嵌）与 `case.json` 内嵌 base64 图片两种输入形态均有端到端测试；图片缺失、损坏 PNG、非法 JSON meta 三类错误路径均退出 0、写出三产物并保留 `case_id`。
- 解析与边界：数字与刻度解析（上标、科学计数法、千分位、百分位、分数、k 后缀、`$...$` LaTeX 风格数字）、刻度字典带像素位置、CSS 颜色名、`rgb()` / `rgba()` 空格与斜杠写法、`#rgb`、meta 嵌套包装与字段别名、log 轴非正刻度过滤、未声明类型自动判定竖棒均有测试。
- 纯标准库解码路径：设置 `GC_NO_PIL=1` 时强制走内置解码器；已用测试验证内置 PNG 解码器（线性折线）与内置基线 JPEG 解码器（Pillow 仅在测试中用于生成 JPEG 样本，缺失时该项自动跳过）在端到端流程中同样达到覆盖率 ≥ 0.95、归一化最大误差 < 0.02。
- 确定性与差异：同一输入两次运行三个产物逐字节一致；两种不同图表输出的 CSV 与 SVG 明显不同，系列名互不串入。

**仍会失败或有限制的情况**：
- 纯标准库解码只覆盖 PNG（非隔行、1/2/4/8/16 位、灰度 / RGB / 调色板 / 带 alpha）与基线 JPEG（SOF0/SOF1，灰度或 YCbCr，4:4:4 / 4:2:2 / 4:2:0）；隔行 PNG、渐进式 JPEG、CMYK 等会触发错误兜底，除非环境中有 Pillow；WebP / GIF / TIFF 仅在 Pillow 可用时可用。
- 高度重叠、半透明叠加或颜色非常接近的多系列可能被掩膜合并或漏检；meta 颜色与图中实际颜色偏差过大时可能触发自动发现并换色（会写入 `warnings`）。
- 无坐标框、无刻度线且刻度标签被裁切的图只能退化到范围映射或像素归一化标定，此时数值仅可作相对比较。
- 分类轴（竖棒图）的 `data.csv` 中 x 记录类别序号（0..n-1）而非类别文字；类别名保留在 SVG 刻度标签与 `axes.*.labels`。
- 未公开的官方评测输入无法预先验证；本 Skill 通过宽松字段解析、多级标定回退、明确降级说明与契约字段映射来覆盖同题范围内的变化，但不保证在所有隐藏案例上达到与合成样例相同的精度（自造样例，不代表官方评分）。
- 所有数值均为图片视觉估读，约 1 像素对应量的读数误差不可避免，不等同于原始实验记录。
