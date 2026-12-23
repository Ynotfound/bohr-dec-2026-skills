# 规则与算法（rules）

本文件记录 `make_figure.py` 的判定规则与精确公式，便于在别的实现或人工复核时对照。记号：S = 样品数，K = 通道数，`px_um` = 像素尺寸（µm），`W×H` = 样品图像像素宽高。

## 1. 元数据解析与页映射

1. 元数据优先级：TIFF tag 270 中带 `<ome` 的 OME-XML → 解析失败时回退同名 JSON（记 warning）→ 都没有则 `InputError`。描述取自前两页中第一个非空 `ImageDescription`，bytes 先按 UTF-8 解码，失败按 latin-1 容错。
2. OME-XML：
   - `Pixels` 取文档顺序中第一个带 `PhysicalSizeX` 的元素，否则第一个 `Pixels`；属性名大小写不敏感（按小写比较）。
   - 数值字段用宽松浮点解析（允许 `0.108`、`1.08e-1`、`0.108 µm` 取首个数字）。
   - `PhysicalSizeXUnit` 缺省或空 → µm；`SignificantBits` 缺省 → 16；非法 → warning + 16。
   - `Channel` 取 `Pixels` 的直接子元素，没有则在子树里找；`Name` 空 → `ID` → `Channel <k>`（warning）；`EmissionWavelength` 缺失 → `ExcitationWavelength`（warning）→ `null`。
   - `TiffData`：`IFD`/`FirstC`/`PlaneCount` 默认 0/0/1；对 j 从 0 到 `PlaneCount-1` 令 `page = IFD+j` 对应通道 `FirstC+j`（越界忽略，后者覆盖前者）。特例：只有一个 `TiffData`、未写 `PlaneCount`、`IFD=0`、`FirstC=0` 且 `n_frames == n_channels`，视为全部页顺序对应。
   - 未被 `TiffData` 覆盖的页 p（p < 通道数）回退为通道 p；通道按 `ch_to_page` 反查页号，找不到再回退为自身下标（若 < 页数），否则该通道视为缺失（`page=None`，warning）。
3. 同名 JSON：候选 `<base>.json`（逐层剥 `.ome.tiff`/`.ome.tif`/`.tiff`/`.tif`/`.ome`）与 `<完整文件名>.json`，大小写不敏感；键名大小写不敏感；`Channels[k]` 对应 TIFF 第 k 页。`Channels` 元素可为对象（`Name`、`EmissionWavelength`，缺失回退 `ExcitationWavelength`）或字符串（名字，波长 `null`）。
4. 一致性：样品各页尺寸必须一致，否则 `InputError`；页数少于元数据通道数或 `page` 越界 → 该通道缺失（渲染为同尺寸全零灰度图占位，`figure_info.json` 仍列出该通道，记 warning）；元数据通道数少于页数 → 多余页忽略（warning）；`Channels` 中重复通道名 → 只用首次出现（warning）。

## 2. 通道列排序

- 按通道名跨样品聚合：波长取首次出现的非 `null` 值；不同样品同通道波长相差 >1e-6 → 记 warning，保留首次值。
- 排序键：`(波长缺失 ? 1 : 0, 波长 ? 波长 : 0, 首次出现序号)` —— 有波长的按发射波长升序，缺失波长的排在其后并保持首次出现顺序。输出 `columns` 即列序。

## 3. 直方图、百分位与统一显示范围

- 直方图：`int64` 数组，按原始灰度值 `bincount` 累加（数组不够长时动态扩容，负值裁剪到 0，浮点先四舍五入）。每个通道的直方图合并所有拥有该通道的样品的所有像素。
- 合并百分位（与 `numpy.percentile(..., method='linear')` 等价）：设 `total = cum[-1]`，`idx = (total-1) * q / 100`，`lo = floor(idx)`，`hi = min(lo+1, total-1)`，`frac = idx - lo`，`k0 = searchsorted(cum, lo, side='right')`，`k1 = searchsorted(cum, hi, side='right')`，结果 `k0 + frac*(k1-k0)`。
- LUT 计算（每通道一次，跨样品共用）：
  - `max_bits = max(该通道有页样品的 bit_depth)`（无样品或异常时按 16）。
  - `observed_max = searchsorted(cum, total-1, side='right')`；`upper = max(2^max_bits - 1, observed_max)`。
  - `dmin = max(0, floor(p1))`；`dmax = min(upper, ceil(p99.5) + 1)`。
  - 约束修正：`dmax <= dmin` → `dmax = min(upper, dmin+1)`，仍不满足则 `dmin = max(0, dmax-1)`；`dmin > median` → `dmin = max(0, floor(median))`；`dmax < p99` → `dmax = min(upper, ceil(p99))`。
  - 恒有 `0 <= dmin <= median`、`dmax >= p99`、`dmax <= max(2^bit_depth-1, observed_max)`、`dmin < dmax`。常量图（如全 0）得到 `(0, 1)`。
- 归一化：`norm = clip((raw - dmin) / (dmax - dmin), 0, 1)`，float32。`figure_info.json` 的 `display_min`/`display_max` 就是 `dmin`/`dmax`（原始灰度值）。

## 4. 伪彩与 Merge

- 波长阈值（nm）：`< 490` 蓝 `(0,0,1)`；`[490, 560)` 绿 `(0,1,0)`；`[560, 640)` 品红 `(1,0,1)`；`>= 640` 或缺失 灰白 `(1,1,1)`。边界归属：490 归绿、560 归品红、640 归灰白；不使用红绿叠加配色。
- Merge 合成：`rgb = sum_k norm_k * color_k`（float32，按列序逐通道累加），`clip(rgb, 0, 1)` 后一次 `imshow`。K=1 时没有 Merge 列。

## 5. 比例尺

- 物理图宽 `phys_um = W * px_um`。候选长度 `L = m * 10^e`，`m ∈ {1,2,5}`，`e ∈ [-4, 5]`。
- 过滤 `0.08 <= L/phys_um <= 0.40`（含端点，容差 1e-12），在候选中选 `|ln((L/phys_um)/0.20)|` 最小者；并列取较小的 L。若无候选落在 8%–40%，取越界惩罚最小（到 0.08/0.40 的距离）再按接近 20% 的顺序兜底（题面范围内不会触发）。
- 标注单位：`L >= 1 µm` → 数值 `L` + `µm`；`L < 1 µm` → 数值 `L*1000` + `nm`（如 0.5 µm → `500 nm`），绝不输出 `um`。数值近整数时输出整数，否则 `%.6g`。
- 绘制（第 1 列通道面板 `img-<i>-1` 的坐标内，数据坐标 x∈[-0.5, W-0.5]、y∈[-0.5, H-0.5] 向下为 y 增）：
  `bar_px = L / px_um`，`margin_x = 0.055*W`，`margin_y = 0.065*H`，`bar_h = max(1.5, 0.028*H)`，`x0 = W - 1 - margin_x - bar_px`，`y0 = H - 1 - margin_y - bar_h`；白色 `Rectangle((x0,y0), bar_px, bar_h)`，`edgecolor='none'`、`linewidth=0`、`clip_on=True`、`gid=scalebar-<i>`（SVG 中为填充 `<path>`，无描边，因此几何长度即可见长度）。
  标签在 `(x0+bar_px, y0 - 0.018*H)`，白色 7 pt，`ha='right'`、`va='bottom'`、`clip_on=True`、`gid=scalelabel-<i>`，整段标签落在面板内。
- 几何长度与物理长度的一致性由审计脚本实测：`rel_err = |(bar_width_px * px_um) - label_um| / label_um`，要求 <1%（自造样例实测 ~7.4e-7）。

## 6. 版面几何与渲染

- 画布：`fig_w_in = width_cm / 2.54`，`dpi=100`（SVG/PDF 与显示尺寸一致；PNG 另以 300 dpi 导出）。背景白色。
- 固定间距（英寸）：`side_margin=0.03`、`col_gap=0.05`、`row_gap=0.07`、`header_h=0.22`、`top_margin=0.03`、`bottom_margin=0.03`。
- 行标签栏：用 `TextPath(DejaVu Sans, 7 pt)` 实测最宽样品名 `max_name_w`，`label_gutter = max(0.12, max_name_w + 0.10)`；若 `label_gutter > 0.42 * fig_w_in` 则改为竖排（rotation=90），`label_gutter = 0.22`。
- 列：`ncols = K + (K>=2 ? 1 : 0)`；`avail_w = fig_w_in - 2*side_margin - label_gutter - col_gap*(ncols-1)`（若 <0.6 则 `col_gap=0.02` 重算，下限 0.5）；`panel_w = avail_w / ncols`。
- 行高：`row_h_i = panel_w * H_i / W_i`（不同样品可不同高，宽度统一为 `panel_w`）。总高 `total_h = top_margin + header_h + Σ row_h_i + row_gap*max(0, S-1) + bottom_margin`。`figsize=(fig_w_in, total_h)`。
- 标题：`chlabel-<k>`（通道名）与 `chlabel-merge`（`Merge`）居中于列上方 `header_h` 带内，7 pt 黑字。行标签 `name-<i>` 在左侧标签栏、垂直居中，7 pt 黑字（`ha='right'`；竖排时 `ha='center', va='bottom', rotation=90`）。
- 面板 axes：`fig.add_axes` 精确放置于行列网格；`set_aspect('equal', adjustable='box')`，`xlim(-0.5, W-0.5)`，`ylim(H-0.5, -0.5)`（`origin='upper'`，不翻转），隐藏刻度与四条 spine。`imshow(norm 或 rgb, interpolation='none', origin='upper', aspect='equal', gid=...)`，每幅图仅一次 `imshow`，像素级一一对应原图像素（无缩放插值、无裁剪、无旋转，显示宽高比 = 原图宽高比）。
- 字体与 rcParams：`svg.fonttype='none'`（文字保留为 `<text>`，可编辑且带 gid）、`pdf.fonttype=42`、`ps.fonttype=42`、`image.composite_image=False`、`font.family='DejaVu Sans'`、默认字号 7 pt（全部文字在 6–8 pt 内）。
- 确定性：`svg.hashsalt='graphics-microscopy'` 固定内部 id；`savefig(svg, metadata={'Date': None})`、`savefig(pdf, metadata={'CreationDate': None, 'ModDate': None})`、`savefig(png, dpi=300, metadata={'Software': None})`；JSON 写出 `ensure_ascii=False, indent=2`、换行 `\n`。同一环境同一输入两次运行产物逐字节一致。
- SVG 结构（供脚本定位）：`<g id="img-1-1"><g clip-path="url(#p...)"><image ... transform="matrix(s 0 0 s x y)" width="W" height="H" .../></g></g>`；裁剪矩形等于显示框；`scalebar-<i>` 为带填充样式的 `<path>`；文字为 `<text style="font-size: 7px; ...">`（SVG 用户单位为 pt）。审计脚本从 transform 的缩放系数、clipPath 矩形与 `width`/`height` 复核几何。

## 7. 嵌入位图分辨率与量化误差（实测说明）

- SVG 中图像以 matplotlib 统一包装的**原生分辨率 PNG**（base64）嵌入，`width`/`height` 为原图像素尺寸，`interpolation='none'` 时每个原图像素对应一个嵌入像素。因此嵌入位图分辨率 = 原图像素宽 ≥ min(原图宽, 300 dpi × 显示宽)，恒满足题面要求。
- matplotlib 渲染灰度用的是 256 级 `gray` colormap LUT 加 `uint8` 截断：对 float32 `norm` 的直接期望为 `round(norm*255)`，实际嵌入值为 `floor(floor(norm*256)/255*255 ± 1ulp)`，单个灰阶最多相差约 1.85/255（0.73%）；Merge 面板（float RGB 转 `uint8` 截断）最多差 1/255。自造样例实测：8 个灰度面板最大绝对差 1.853/255，2 个 Merge 面板 1.0/255。`figure_info.json` 记录的是精确线性映射参数，如需逐像素比对请用 ≤2.5/255 的容差或比较线性相关性。
- PDF 由同一 figure 导出，字体嵌入 TrueType；PNG 为整图 300 dpi 栅格（自造样例 17.1 cm 宽 → 2019 px，与 17.1/2.54×300 = 2019.7 一致）。

## 8. warning 一览（写入 `result.json` 的 `warnings`）

- `figure.json`：缺 `width_cm` 或非法 → 默认 17.1；`width_cm` 不在 8.3/17.1 → 仍按给定值；样品缺 `name` → 用文件名主干；样品数 >4 → 照常绘制。
- 单位：未知单位按 µm 并记 warning；像素尺寸超出 0.065–0.5 µm 常见范围 → 仍按给定值。
- OME-XML：`SignificantBits` 非法 → 16；`Channel` 缺 `Name` → 回退；缺 `EmissionWavelength` → 回退 `ExcitationWavelength`；XML 解析失败 → 回退同名 JSON。
- 通道：同通道跨样品波长不一致 → 用首次值；通道缺波长 → 排后；样品缺某通道 → 空白占位；重复通道名 → 只取首次；页数/通道数不一致或 `page` 越界 → 相应忽略/占位。
- 位深异常（<1 或 >32）→ 16。

## 9. 与题面硬契约的对应检查

| 题面要求 | 实现/复核位置 |
| --- | --- |
| 根目录自包含 `make_figure.py <输入目录> <输出目录>` | 本包根目录 `make_figure.py`，仅依赖 numpy/PIL/matplotlib |
| 输出 SVG/PDF/PNG(300dpi)/figure_info.json | `render_figure` + `write_json`；`audit_figure.py` 第 1、6 项 |
| `svg.fonttype='none'`、文字可编辑、6–8 pt | `setup_matplotlib`；审计第 3 项 |
| 完整图像、无裁剪/翻转/旋转、宽高比 <1% | `dress_axes`/`imshow`/`clip_on`；审计第 4 项 |
| 嵌入位图分辨率 ≥ min(原图宽, 300 dpi × 显示宽) | 原生像素 PNG 嵌入；审计第 4 项 |
| 同通道跨样品统一线性 [display_min, display_max]，`min<=中位数`、`max>=p99` | `compute_lut`；审计第 2 项 |
| 伪彩阈值与 Merge 相加、单通道无 Merge | `wave_color`/`render_figure`；审计第 3 项（单通道无 `merge-*`） |
| 1/2/5×10^n、8%–40%、可见长度误差 <1%、µm/nm、禁 `um` | `choose_scalebar`/`add_scalebar`；审计第 5 项 |
| gid 表 | `render_figure` 中 gid 字符串；审计第 3、4、5 项 |
| `figure_info.json` 精确结构与一致性 | `build_figure_info`；审计第 1、2 项 |
