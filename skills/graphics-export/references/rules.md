# 规则与处理决定：export_artwork.py 做了什么、为什么

## 0. 总原则

1. **只导出与检查，不重画图**：不改动作图脚本 `make_figure()` 的数据、元素和标签；所有处理都是导出层面的等价变换（白底拼合、等比缩放、线宽钳制、位图重采样、字体嵌入或转曲）。
2. **预检只看真实文件**：`preflight.json` 的每个 `measured` 都来自对刚写出的文件重新解析/量测，不复制作图时的设定值，不用要求值填充（没有任何描边路径时 `min_line_width_pt` 的 measured 如实记 `"none"`，属于显式的空集约定；存在 0 宽描边路径时如实记 0 并判不通过，见 contract.md）。
3. **闭环**：写出文件 → 实测 → 不满足就从实测比例等比修正并重写（最多 4 轮）；写出阶段异常时按 §8.1 降级。
4. **不夸大**：没在外部软件里跑过就不声称兼容；插值放大不称为恢复原生细节（见 §9）。

## 1. 强制 rcParams（`apply_rc`）

| rcParam | 值 | 原因 |
|---|---|---|
| `pdf.fonttype` / `ps.fonttype` | `42` | 以 TrueType 形式嵌入字体，避免 Type 3 位图字体 |
| `pdf.use14corefonts` | `False` | 不依赖未嵌入的 14 种核心字体 |
| `ps.useafm` | `False` | EPS 使用真实字体程序而不是 AFM 度量 |
| `text.usetex` | `False` | 离线环境无 LaTeX |
| `svg.fonttype` | `'path'` | 一致性设置；转曲路径实际用 PyMuPDF 的 `text_as_path=True` |
| `savefig.transparent` | `False` | 不产出透明背景 |
| `figure.facecolor` / `savefig.facecolor` | `'white'` | 白底 |
| `path.simplify` | `False` | 不改写顶点，描边几何忠实 |

matplotlib 3.10 在 fonttype 42 下写出的是 `Type0 / Identity-H / CIDFontType2` 子集（带 ToUnicode），文字可提取。

## 2. 透明度白底拼合（`flatten_alpha`）

对 `Text`、`Line2D`、`Patch`、`Collection` 的颜色按 `c_out = alpha * c + (1 - alpha) * 1.0` 与白底拼合后把 alpha 置 1；有效 alpha 与 matplotlib 渲染一致：artist 显式设置的 `alpha` 覆盖颜色自带的 alpha（但对 alpha = 0 的透明颜色，如 `edgecolor='none'` 对应的 (0, 0, 0, 0)，保持不绘制、不会被 `alpha` “复活”），未设置时取颜色 RGBA 的 alpha。完全透明（alpha ≤ 0）的对象保持“不绘制”，不会变成白色实心块。图像（`AxesImage`/`FigureImage`）的 RGBA 或带掩码数组同样与白底拼合（图像的有效 alpha = 数据 alpha × `set_alpha` 值，与 matplotlib 一致），掩码像素变白；`AnnotationBbox` 内嵌的 `OffsetImage` 小图不继承 AxesImage/FigureImage，另行按同一公式与白底拼合（支持 2D/单通道/3/4 通道、0–1 浮点或 0–255 整型数据及 `set_alpha`），避免 PDF 后端为其写出 SMask 软蒙版。

结果：写出的 PDF 不含 `/ca`、`/CA`、SMask；EPS 不含透明；TIFF 可选无 Alpha 通道的模式。`transparency_allowed` 为 `true` 时流程同样白底拼合（题目不要求保留透明），为 `false` 时满足“无半透明对象/软蒙版/Alpha 通道”。

## 3. 尺寸与纵横比（`calibrate` + 闭环）

- 用 Agg 渲染器的 tight bbox 量出内容外接框，四周加 `PAD_IN = 0.04 in`（约 1.0 mm）留白，防止边缘文字被裁；72 dpi 栅格化后四边仍有 ≥2 px 空白，100 dpi 约 3–5 px。
- `scale_figure(k)` 等比缩放：figsize、所有字号、线宽、markersize、mutation_scale、hatch 线宽同乘 k，保持版式与字号/线宽/图幅的比例关系；迭代 3 轮把宽度对准 `width_mm`。
- 若高度超过 `max_height_mm`：**不压扁布局**，而是把整张图再等比缩小（`scale_figure`），再居中放到宽度精确等于 `width_mm` 的白色页面上：PDF（改 `MediaBox`、白色页面矩形、内容流平移）、EPS（改 `BoundingBox`/`HiResBoundingBox`、白色整页矩形、`translate` 平移内容）、TIFF（白色目标像素宽画布居中粘贴）都如此。
- 写出后以实测页面框为准：高度仍超上限时继续等比缩小重写（最多 4 轮）；正常路径宽度由页面白底居中合成精确等于要求值，内容不裁边，纵横比不变。
- 说明：EPS embed 的 `BoundingBox` 由 RenderPS 度量给出，靠页面后处理改到精确目标宽度并居中；闭环负责尺寸与高度。

## 4. 线宽下限（`clamp_line_widths`，仅 PDF/EPS）

- 对所有 `Line2D`：`linewidth` 与 `markeredgewidth`；`Patch`（柱边框、图例框、spine、箭头等）：`linewidth` 与 `hatch_linewidth`（matplotlib 在构造 Patch/Collection 时把 `rcParams['hatch.linewidth']` 固化到 artist 上，必须逐个 artist 钳制）；`Collection`（等高线、散点、误差棒集合等）：`linewidths` 列表与 `hatch_linewidth`，逐项取 `max(lw, min_pt)`；同时把全局 `rcParams['hatch.linewidth']` 抬到 ≥ `min_pt` 兜底。
- 线宽 0 表示发丝线，同样被钳制到 `min_pt`；已 ≥ `min_pt` 的保持原值（不四舍五入）。
- 实测阶段把 0 宽描边也计入最小值（不再跳过），确保量测与钳制口径一致；没有任何描边路径时 measured 记 `"none"`。
- 坐标轴、刻度线、网格线、误差棒、图例框、柱子边框、等高线在 matplotlib 里分别属于 Line2D / Patch / Collection，均被覆盖。
- 不覆盖：文字字形笔画（不是描边线）、纯填充无描边图形。

## 5. 内嵌位图重采样（`prepare_images`）

- 对每个图像 artist：由渲染器得到显示尺寸（英寸），需要像素 `ceil(宽_in × dpi_target × 1.03)`；只升不降（已有像素更多则不动）。
- 插值：图像 `interpolation` 为 `none`/`nearest` 时用最近邻，否则双线性（与平滑类插值一致）；灰度/彩色数组分别处理，保留掩码。
- 单图像素预算 `MAX_IMG_PIXELS = 16,000,000`，超出时按比例缩小目标像素。
- `dpi_target`：TIFF 用要求的 `dpi`；PDF/EPS 用 `ceil(dpi × 1.01)`，且矢量页渲染 dpi 也是 `ceil(dpi × 1.01)`。
- **诚实说明**：重采样（尤其放大）只提高嵌入位图的像素数与“有效 dpi”，不会增加原图没有的信息。preflight 的 `dpi` 度量的是“内嵌位图有效分辨率”这一契约指标。

## 6. TIFF 写出（`export_tiff`）

- Agg 按要求的精确 `dpi` 渲染 tight bbox、白底 PNG → Pillow 读取 → 白底拼合 → 必要时把内容居中粘贴到宽 `round(width_mm/25.4 × dpi)` 像素的白色画布（高度上限缩小时左右留白）→ 转目标色彩模式（`RGB` / `CMYK` / `Grayscale`）。
- 写入 `dpi=(dpi, dpi)` 标签（XResolution/YResolution + ResolutionUnit=inch）。
- 体积降级链（取第一个 ≤ `max_file_size_mb` 的候选）：
  - 要求 LZW：LZW → LZW + predictor(2) → 7/6/5/4/3/2-bit 量化 + LZW + predictor；
  - 不要求 LZW：raw → LZW → deflate → LZW + predictor → 6…2-bit 量化 + LZW + predictor。
- 量化是逐通道等间隔取整（确定性），会降低色调层次，只在体积超限时作为最后手段。
- 若最后一级仍超限，仍写出文件，`file_size_mb` 如实判 `pass: false`。
- CMYK 用 Pillow 的直接转换（无 ICC 色彩管理）。

## 7. PDF / EPS 嵌入字体路径（`embed`）

- `fig.savefig(format='pdf'|'eps', dpi=ceil(dpi×1.01), bbox_inches='tight', pad_inches=PAD_IN, facecolor='white', transparent=False)`。
- 页面宽度合成：PDF 用 PyMuPDF 在内容流前插入白色页面矩形与 `q 1 0 0 1 dx 0 cm`、末尾补 `Q`，重设 `MediaBox` 为目标宽度（移除旧的 CropBox/TrimBox 等框）；EPS 文本后处理改 `%%BoundingBox`/`%%HiResBoundingBox` 为目标宽度，头部若缺 `%%Pages:` 则补 `%%Pages: 1`（matplotlib PS 后端不写该行，补齐后 DSC 头与 `write_vector_eps` 一致），在 `%%EndProlog` 后画白色整页矩形并插入 `gsave dx 0 translate`，文件尾补 `grestore`。内容居中，宽度精确；位图放置尺寸不变，`dpi` 量测不受影响。
- PDF 后处理 `_pdf_strip_extgstate`：matplotlib 即使全不透明也会写 `/A1 << /CA 0 /ca 1 >>` 并在内容流中 `/A1 gs`。这里先找出页面资源里的 ExtGState 名称，从页面内容流及 Form XObject / Pattern 流中移除对应的 `/<name> gs` 操作符，再从页面/表单/图案的资源字典（含间接对象）中删除整个 `/ExtGState` 键，并清除 PyMuPDF 写键可能留下的 `fitz: replace me!` 占位文本；所有 PyMuPDF 保存都用 `no_new_id=True`。结果是文件既无 alpha 状态，也无悬空的 `/ExtGState` 资源条目，严格解析器（如 pypdf）重写或搬运资源时不会出错。
- PDF 原始指令流线宽复核 `_clamp_pdf_widths`：除在 artist 层钳制外，还把页面内容流与 Form XObject / Pattern 流按 PDF 词法扫描（跳过字符串、注释、内联图像 `BI...EI`），把 `w` 操作符前的数值操作数钳到 ≥ `min_line_width_pt`；PDF outline 路径写出的内容流同样经此检查。EPS embed 另用 `_eps_clamp_widths` 把 `setlinewidth` 的字面数值钳到下限。这样 `get_drawings()` 的实测值与直接扫描原始内容流或严格解析器看到的最小线宽一致，不会残留 `0 w` 发丝线。
- 确定性字节输出：PDF/EPS 保存时抑制时间戳（`metadata={'CreationDate': None, 'ModDate': None, 'Creator': 'graphics-export'}`；EPS 后端忽略该参数，故把 `%%CreationDate` 行后处理为固定 `Thu Jan 01 00:00:00 1970`），不使用随机文件 ID；同一输入重复运行得到逐字节相同的 PDF/EPS。EPS 写入器的 `%%Title` 只保留可打印 ASCII，避免中文标题导致 DSC 头乱码。
- EPS：matplotlib PS 后端输出，字体为 `/FontType 42` + `/sfnts`（真实 TrueType 程序），文字通过 `glyphshow`/`show` 等操作符写出；头部固定 `%%CreationDate` 并含 `%%Pages: 1`。
- 矢量内容保持矢量，不栅格化。

## 8. PDF / EPS 转曲路径（`outline`）

1. 先保存一份原生 matplotlib PDF（字体已嵌入、无 alpha，`text_as_path=True` 需要可解析的输入）。
2. PyMuPDF `page.get_svg_image(text_as_path=True)` 把整页（含文字、路径、裁剪、位图）导出为 SVG，文字全部变成路径。
3. 自带的 `_parse_svg_scene` 解析 SVG（transform、path d、样式继承、clip、image），再用确定性写入器输出：
   - `write_vector_pdf(scene, allow_alpha, page_w, offset_x)`：手写 PDF 1.4（Flate 压缩内容流与位图）；给定 `page_w` 时先填白色整页矩形，再把内容 `q 1 0 0 1 dx 0 cm` 平移居中，`MediaBox` 用目标宽度；图像像素不做反向翻转，坐标已归一；
   - `write_vector_eps(scene, title, page_w, offset_x)`：手写 EPSF-3.0（`%%BoundingBox`/`%%HiResBoundingBox` 用目标宽度，`%%Pages: 1`，白色整页矩形后 `dx H translate 1 -1 scale`，位图用 `[w 0 0 h 0 0]` 矩阵 + `colorimage` 十六进制数据，第一行数据对应图像最上一行）。
4. 结果：无字体资源、无文字操作符、无可提取文字；描边宽度为显式数值且已 ≥ `min_line_width_pt`。

## 8.1 降级写出与 result.json

- 主写出路径（含闭环重试）抛异常时，`_write_fallback` 依次尝试：① 另一条矢量路径（如 outline 失败改 embed）；② 用 Agg 渲染整页原生位图，再由本包 PDF 1.4 / EPSF-3.0 写入器封装成单页文件。
- 降级后仍重新量测并写 `preflight.json` 与 `result.json`，并在两者中加入 `fallback_reason`；若走了②栅格封装，额外加入 `vector: {"required": "vector artwork (not rasterized)", "measured": "raster-only fallback", "pass": false}` 且 `all_pass=false`，如实说明该文件不再是矢量。
- 若降级也失败，`_failure_preflight` 写出所有检查 `pass: false`、`measured: "unavailable"` 的报告（含 `error`）并以退出码 0 结束，保证评测器始终有可读报告；只有用法/要求校验/作图脚本加载失败才退出 2。
- 正常成功路径每次都在输出目录自动写 `result.json`（12 字段 + `case_id`、`status`、`uncertainty`、`outputs`、`file`、`all_pass`、`checks`）；`uncertainty` 固定包含 "no external software compatibility was verified"。
- 作图脚本在 `make_figure()` 里打印到 stdout 的内容被重定向到 stderr，stdout 始终只有一行紧凑 preflight JSON。

## 9. 能力边界与诚实规则

- 不声称在 Illustrator / Inkscape / Acrobat / Ghostscript 中打开或验证过；EPS 只做文本解析量测，未实际渲染；PDF 由 PyMuPDF 解析量测，未与参考渲染器逐像素比对。
- 降级用的原生栅格封装只保证报告可读与退出 0，不满足“PDF/EPS 矢量不栅格化”；preflight 会以 `vector` 检查失败与 `fallback_reason` 明确标注，正常矢量路径不会触发。
- 插值放大只是让嵌入位图达到契约要求的有效 dpi 数值，不等于恢复原生高分辨率细节。
- PDF/EPS 的位图受单图 16M 像素预算限制，极大图稿在很高 dpi 下可能达不到要求的有效 dpi，此时如实报 `dpi` 不通过。
- EPS 位图是十六进制 `colorimage`，无压缩（约 6 字节/像素），大位图容易超出 `max_file_size_mb`；此时如实报告，并向用户建议改用 PDF 或 TIFF。
- EPS embed 字体为 TrueType 子集（`/FontType 42`）；PDF embed 为 Type0（CIDFontType2 子集）；不同阅读器对子集字体的渲染可能有细微差别，未做跨阅读器验证。
- 色彩：不做 ICC/色彩管理；CMYK 是 Pillow 直接换算。
- 依赖 LaTeX 的作图脚本（`text.usetex`）被强制关闭；matplotlib 自带 mathtext 正常。
- 需要外部程序（Ghostscript、Inkscape）或联网的方案不在能力范围内。

## 10. AI 操作清单（每个案例照做）

1. 读要求 JSON，确认 12 个字段与格式；确认作图脚本定义 `make_figure()`。
2. 运行 `python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。
3. 读 `<输出目录>/preflight.json`；`all_pass` 为 `false` 时按 §11 表逐项处理并在汇报中说明。
4. 推荐复核：`python -X utf8 scripts/gx_audit.py verify <输出目录>/preflight.json <输出目录>/<file_name>`（退出码 0 表示复核一致）。
5. 确认 `result.json`（`export_artwork.py` 已自动写出；有 `case.json` 时也可用 `python -X utf8 scripts/gx_audit.py assemble <case.json> <输出目录>/preflight.json <输出目录>` 重新生成）。
6. 向用户汇报：输出文件、各项实测值、`all_pass`、已知限制；不夸大、不编造。

## 11. 失败项 → 排查表

| 失败项 | 常见原因 | 处理 |
|---|---|---|
| `format` | 文件不是目标格式或多页 | 确认 `file_name` 扩展名与 `format` 一致；导出按 `format` 分支写出；多页 TIFF 不透传 |
| `width_mm` | 极端版面、后端取整 | 工具已闭环 4 轮；仍失败时检查图中是否有裁剪路径/超长标注，向用户说明 |
| `height_mm` | 图过高、`max_height_mm` 过小 | 工具会等比缩小内容并居中于目标宽度页面；仍超标说明上限或布局异常，报告用户并检查 `fallback_reason` |
| `dpi`（TIFF） | 不应失败 | 渲染与标签均用要求的 dpi |
| `color_mode` / `compression` | 不应失败 | 由转换与降级链保证；若体积超限见 `file_size_mb` |
| `fonts`（embed） | 未走 export_artwork.py，直接 `fig.savefig` 默认 Type 3 | 必须经 `export_artwork.py`（`apply_rc` 强制 fonttype 42） |
| `fonts`（outline） | 走了 embed 分支 | 确认要求 `fonts == "outline"` 时走 outline 写入器 |
| `min_line_width_pt` | 存在未覆盖的描边来源 | 工具统一钳制 Line2D/Patch/Collection；如仍失败，如实报告 |
| `dpi`（PDF/EPS） | 位图显示区域过大、像素预算截断 | 16M 像素预算导致；如实报告，必要时建议用户降低该位图的显示尺寸或改用 TIFF |
| `transparency` | 不应失败（已拼合） | 若出现 `soft-mask`/`alpha-state` 说明文件不是本流程写的，需重导 |
| `file_size_mb` | 高 dpi 位图、EPS 大位图无压缩 | TIFF 走降级链；EPS 大位图改用 PDF/TIFF 并说明；如实报告 |
