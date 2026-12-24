# 量测方法：preflight 的每个数字是怎么从文件里读出来的

所有量测都在 `export_artwork.py` 中实现；`scripts/gx_audit.py verify` 用同一套函数对文件重新量测并与 `preflight.json` 对比（退出码 0 表示一致）。

## 1. 通用

- 文件大小：`Path.stat().st_size` 字节数，MB = 字节 ÷ 1048576。
- 扩展名到量测函数：`.tif/.tiff` → `measure_tiff`；`.pdf` → `measure_pdf`；`.eps/.ps` → `measure_eps`。`format` 检查比较的是量测函数从文件内容解析出的真实类型（不是扩展名），且要求单页。

## 2. TIFF（`measure_tiff`，Pillow 读标签）

| 指标 | 读法 |
|---|---|
| `pages` | `n_frames`（多帧 TIFF 的 `format` 不通过） |
| `dpi_x` / `dpi_y` | `Image.info['dpi']`；否则读 `resolution` 标签（unit=3 时 ×2.54 换算到 inch） |
| `width_mm` / `height_mm` | `px ÷ dpi × 25.4` |
| `color_mode` | 由 Pillow `mode` 映射：`RGB`/`RGBA`→RGB；`CMYK`→CMYK；`L`/`LA`/`1`/`I`/`I;16`/`F`→Grayscale；`P`/`PA`→RGB |
| `has_alpha` | mode 含 A，或 `P` 模式带 `transparency` |
| `compression` | Pillow `info['compression']` 映射：raw→none、tiff_lzw→LZW、tiff_adobe_deflate/tiff_deflate→deflate、packbits→PackBits、jpeg→JPEG |

盲区：不检查像素内容与色彩保真，不读 ICC。

## 3. PDF（`measure_pdf`，PyMuPDF 解析）

| 指标 | 读法 |
|---|---|
| `pages` | `doc.page_count` |
| `width_mm` / `height_mm` | `page.rect` 宽高 × 25.4 ÷ 72（页面框；PDF embed 后处理把 MediaBox 设为精确目标宽度，内容流平移不改变位图放置尺寸） |
| `fonts` | 第 1 页 `page.get_fonts(full=True)`，按 (xref, name) 去重；`type` 报真实字形程序类型：Type0 包装解析 DescendantFonts，`/CIDFontType2` 报 `TrueType`、`/CIDFontType0` 报 `Type1`（matplotlib pdf.fonttype=42 实测报 `TrueType`），其它按原类型名；嵌入判定：`ext` 非 n/a/none/unknown 视为嵌入，否则查 `/FontFile`、FontDescriptor→FontFile、DescendantFonts→CID 对象→FontFile 及其 FontDescriptor |
| `has_text` / `text_len` | `page.get_text()` 去首尾空白后的长度 > 0 |
| `min_line_width_pt` | `page.get_drawings()` 中 `type` 含 `s`（有描边）的绘图项，取 `width`（含 0 宽描边）的最小值；没有描边路径时为 None，preflight 记 `"none"`。导出器另对 PDF 原始内容流（含 Form/Pattern）的 `w` 操作数与 EPS 的 `setlinewidth` 做扫描/钳制（见 rules.md §7），所以本实测值与严格解析器直接扫描原始指令流的结论一致 |
| `has_images` / `min_image_dpi` | `page.get_images(full=True)` 每项 (xref, width_px, height_px)，再 `page.get_image_rects(xref)` 得放置矩形；dpi = 像素数 ÷ (矩形 pt ÷ 72)，多矩形/多位图取最小 |
| `transparency` | 依次检查：任一图像条目 smask > 0 → `soft-mask`；Resources/ExtGState 中 /ca 或 /CA < 0.999 的状态名被内容流 `/<name> gs` 引用 → `alpha-state`；页面 Group 含 /Transparency → `transparency-group`；否则 `none`。导出后的 PDF 已删除 `/ExtGState` 资源键，内容流不含 `gs` 操作符 |

盲区：不检查 Form XObject / Annotation 内部的透明度、非 Normal 混合模式、阴影；线宽只覆盖 `get_drawings()` 能解析出的描边项；不做 PDF/A、PDF/X 校验；未与参考渲染器逐像素比对。

## 4. EPS（`measure_eps`，按文本解析 PostScript）

| 指标 | 读法 |
|---|---|
| `pages` | 头部（到 `%%EndComments`）的 `%%Pages:`；缺失时：头部含 `%!PS-Adobe` 且含 `EPSF` 的 EPS 视为 1 页；或正文含 `%%Page:` 视为 1 页；否则 0 |
| `width_mm` / `height_mm` | 头部 `%%HiResBoundingBox`（优先），缺失回退 `%%BoundingBox`；pt × 25.4 ÷ 72。embed/outline 后处理把 BoundingBox 设为精确目标宽度并在白色页面上平移内容，CTM 平移不影响位图 dpi |
| `fonts` | 正文 `/FontType N`（0/1→Type1，2→MMType1，3→Type3，42→TrueType）；嵌入：TrueType 需 `/sfnts`，Type1/MMType1 需 `/FontFile` |
| `has_text` | 正文（去掉 `%` 注释行）出现文字操作符 `glyphshow / widthshow / awidthshow / xshow / yshow / xyshow / ashow / show` 之一 |
| `min_line_width_pt` | 正文所有 `setlinewidth` 的字面数值（含 0）的最小值；没有描边时为 None，preflight 记 `"none"` |
| `has_images` / `min_image_dpi` | 简易扫描器 `_eps_image_dpis`：跳过程序体 `{…}`，跟踪 `gsave/grestore/translate/scale/concat` 维护 CTM；记录最近的数组操作数；遇到 `colorimage` / `image` / `imagemask` 时计算 |

位图有效 dpi 的算法（`_eps_image_dpis`）：PostScript 的 `colorimage`/`image` 数组矩阵把用户空间映射到图像像素坐标，矩阵 `[a b c d e f]` 的像素宽高为 `abs(a)`、`abs(d)`；其逆映射把像素单位向量 (1,0)、(0,1) 映回用户空间，再经当前 CTM 映到设备空间，得到位图在页面上的宽高（pt）；`dpi = 像素数 × 72 ÷ 设备尺寸`，两个方向取小。matplotlib 的 `[w 0 0 -h 0 h]` 与本包转曲写入器的 `[w 0 0 h 0 0]` 在该语义下都给出 dpi = 像素数 × 72 ÷ 位图设备宽度。页面宽度合成插入的 `gsave/grestore`、`dx 0 translate` 与白色整页矩形路径会被同一扫描器正确跟踪（平移不改变缩放）。

盲区（重要）：EPS 量测是文本解析，不执行 PostScript。第三方 EPS 中由过程/循环生成的字号、线宽、图像（如 `imagemask`、`setcachedevice` 字体、变量代换的 `setlinewidth`、`dict`/`forall` 批处理）可能读不到而被低估；本 Skill 产出的 EPS（matplotlib embed 输出与 outline 写入器输出）结构固定，可被完整解析。EPS 未实际渲染。

## 5. 不量测的内容（如实说明）

- 不比较导出图与源图的像素/视觉差异（颜色保真、字形外观、排版正确性依赖导出路径的等价变换与 matplotlib / PyMuPDF 的正确性）。
- 不验证 ICC、PDF/A、PDF/X、可访问性标签。
- 降级时的原生栅格 PDF/EPS 仍由同一套量测函数读取（内嵌位图像素 ÷ 放置尺寸得有效 dpi）；preflight 额外含 `vector` 检查与 `fallback_reason`，明确标注已栅格化。
- 不声称验证任何外部软件的兼容性。
