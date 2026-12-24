# graphics-curve 输入输出契约

## 1. 命令行

```
python3 -B <skill>/digitize.py --input-dir <输入目录> --out <输出目录>      # 推荐主命令
python3 -B <skill>/digitize.py                                             # 零参数自动发现
python3 -B <skill>/digitize.py <image> <meta.json> <output_dir>
python3 -B <skill>/digitize.py --image <图片> --meta <meta.json> --out <输出目录>
python3 -B <skill>/digitize.py verify <output_dir>
python3 -B <skill>/digitize.py -h
```

- 位置参数顺序可以写成 `<image> <meta.json> <out>`；若把 meta 与图片写反、只传一个输入目录（`digitize.py /input /app/output`）或只传一个不存在的输出目录名（`digitize.py out`）也能识别。`--image/--img/--chart` 与 `--meta/--meta-file` 可显式指定文件（支持 `--image=...` 写法）。
- `--out/-o/--output` 指定输出目录；`--input-dir` 指定输入目录（或某个图片/meta 文件）；`--case` 指定 `case.json`；`--result` 指定 `result.json` 的路径（默认 `<out>/result.json`）；`--quiet` 关闭 stdout 摘要。
- 输入自动发现（不带位置参数时）：候选输入目录依次为 `--input-dir`、环境变量 `GC_INPUT_DIR`、`/input`、`/app/input`、`/app/work/input`、`/app/work`、`/app/data`、`/data/input`、`/data`、`/workspace/input`、`/workspace`、`/mnt/data`、`/tmp/input`、`./input`、`./data`、当前目录（向下最多 3 层，跳过隐藏目录与输出目录）。每个目录里优先选 `meta.json`（或文件名含 meta 的 JSON）；否则选包含图表字段（`series`/`axes`/`x_axis`/`y_axis` 等）的 JSON；再否则回退到 `case.json`/`task.json`/`request.json`（可内嵌 meta）。图片优先取 meta/case 中 `image`/`image_file`/`image_path`/`chart`/`src` 等字段指名的文件，其次取文件名以 `chart`/`figure`/`plot`/`curve`/`graph`/`input`/`image`/`case`/`sample` 等开头的位图，否则取第一张位图；若 meta 与图片不在同一目录（meta 在别处或图片在子目录），按 meta 中记录的文件名/相对路径寻找。找不到任何位图时，会尝试从 meta/case JSON 的 base64 / data-URI 内嵌图片字段（如 `image.base64`、`image_data`、`data:image/...`）解码到临时文件（用完即删）。若某目录只有位图而没有任何 JSON，仍以空 meta 进入流水线（默认线性轴 + 自动颜色发现 + 归一化兜底）。输出目录依次取 `--out`、环境变量 `GC_OUTPUT_DIR`、存在时的 `/app/output`、`./output`。
- 环境变量：`GC_INPUT_DIR` / `GC_OUTPUT_DIR` 指定默认输入/输出目录；`GC_NO_PIL=1` 强制跳过 Pillow、使用内置 PNG / 基线 JPEG 解码器（调试与无 Pillow 环境验证用）。
- 流水线退出码恒为 0（成功、降级、输入错误都一样，错误写入 `result.json`）；`verify` 通过时退出码 0，不通过时 3。

## 2. 输入

### 2.1 图片
PNG 或 JPEG（亦支持 BMP/GIF/TIFF 等 Pillow 可读格式）。有 Pillow 时用 Pillow 解码，否则走 `scripts/imgio.py` 的纯标准库 PNG / 基线 JPEG 解码器。

### 2.2 meta.json（字段别名宽松）

顶层可以为 `{...}`，也可以把这些字段包在 `meta` / `task` / `input` / `config` / `metadata` / `chart` 之一里。

| 逻辑字段 | 可接受的键名（规范化后，忽略大小写、下划线、连字符） |
| --- | --- |
| 标题 | `title`, `chart_title`, `chart_name`, `标题` |
| x 轴对象 | `x_axis`, `x_axes`, `x`, `axis_x`, `横轴`, `x轴`, `x坐标轴`（y 轴同理：`y_axis`, `y`, `纵轴`…；也可用扁平键 `x_label`、`x_scale`、`x_ticks`、`y_ticks` 等） |
| 轴名称 | `label`, `name`, `title`, `axis_label`, `axis_name`, `label_text`, `text`, `名称`, `轴名称` |
| 刻度类型 | `scale`, `axis_type`, `scale_type`, `type`, `kind`, `mode`, `类型`, `刻度类型`；取值 `linear`、`log`/`log10`、`log2`、`ln`、`height_ratio`（含 `ratio`/`percent`/`fraction`/`relative`/`normalized`/`box_ratio`/`height_ratio`/`比例`/`归一化`/`相对高度` 等写法） |
| 刻度值 | `tick_values`, `tick_vals`, `values`, `ticks`, `tick_numbers`, `tick_list`, `tick_array`, `刻度值`；数字或数字字符串，支持小数、负数与 Unicode 负号 `−`、科学计数法（`1e-3`、`1.5×10⁻²`、`10^3`）、上标（`10⁻³`、`10³`）、千分位逗号、百分号、分数、`k` 后缀与 `$...$` LaTeX 风格写法；也接受「标签→数值」字典与 `{"value": ..., "px": ...}` 字典列表（给出 `px`/`pixel` 等键时同时作为显式刻度像素位置）；log 轴中非正刻度会被忽略；无法解析为数字的字符串按序数 0,1,2… 处理（分类轴） |
| 刻度标签 | `tick_labels`, `labels`, `tick_text`, `tick_names`, `刻度标签`；可写在轴对象内，或与 `ticks` 一同写在 `ticks` 列表里（如 `["A","B","C"]` 或 `[{"value":0,"label":"A"}, ...]`） |
| 刻度像素位置（可选） | `tick_px`, `ticks_px`, `tick_positions_px`, `tick_pixels`, `tick_positions`, `pixel_ticks`, `px_ticks`, `tick_pixel`, `tick_pix`, `位置像素`；也可写在刻度字典列表的元素里（`px`, `pixel`, `tick_px`, `position_px`, `pix`, `tick_pos`, `pixel_pos`, `coord` 等） |
| 轴范围（可选） | `range`, `lim`, `limits`, `bounds`, `minmax`, `范围`（`[vmin, vmax]`）；或 `vmin`/`min` 与 `vmax`/`max` |
| 百分比/系数（可选） | `percent`, `percentage`；`factor`, `scale_factor`, `multiplier`（`height_ratio` 时框顶对应的数值） |
| 系列 | `series`, `series_list`, `datasets`, `lines`, `bars`, `curves`, `groups`, `系列`；列表元素含 `name`/`label`、`color`（`#rrggbb`、`rgb(...)`、`[r,g,b]`、`{"hex"|"value"|"rgb": ...}`、英文色名或 `C0`..`C9`/`tab10:x` 色名）、`type`（`line`/`curve`/`折线` 或 `bar`/`column`/`柱`/`竖棒`）；字典形式 `{"Control": "#1f77b4", ...}` 亦可；列表键名还接受 `series_list`/`data_series`/`datasets`/`datalist`/`plot_series`/`数据系列` 等；若只给单个系列字典（含 `name`/`color`/`type` 之一），自动包成单元素列表；完全没有系列字段时，按 meta 顶层的 `name`/`color`/`kind` 生成一个系列 |
| 全局颜色表（可选） | `colors`, `series_colors`, `palette` |
| 图例位置（可选） | `legend_loc`, `legend_position`, `legend`（左上/右上/左下/右下/中右/中左/center 及英文写法） |
| 图表类型（可选） | `chart_type`, `plot_type`, `graph_type`, `figure_type`, `图表类型` |
| case_id | `case_id`, `case`, `id`, `task_id`, `sample_id`（也会从 `case.json` 读取） |

绘图区矩形（可选）：`plot_box` / `plot_area` / `frame`，可以是 `{"left":..,"top":..,"right":..,"bottom":..}`、`[left, top, right, bottom]` 或 `{"xmin":..,"xmax":..,"ymin":..,"ymax":..}`；取值都 ≤1 时按图像宽高比例解释。

### 2.3 case.json（可选，也可充当 meta 来源）
若输入目录存在 `case.json`（或含 `case_id`/`output_contract` 等键的 `task.json`/`request.json`），脚本会自动关联它：
- 作为 `case` 提供 `case_id` 与输出契约；同目录还有 `meta.json` 时，图表元数据以 `meta.json` 为准，`case.json` 仅补充缺失键；没有 `meta.json` 时直接把 `case.json`（含内嵌的 `meta`/`chart`/`data`/`spec` 等包装字段，最多 3 层合并）当作 meta 解析。
- 若 `case.json` 的 `image` 字段为 base64 / data-URI（可为 `image.base64`、`image_data`、`image_uri` 或以 `data:image` 开头的字符串），或给出相对/绝对图片路径，脚本会自动定位或解码图片。
- 输出契约 `output_contract` / `contract` / `result_contract` / `output_spec` 支持三种写法：字符串字段列表、`{字段: 说明}` 字典（键视为必填字段）、或嵌套字典（`fields`/`required`/`required_fields`/`keys`/`columns` 子列表，或形如 `{"result_json": {"case_id": ..., "series": ...}}` 的嵌套字段命名）；也接受列表键 `contract_required_fields` / `required_fields` / `required_output_fields` / `required` / `required_keys` / `output_fields` / `result_fields` / `expected_fields`。
- 契约字段中形如 `*.csv`/`*.svg`/`*.json`/`*.png` 的条目视为文件名，不计入字段清单。
- 已知字段（`case_id`、`task`、`status`、`error`、`summary`、`axes`、`series`、`artifacts`、`verification`、`uncertainties`、`notes`、`output_files`/`files`/`outputs`、`method`、`data_csv`/`csv`、`figure_svg`/`svg`、`result_json`、`chart_type`、`kind` 等别名、`title`、`n_series`/`series_count`、`n_points`/`point_count`/`row_count`、`image_size`/`width`/`height`、`series_names`/`legend`、`colors`、`kinds`、`x_axis`/`y_axis`、`x_ticks`/`y_ticks`、`x_scale`/`y_scale`、`tick_labels`、`x_range`/`y_range`、`ok`/`issues`/`warnings`、`rows`/`data`/`points` 等）映射为真实值；无法映射的字段填 `""` 并列入 `contract_missing_fields`，同时写入 `contract_required_fields` 与 `output_contract` 供核对。`case_id` 还会从 `case`/`meta` 的 `case_id`/`sample_id`/`task_id`、嵌套的 `case.id` 等位置查找。

## 3. 输出（三个文件，始终都会写出）

### 3.1 data.csv
- 表头固定为 `series,x,y`。
- 每行一个点：`series` 为 meta 中的系列名（逗号、换行替换为空格）；`x`、`y` 为恢复出的数值。
- 折线图：沿 x 方向逐像素列取线中心，换算为数据坐标；断线处做线性插值（≤4% 图宽的小缺口）。因此行数约等于折线覆盖的像素列数。
- 竖棒图：每根棒一行，`x` 为棒中心（吸附到最近的 x 刻度，容差 0.32 个刻度间距），`y` 为棒顶数值。
- 数字格式：6 位有效数字；`1e-4 ≤ |v| < 1e7` 用普通小数并去掉多余的 0，否则用 `%g`；不出现 NaN、Inf 或空值。

### 3.2 figure.svg
- 根元素 `<svg width="W" height="H" viewBox="0 0 W H">`，与输入图片同尺寸；不含 `<image>`、`data:image` 或 base64 位图。
- `<g id="axes">`：坐标框 `<rect>`、刻度线 `<line>`、刻度标签与轴名称/标题 `<text>`（y 轴名称用 `transform="rotate(-90 ...)"`）。
- `<g id="data">`：折线为 `<polyline class="series line" data-series="名称" stroke="系列颜色" ... points="...">`；竖棒为 `<rect class="series bar" data-series="名称" fill="系列颜色" ...>`。
- `<g id="legend">`：图例框、色块与系列名 `<text>`。
- `<metadata id="curve-metadata">`：一行紧凑 JSON（轴标定方法、系列名/颜色/点数）。所有点坐标都由 `data.csv` 的数值经标定反算得到，与 CSV 一一对应。

### 3.3 result.json
| 字段 | 说明 |
| --- | --- |
| `case_id` | 来自 `case.json` / `meta.json`，缺失时为 `unknown-case` |
| `task` | 固定 `"graphics-curve"` |
| `status` | `completed`（全部成功） / `partial`（某系列零像素/零棒/零点、自检未通过或数据为空） / `error`（输入无法读取） |
| `error` | 失败原因或 `null` |
| `summary` | `title`、`chart_type`、`image_size`、`n_series`、`n_points`、`series`（名称/类型/颜色/点数）、`warnings` |
| `axes.x` / `axes.y` | `label`、`scale`、`transform`、`method`（见 `algorithms.md`）、`n_ticks`、`resid_px`、`tick_values`、`tick_labels`、`ticks_px` |
| `series` | 每个系列的 `name`、`kind`、`color`、`points`、`x_range`、`y_range`、`source: "image"`、`method: "visual_estimation"` |
| `artifacts` | `data_csv`、`figure_svg`、`result_json` 相对文件名 |
| `verification` | `ok`、`issues`、`counts`（CSV 行数/系列数、SVG `<text>`/`<polyline>`/`<rect>` 数等） |
| `uncertainties` | 中文说明：标定方式是否估算、拟合残差、视觉估计误差声明、丢弃的孤立色块、插值列数等 |
| `notes` | 原始明细（图例色块丢弃、缺口插值、刻度方向等） |
| `output_files` | `["data.csv", "figure.svg", "result.json"]`（同时以 `files` 别名给出） |
| `output_contract` | 若 meta/case 给出 `output_contract`/`contract`/`result_contract`/`output_spec` 字典，则原样回显 |
| `contract_required_fields` / `contract_missing_fields` | 若 `case.json`/meta 给出字段清单，则原样回显；已知字段映射为真实值，无法映射的字段填 `""` |

## 4. 失败时的行为
- 图片缺失/无法解码、meta.json 缺失/不是 JSON 对象、未找到输入：仍写出 `data.csv`（仅表头）、`figure.svg`（合法 SVG，含两行 `<text>` 说明错误）、`result.json`（`status: "error"`，`error` 与 `uncertainties` 写明原因），退出码 0；错误兜底时仍会读取相邻的 `case.json`/meta，尽量保留 `case_id`、`output_contract` 与已映射的契约字段。
- 某些系列找不到颜色/像素、竖棒未找到（含负值与浮动柱兜底后仍为零）、折线零点或 `verify` 往返校验不通过：置 `status: "partial"`，`uncertainties` 中说明原因，其余系列照常输出。

## 5. 补充说明（新增能力）

- **meta 多层包装**：除 `meta`/`task`/`input`/`config`/`metadata`/`chart`/`data` 外，也识别 `payload`/`spec`/`figure`/`plot`/`chart_meta`/`content`/`material`/`materials`/`case` 等包装字段；内层含图表字段时与外层合并（最多 3 轮），外层字段优先。
- **颜色**：除 `#rgb`/`#rrggbb`/`rgb(...)`/`[r,g,b]`/命名色/C0..C9 外，支持 `rgba(...)` 及以空格/斜杠分隔的现代 `rgb(214 39 40 / 1)` 写法、完整 CSS 颜色名（含 gray/grey 互转）与 `tab:` 色名；系列颜色键还接受 `series_color`/`color_hex`/`fill`/`fill_color`/`face_color`/`edge_color`/`stroke`/`marker_color`。
- **图表类型**：`chart_type` 增加 `chart_kind`/`plot_kind` 别名，`line` 类包含 `step`/`area`；系列类型键增加 `series_type`/`chart_kind`。未显式声明类型时，按「竖棒是否触及基线」自动判定折线/竖棒并写入 `notes`。
- **刻度检测回退**：检测不到足够刻度线时，会裁剪坐标框下方/左侧的刻度标签文字，按字符簇中心估计刻度像素（方法 `tick_label_centers`），再匹配 meta 刻度值。错误 SVG 同样不含 `<image>`/base64。
