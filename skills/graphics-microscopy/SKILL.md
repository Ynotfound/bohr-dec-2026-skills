---
name: graphics-microscopy
description: "把多页 16 位灰度荧光显微 TIFF 与元数据（OME-XML 或同名 JSON）排成可发表的组图：按通道名对齐乱序页、按发射波长升序排列通道、跨样品共用线性显示范围、按波长阈值伪彩合成 Merge、按各自像素尺寸绘制占图宽 8%–40% 的 1/2/5 整值比例尺，输出文字可编辑且带规定 gid 的 SVG/PDF/300 dpi PNG 与 figure_info.json。适用于评测器直接在提交包内运行 make_figure.py <输入目录> <输出目录> 的案例。Use when assembling multi-channel 16-bit fluorescence microscopy TIFFs into a figure with shared LUTs, channel-name page mapping, wavelength-ordered pseudocolor merge panels, and calibrated scale bars, emitting figure.svg/figure.pdf/figure.png plus figure_info.json."
---

# Graphics Microscopy · 荧光显微组图与比例尺

把"figure.json + 若干多页 16 位灰度 TIFF（带 OME-XML 或同名 JSON 元数据）"变成一组可核对的出版级荧光组图：一行一样品、一列一通道（通道数 ≥2 时末列追加 Merge），所有文字 6–8 pt，图像完整不裁剪不变形，同通道跨样品共用同一线性 [display_min, display_max]，每个样品在某一幅图内画一条按自身像素尺寸标定的 1/2/5 整值比例尺。包内根目录的 `make_figure.py` 自包含、离线、确定性，评测器可直接运行 `python -X utf8 make_figure.py <输入目录> <输出目录>`。

## 1. 适用场景与边界

适合：把同一实验多个样品、多个荧光通道（DAPI/GFP/Cy3/Cy5 等）的 16 位灰度 TIFF 排成组图；页顺序与 XML 通道顺序不一致需要按通道名重新对应；需要跨样品统一的显示范围、按发射波长决定的伪彩合并图、以及按各自像素尺寸（0.065–0.5 µm）换算的准确比例尺；需要交付矢量图（SVG，文字可编辑、gid 可被脚本定位）、PDF、300 dpi PNG 和机器可读的 `figure_info.json`。

不处理：从像素内容做生物学推断、细胞计数或定量测量；格式转换以外的高级图像处理（去卷积、配准、最大投影需要输入已给出单层平面）；没有元数据时凭经验猜像素尺寸或通道名。

边界：题面给定的硬契约优先于本文件任何描述——若案例字段名、输出目录约定或 `output_contract` 与此处不同，按案例实际输入调整，并在 `result.json` 的 `warnings` 与 `notes` 如实记录，不要伪造数据或静默丢弃字段。

## 2. 读材料（先读再动手）

1. 读 `/input/task.md` 与 `/input/case.json`，保留原始 `case_id` 与 `output_contract` 要求的全部字段；在 `/app/work` 工作，交付写入 `/app/output`。注意：正式评测通常把本包原样拷入评测环境并直接运行根目录的 `make_figure.py <输入目录> <输出目录>`，因此**不要依赖运行时再生成或改写脚本**。
2. 用 `inspect` 或直接读文件确认输入目录：`figure.json`（`width_cm` 为 8.3 或 17.1；`samples` 为 1–4 个 `{name, file}`）；每个样品是单个多页 16 位灰度 TIFF，元数据是 TIFF tag 270 里的 OME-XML 或与 TIFF 同名的 JSON（剥去 `.ome`/`.tif`/`.tiff` 后缀，键名大小写不敏感）。
3. 确认通道数量与名称、各通道发射波长、样品页顺序是否与 XML 通道顺序一致、像素尺寸值与单位（nm / µm / μm / um）、位深（默认 16）。映射规则见[契约与字段](references/contract.md)，算法细节见[规则与算法](references/rules.md)。

## 3. 映射到工具

本目录即提交包根目录，全部脚本只用 Python 3.10+ 与 numpy、Pillow、matplotlib（题面环境只预装 matplotlib/numpy/scipy/Pillow，**不要引入 tifffile 或 scikit-image**），离线、确定性、不读时钟不联网：

- `make_figure.py`（根目录，自包含）：读取输入目录，解析元数据，计算统一显示范围，渲染并写出 `figure.svg`、`figure.pdf`、`figure.png`（300 dpi）、`figure_info.json` 与 `result.json`。这就是评测入口。
- `scripts/audit_figure.py`：独立复核输出（不修改任何文件）——文件齐全、`figure_info.json` 结构与约束、SVG gid 完整性、可编辑文字与 6–8 pt 字号、图像无裁剪/无变形/嵌入分辨率、比例尺长度与标注误差、PNG 300 dpi、PDF 头。全部通过退出码 0，否则 3。
- `scripts/make_demo_case.py`：从 `assets/demo_case.json`（**虚构合成样例**）生成输入目录，或 `--report <work_dir>` 生成输入并运行本工具与复核，打印"朴素做法 vs 本方法"的对照数字。
- `scripts/audit_figure.py`、`make_figure.py` 也可作为模块导入（测试里用来直接检查解析、直方图、LUT、比例尺选择等函数）。

## 4. 调用示例

```sh
S=/skills/graphics-microscopy
# 评测入口：输入目录 -> 输出目录
python -X utf8 "$S/make_figure.py" /input /app/output
# 独立复核
python -B "$S/scripts/audit_figure.py" /input /app/output
# 虚构样例：生成输入，或一键跑对照报告
python -B "$S/scripts/make_demo_case.py" /tmp/micro-demo/input
python -B "$S/scripts/make_demo_case.py" --report /tmp/micro-demo
```

普通环境把 `S` 指向本目录。在 Harbor 流程里，把输入目录换成解包后的案例目录，并把 `make_figure.py` 产出的 `result.json` 复制/合并到 `/app/output/result.json`（保留 `case_id` 并补齐 `output_contract` 要求的字段）。

## 5. 工作流

1. **读输入与元数据**：`make_figure.py` 先读 `figure.json`，逐个样品解析元数据。OME-XML 中优先取带 `PhysicalSizeX` 的 `Pixels`；读取 `PhysicalSizeX`/`PhysicalSizeXUnit`（默认 µm，兼容 `&#181;`、`&#x3BC;` 实体与 µ/μ 字符）、`SignificantBits`（默认 16）、`Channel` 的 `Name` 与 `EmissionWavelength`（缺失时回退 `ExcitationWavelength` 并记 warning）。没有 OME-XML 时找同名 JSON，键名大小写不敏感，`Channels` 列表按页序对应。页与通道的对应优先按 `TiffData` 的 `IFD`/`FirstC`/`PlaneCount` 映射，否则按列表顺序。
2. **对齐并排序列**：按通道名汇总所有样品的发射波长，通道列按（波长缺失置后，波长升序，首次出现顺序）排列；列标题用通道名。Merge 列的标题为 `Merge`。单通道不画 Merge。
3. **计算统一显示范围**：对每个通道，合并所有拥有该通道的样品的原始灰度直方图，用精确百分位（与 numpy linear 等价）算合并中位数、1%、99%、99.5% 分位与观测最大值，取 `display_min = max(0, floor(p1))`、`display_max = min(upper, ceil(p99.5) + 1)`，`upper = max(2^bit_depth - 1, observed_max)`，并强制 `display_min <= 中位数`、`display_max >= p99`、`display_min < display_max`。**同通道跨样品必须用同一个 [display_min, display_max]**，写进每行每通道的 `figure_info.json`。
4. **渲染**：一行一样品，行标签在左侧（过长时竖排）；每列一个通道面板显示 `norm = clip((raw - dmin)/(dmax - dmin), 0, 1)` 的灰度；Merge 面板把各通道 `norm * 伪彩色` 逐通道相加后裁剪到 [0,1]：`<490 nm` 蓝 (0,0,1)、`490–560 nm` 绿 (0,1,0)、`560–640 nm` 品红 (1,0,1)、`>=640 nm` 或缺失 灰白 (1,1,1)。单次 `imshow`，`interpolation='none'`，保持原始横纵比与朝向（不裁剪、不翻转、不旋转），并用与图像显示框一致的裁剪路径。
5. **比例尺**：每个样品按自身 `pixel_size_um × 图像像素宽` 求物理宽度，在 1/2/5×10^n 整值中选占图宽 8%–40% 且最接近 20% 的长度；长度 ≥1 µm 用 µm 标注，<1 µm 用 nm 标注（例如 `500 nm`，**不要写 `um`**）。白色矩形条 + 白色标签画在该样品第 1 列面板内，带 `gid` 以便审计。
6. **复核并交付**：运行 `python -B scripts/audit_figure.py <输入目录> <输出目录>`，退出码 0 才算完成；若为 3，按打印的 `FAIL` 行修正。正式交付至少包含 `figure.svg`、`figure.pdf`、`figure.png`、`figure_info.json`（本包同时写 `result.json` 摘要）。`figure_info.json` 必须精确为：
   `{"samples": [{"name", "pixel_size_um", "bit_depth", "channels": [{"name", "display_min", "display_max"}]}]}`
   `samples` 与 `figure.json` 同序，`channels` 与图上列序一致，`display_min/display_max` 是原始灰度值且与图中线性映射一致。

gid 与字段的完整表格、退出码与异常处置见 [契约与字段](references/contract.md)；百分位、LUT、伪彩、比例尺、布局几何的精确公式见 [规则与算法](references/rules.md)。

## 6. 硬约束与异常处置

- 输出必须含 `figure.svg`（`svg.fonttype='none'`，文字为可编辑 `<text>`）、`figure.pdf`、`figure.png`（300 dpi）、`figure_info.json`；同时写 `result.json` 摘要（写失败不影响前四个文件）。
- 所有文字（行标签、通道标题、比例尺标注）字号 6–8 pt；图像宽高比误差 <1%；嵌入位图分辨率 ≥ min(原图像素宽, 300 dpi × 显示宽)。
- gid：`img-<i>-<k>`（第 i 个样品第 k 个通道，每幅图仅一次 `imshow`）、`merge-<i>`、`chlabel-<k>`、`chlabel-merge`、`name-<i>`、`scalebar-<i>`、`scalelabel-<i>`（1 起始；后两者位于该样品某一幅图内）。
- 比例尺可见长度（含描边/线端）相对物理长度误差 <1%；本实现用无描边白色矩形条，几何长度即可见长度。标签单位只用 `µm` 或 `nm`。
- 输入错误（缺 `figure.json`、缺 TIFF、无元数据、TIFF 无法解码、元数据缺像素尺寸等）时 `make_figure.py` 向 stderr 打印以 `make_figure: input error:` 开头的中文原因并以退出码 2 结束，方便外部审计日志定位；不写半成品输出。未知单位按 µm 处理并在 `warnings` 记录；样品缺某通道时该格留空并记 warning。
- 跨进程确定性：固定 SVG hashsalt、关闭 SVG/PDF 时间戳与 PNG Software 元数据、固定排序，同一输入两次运行产物逐字节一致。
- 不读取或输出任何凭据、令牌或无关文件；不联网；不修改输入目录。

## 7. 合成示例（虚构）

`assets/demo_case.json` 是一个**虚构合成样例**（固定随机种子生成，不代表任何官方案例或评分）：宽度 17.1 cm，两个样品 Control（`ctrl.ome.tif`，108 nm/像素、12 位、页序 DAPI/GFP/Cy3/Cy5）与 siRNA（`sirna.tif` 配 mixed-case 同名 JSON，0.16 µm/像素、16 位、页序 GFP/Cy5/DAPI/Cy3，故意打乱）；四个通道 DAPI 461 nm、GFP 525 nm、Cy3 570 nm、Cy5 670 nm；图像 192×144。预期行为：两个样品的页面按通道名正确对应（朴素按页序会错 4/8 格）；四通道各自跨样品共用 LUT；通道列按波长排为 DAPI/GFP/Cy3/Cy5 并追加 Merge；两行比例尺都选 5 µm（分别约占图宽 24.1% 与 16.3%），标签 `5 µm`；`audit_figure.py` 全部检查通过（156 项，0 失败）。

## 8. 限制

- 仅支持题面范围：单平面（Z=1、T=1）多通道 16 位灰度 TIFF（8/12 位按 `SignificantBits` 读取亦可用，像素仍存于 TIFF）；多于 4 个样品会照常绘制并记 warning，但拥挤程度未针对大数量优化。
- 嵌入 SVG/PNG 的灰度面板经 matplotlib `gray` colormap 的 256 级量化与 8 位截断，与 float32 线性映射的期望灰度值最多相差约 1.85/255（<0.75%），Merge 面板 ≤1/255；这是 matplotlib 渲染的固有量化，`figure_info.json` 记录的仍是精确线性映射参数。
- 样品名或通道名极长、图像极端长宽比时版面会压缩或竖排行标签，可能显得拥挤；脚本保证不裁剪、不变形、不重叠到图像区域。
- 依赖 numpy、Pillow、matplotlib；在只预装这些库且无外网的环境验证通过，未安装 tifffile/scikit-image 也可运行。
- 本包不包含真实论文图或官方样例；所有数字来自虚构样例自测。
