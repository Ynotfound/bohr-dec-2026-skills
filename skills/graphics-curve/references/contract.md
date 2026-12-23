# 输入输出契约（references/contract.md）

本文档定义 `graphics-curve` 技能读取的输入、可接受的 meta 写法、人工修正文件（override）以及三个产物文件的字段。运行时目录按评测约定：技能通常挂载在 `/skills/weekly-skill/`（以本 SKILL.md 所在目录为准），入口为包根目录 `digitize.py`（等价于 `scripts/digitize.py`），输入常见于 `/input/`，输出默认为 `/app/output/`（不存在 `/app` 时为 `./output`，可用 `--out` 或 `GC_OUTPUT_DIR` 覆盖）。全部参数均为位置无关的相对路径，可迁移到任意目录。

## 1. 输入

| 路径 | 必需 | 说明 |
| --- | --- | --- |
| 图像（PNG / 基线 JPEG） | 是 | 传给 `digitize.py` 的第一个参数；含背景、坐标轴、刻度、图例、图内标题与数据元素 |
| `meta.json` | 是 | 传给第二个参数；描述 case、坐标轴、系列（名称/颜色/类型）等 |
| `case.json` | 否 | 通过 `--case` 传入；读取 `case_id` 与 `output_contract`（必需字段列表） |
| `override.json` | 否 | 通过 `--override` 传入；人工指定的坐标框/刻度，优先级最高 |
| `task.md` | 否 | 用于最终答复要求的人工阅读材料，脚本不解析 |

自动发现：不传图片/meta 时，脚本依次扫描 `--input-dir`、环境变量 `GC_INPUT_DIR`、`/input`、`/app/input`、`/data/input`、`./input`、当前目录（深度 2），返回第一个同时找到图片与 meta 的目录中的结果；图片按文件名关键词打分（`chart/curve/figure/plot/graph/input/image/data` 优先，`meta/truth/case/spec/result/...` 降权），meta 优先 `meta.json` 且内容含 axis/series/tick/刻度/系列/横轴/纵轴/坐标等键。`--case` 省略时自动尝试 meta 同目录的 `case.json` 与 `/input/case.json`。

## 2. meta.json 宽松解析规则

键名归一化：转小写、去掉空格/下划线/连字符/括号与常见标点后比较。查找按“容器 → 全局”的顺序递归进行。

### 2.1 坐标轴

- 轴容器别名：`x_axis` / `xAxis` / `x` / `横轴` / `x轴`；`y_axis` / `yAxis` / `y` / `纵轴` / `y轴`。也支持 `axes` / `axis_list` 列表（按元素 `axis`/`name`/`id`/`which`/`position`/`direction` 中的 `x`/`y`/`横`/`纵` 匹配），或 `axes` 为 `{"x": {...}, "y": {...}}` 字典。
- 轴内数值与刻度：
  - `ticks` / `tick_values` / `tickValues` / `刻度` / `刻度值`：可为 `[值, ...]`；逗号/空格/分号分隔的字符串（如 `"0, 1, 2"`）；`[{"px":..,"value":..}, ...]`；或复合字典 `{"values":[...], "labels":[...], "px":[...]}`。
  - `tick_px` / `tickPx` / `tick_positions` / `px` / `刻度像素`：与刻度等长的像素坐标列表。
  - `tick_labels` / `tickLabels` / `labels` / `刻度标签`：与刻度等长的文字列表；可与 `ticks` 分开给出，也可合并在刻度字典中。
  - 分类刻度：若只给出标签（或标签不能全部转成数字），自动映射为序数 `0..n-1`，并在 `notes` 中注明 `categorical labels mapped to ordinal 0..n-1`。
  - `range` / `limits` / `lim` / `min_max` / `domain` / `extent` / `bounds` / `范围`：`[min, max]`、`{"min":..,"max":..}` 或字符串 `"0 to 100"` / `"0-100"` / `"0, 100"`；也可分别用 `min` / `max` / `vmin` / `vmax`。
- 轴类型：`scale` / `type` / `scale_type` / `kind` / `axis_type` / `transform` / `log_scale` / `刻度类型` / `类型`；取值别名：
  - 线性：`linear` / `lin` / `normal` / `regular` / `线性` / `普通` / `数值`（注意 `normal` 归为线性而非高度比例）。
  - 对数：`log` / `log10` / `logarithmic` / `semilog` / `对数`；`log2`（以 2 为底）；`ln` / `natural log` / `自然对数`（以 e 为底）。
  - 高度比例：`height_ratio` / `heightratio` / `relative_height` / `ratio` / `percent` / `percentage` / `height` / `relative` / `高度比例` / `按坐标框高度比例` / `比例` / `相对高度`。若给出 `percent: true`、`percentage` 或标签/单位含 `%`，则满量程为 100，否则为 1；若同时给出 `range`，则以范围为准（底框对应最小值、顶框对应最大值）。
- 若未声明类型但刻度值呈等比（最小值为正、相邻比值近似恒定），自动判为对数刻度。

### 2.2 系列

- 系列容器别名：`series` / `series_list` / `lines` / `curves` / `bars` / `系列` / `数据系列` / `seriesInfo`。
- 每个系列：
  - 名称：`name` / `label` / `series_name` / `名称` / `名字` / `系列`。
  - 颜色：`color` / `colour` / `hex` / `stroke` / `line_color` / `bar_color` / `颜色`；支持 `#rgb`、`#rrggbb`、`rgb(r,g,b)`、`[r,g,b]` 及常见英文色名。
  - 类型：`type` / `kind` / `chart_type` / `plot_type` / `类型` / `图形类型`：`line`/`curve`/`折线`/`曲线` 或 `bar`/`column`/`bars`/`柱状`/`柱形`/`竖棒`；缺省时采用顶层全局 `chart_type` / `plot_type` / `graph_type` / `图表类型` 作为默认类型，再缺省为 `line`。
- 颜色池：顶层 `colors` / `palette` / `series_colors` / `line_colors` / `curve_colors` / `系列颜色` 为列表时按系列顺序补全缺失颜色，为 `{"系列名": 颜色}` 字典时按名称补全。

### 2.3 其他

- `case_id` / `caseId` / `id` / `编号` / `案例编号`：缺省时用 `--case` 文件中的 `case_id`，再缺省为主文件名。
- `title` / `chart_title` / `标题` / `图名`：图中标题文字。
- `plot_box` / `plotbox` / `axes_box` / `坐标框`：`[left, top, right, bottom]` 像素坐标，可在 meta 或 override 中给出。
- `labels` 的解析遵循“能转数字的尽量转数字，转不了保留字符串”的规则，例如 `"100%"` → 100。

## 3. override.json

override 是一份与 meta 同构的片段，合并进解析后的 meta 并整体优先。常用字段：

```json
{
  "plot_box": [78, 48, 570, 362],
  "x": {"ticks": [0, 4, 8, 12], "tick_px": [78, 242, 406, 570], "tick_labels": ["0", "4", "8", "12"]},
  "y": {"scale": "linear", "ticks": [0, 20, 40, 60, 80, 100], "tick_px": [362, 299.2, 236.4, 173.6, 110.8, 48]},
  "title": "示例",
  "series": [{"name": "A", "color": "#1f77b4", "type": "line"}]
}
```

注意：y 轴像素坐标通常自上而下递增而数值递减（`tick_px` 与刻度值按同一顺序配对即可）；只给 `ticks` 时脚本会在图像中检测刻度线并与刻度值做最优子集匹配。

## 4. 输出文件

### 4.1 data.csv

- 编码 UTF-8（无 BOM），换行 LF，表头固定 `series,x,y`。
- 折线：每像素列至多一个点，x 按列递增；y 由标定函数反算，`%.6g` 格式输出。
- 柱状图：每个柱一个点，x 取对齐后的刻度类别值，y 取柱顶位置反算值。
- 异常输入（图像损坏或 meta 非法）时仍写出仅含表头的 `data.csv`。

### 4.2 figure.svg

- 由 `xml.etree.ElementTree` 生成，UTF-8，含 XML 声明。
- 必须包含的可编辑元素：`rect.background`、`g.axes`（坐标框与轴标签）、`g.x-ticks` / `g.y-ticks`（刻度线与 `text.tick-label`）、`text.chart-title`、`text.axis-label.x-axis-label`、`text.axis-label.y-axis-label`、每个数据系列一个 `g.data-series`（内含 `polyline.data-line` 或 `rect.data-bar`）、`g.legend`。
- 每个 `g.data-series` 带 `data-series="名称"`、`data-kind="line|bar"`、`data-index` 属性；`polyline` 的 `points` 与 `rect` 的 x/y/width/height 均为真实矢量坐标，可被 SVG 编辑器直接修改。
- 内嵌 `<metadata id="curve-metadata">` JSON：记录像素尺寸、坐标框、标定参数、刻度与每系列点数，供 `verify` 往返校验。
- 禁止出现 `<image>` 元素与任何 base64 位图数据。

### 4.3 result.json

| 字段 | 说明 |
| --- | --- |
| `case_id` | 来自 case.json 或 meta 或文件名；必填 |
| `status` | `completed`（全流程正常）/ `partial`（有警告或未提取到任何数据）/ `error`（输入或分析失败） |
| `summary` | 图像宽高、系列数、总点数、`warnings` 列表、`overall` 等 |
| `axes.x` / `axes.y` | `transform`（linear/log/log2/ln）、`method`（见算法文档）、`resid_px`、`n_ticks`、`tick_values`、`scale` |
| `series` | 每系列 `name`、`kind`、`color`、`n_points`、`x_range`、`y_range` |
| `artifacts` | `data_csv`、`figure_svg`、`result_json` 相对文件名 |
| `verification` | `ok`、`issues`、`counts`、`max_px_deviation` |
| `uncertainties` | 需要向用户披露的不确定性（标定降级、无刻度等） |
| `notes` | 运行时观察到的情况，如“丢弃图例干扰色块 N 个” |
| `method` | 流水线步骤摘要与版本标识 |
| `contract_required_fields` / `contract_missing_fields` | output_contract 自检结果；缺失字段若为合法标识符会自动补 `null` 并记录在 `contract_missing_fields` 中 |
| `output_files` | 应交付文件名列表 `["data.csv", "figure.svg", "result.json"]` |
| `error` | 仅 `error` 状态：`input error: ...` 或 `analysis failed: ...` |

## 5. 退出码与降级

流水线（显式三参数、`--input-dir`/`--out`、`auto`、无参数全自动）**无论成功、降级还是输入错误均返回退出码 0**，避免评测流程因非零退出中断；错误与降级信息写入 `result.json` 的 `status`（`completed` / `partial` / `error`）、`error`、`summary.warnings` 与 `uncertainties`。任何情况下都会写出三个产物：`data.csv`（异常时仅表头）、`figure.svg`（异常时为含 `text.error-message` 的占位图）、`result.json`。`verify` 子命令在往返校验不通过时返回 3，参数用法错误返回 2；CLI 最外层还有兜底：即使出现未预期异常也返回 0。

## 6. verify 子命令

`python digitize.py verify <out_dir>`（包根目录 `digitize.py` 与 `scripts/digitize.py` 等价）读取 `<out_dir>` 下的 data.csv、figure.svg、result.json：

- CSV 表头必须为 `series,x,y` 且每行可解析为数值；
- SVG 必须包含 `curve-metadata` 且不含 `<image>` / base64；
- 用元数据中的标定参数把 CSV 点映射回像素，并与 SVG 中对应系列元素逐点比对，偏差超过 0.1 像素记为 issue；
- 输出 JSON：`ok`、`issues`、`counts`、`max_px_deviation`；全部通过退出码 0，否则 3。
