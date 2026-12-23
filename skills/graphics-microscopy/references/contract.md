# 契约与字段（contract）

本文件给出 `make_figure.py` 的输入/输出契约、字段表、gid 表、`result.json` 摘要字段、CLI 与退出码、运行环境边界。所有规则以题面 `task.md` 为最高依据；此处是它在实现层面的精确落点。

## 1. 命令行与退出码

```
python -X utf8 make_figure.py <输入目录> <输出目录>
```

- 成功：退出码 0；输出目录不存在会自动创建；写出 `figure.svg`、`figure.pdf`、`figure.png`、`figure_info.json`、`result.json`。
- 参数个数不是 2：stderr 打印 `usage: python -X utf8 make_figure.py <input_dir> <output_dir>`，退出码 2。
- 输入错误（`InputError`）：stderr 打印 `make_figure: input error: <中文原因>`，退出码 2，不写半成品。典型原因：输入目录不存在、缺少 `figure.json`、`figure.json` 不是合法 JSON 或 `samples` 为空、找不到样品 TIFF、TIFF 各页尺寸不一致、样品既无 OME-XML 也无同名 JSON、元数据缺少有效 `PhysicalSizeX` / `Channels`、OME-XML 语法错误、像素尺寸非正。
- 其他脚本：
  - `python -B scripts/audit_figure.py <输入目录> <输出目录>`：逐项打印 `FAIL ...` 或 `audit PASS: N checks, 0 failed` 与一行 `metrics: {...}`；通过退出码 0，有失败项退出码 3，参数错误退出码 2。
  - `python -B scripts/make_demo_case.py <input_dir>`：生成虚构样例输入，退出码 0。
  - `python -B scripts/make_demo_case.py --report <work_dir>`：生成 `<work_dir>/input`，运行本管线写到 `<work_dir>/output`，审计并打印对照 JSON；审计通过退出码 0，否则 3，参数错误退出码 2。

## 2. 输入目录

### 2.1 `figure.json`

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `width_cm` | 数字 | 图宽，题面取值 8.3 或 17.1；缺失或非法按默认 17.1 并记 warning；其他正值仍按给定值绘制并记 warning |
| `samples` | 数组（1–4 项） | 顺序即输出行序；每项为 `{name, file}`，`name` 缺失时回退文件名主干并记 warning |
| `case_id` | 字符串（可选） | 写入 `result.json` 的 `case_id`；`figure.json` 没有时尝试读输入目录的 `case.json` 的 `case_id`，否则 `null` |

顶层键名大小写不敏感。`file` 为相对输入目录的文件名，解析顺序（全部大小写不敏感，见 `resolve_sample_path`）：原样相对路径 → 目录内同名（忽略大小写）→ 仅文件名匹配 → 追加 `.ome.tif`/`.ome.tiff`/`.tif`/`.tiff` → 若引用已带 TIFF 类后缀，替换为上述四种后缀再试。

### 2.2 样品图像与元数据

每个样品是一份多页灰度 TIFF（16 位为主，页数 = 通道数；各页宽高必须一致）。元数据两种来源，优先 OME-XML：

1. **OME-XML**：位于 TIFF tag 270（`ImageDescription`），读取前两页中第一段包含 `<ome` 的描述，按 XML 解析：
   - 取 `Pixels` 元素（优先带 `PhysicalSizeX` 的那个）；属性名大小写不敏感。
   - `PhysicalSizeX`（必填，正数）与 `PhysicalSizeXUnit`（默认 µm；支持 `nm`、`µm`、`μm`、`um` 及 `&#181;`、`&#x3BC;` 等 XML 字符实体——由 XML 解析器解码）。
   - `SignificantBits`（默认 16；非法值记 warning 后用 16）。
   - `Channel` 子元素（缺失时在 `Pixels` 内任意深度查找）：`Name`（空时回退 `ID` 或 `Channel <k>` 并记 warning）、`EmissionWavelength`（缺失时回退 `ExcitationWavelength` 并记 warning；再缺则为 `null`）。
   - 页↔通道映射来自 `TiffData`：`IFD`（默认 0）、`FirstC`（默认 0）、`PlaneCount`（默认 1）定义 `page = IFD + j` 对应通道索引 `FirstC + j`；若只有一个 `TiffData` 且省略 `PlaneCount`、`IFD=0`、`FirstC=0` 且页数 = 通道数，则视为顺序对应全部页。没有 `TiffData` 或未映射的页按顺序回退。
   - 若 OME-XML 解析失败且存在同名 JSON，改用 JSON 并记 warning；否则报 `InputError`。
2. **同名 JSON**：当 TIFF 描述不含 `<ome` 时使用。候选文件名由 TIFF 文件名反复剥去 `.ome.tiff`/`.ome.tif`/`.tiff`/`.tif`/`.ome` 后缀各生成 `<base>.json`，再加 `<完整文件名>.json`；全部大小写不敏感（例：`sirna.tif` → `sirna.json`；`ctrl.ome.tif` → `ctrl.json`、`ctrl.ome.json`、`ctrl.ome.tif.json`）。JSON 顶层为对象，键名大小写不敏感（`physicalsizeX`、`PhysicalSizeXUnit`、`significantbits`、`channels` 等均可）：

| 键（大小写不敏感） | 类型 | 说明 |
| --- | --- | --- |
| `PhysicalSizeX` | 数字，必填，正 | 像素尺寸数值 |
| `PhysicalSizeXUnit` | 字符串，可选 | 默认 µm；`nm`、`µm`、`μm`、`um` 均可 |
| `SignificantBits` | 数字，可选 | 默认 16 |
| `Channels` | 数组，必填非空 | 按 **页序** 对应 TIFF 各页；每项为 `{Name, EmissionWavelength}`（可回退 `ExcitationWavelength`）或纯字符串（只给名字，波长为 `null`） |

JSON 通道数少于页数时多余页忽略并记 warning；页数少于元数据通道数时多余通道按缺失处理并记 warning。

### 2.3 单位换算

| 输入 | 换算到 µm | 说明 |
| --- | --- | --- |
| `nm` | ×0.001 | 不分大小写 |
| `µm` / `μm` / `um` | ×1 | µ(U+00B5)、μ(U+03BC)、ASCII `u`；`micron`/`microns`/`micrometer(s)`/`micrometre(s)` 亦接受 |
| `mm` | ×1000 | 非题面常见值，仅作兼容 |
| 省略或空 | ×1 | 默认 µm，不记 warning |
| 其他（如 `inch`、`cm`） | ×1 | 记 warning：`无法识别的像素尺寸单位 ... 按 µm 处理` |

`pixel_size_um` 保留 9 位小数写入输出；超出题面常见范围 0.065–0.5 µm 时仍按给定值计算并记 warning。

## 3. 输出文件

| 文件 | 说明 |
| --- | --- |
| `figure.svg` | 矢量图；`svg.fonttype='none'`，文字为 `<text>` 元素；图像以原生分辨率 PNG base64 嵌入，外层 `<g clip-path>` 的裁剪矩形等于图像显示框 |
| `figure.pdf` | 矢量 PDF，字体以 TrueType（42）嵌入，无创建/修改时间戳 |
| `figure.png` | 300 dpi 整图索引彩/真彩 PNG，无 Software 文本块 |
| `figure_info.json` | 机器可读显示参数，精确结构见下 |
| `result.json` | 平台约定摘要：`case_id`、`status`、`width_cm`、`outputs`、`figure_info`、`channel_order`、`display_ranges`、`samples`（含 `metadata_source`、`page_index`、`palette_rgb`、`scalebar`）、`warnings`、`notes` |

### 3.1 `figure_info.json` 精确结构

```json
{
  "samples": [
    {
      "name": "Control",
      "pixel_size_um": 0.108,
      "bit_depth": 12,
      "channels": [
        {"name": "DAPI", "display_min": 0, "display_max": 4095},
        {"name": "GFP", "display_min": 47, "display_max": 2033}
      ]
    }
  ]
}
```

- `samples` 与 `figure.json` 的 `samples` 同序；`channels` 与图上列序一致（按发射波长升序，缺失置后）；单通道时也只有该通道。
- `pixel_size_um` 以微米为单位（`108 nm` 写作 `0.108`）；`bit_depth` 来自 `SignificantBits`。
- `display_min`/`display_max` 为**原始灰度值**（整数），与图中线性映射一致；同一通道在所有样品中取值完全相同。JSON 用 UTF-8、`indent=2`、不转义中文、换行 `\n`。

### 3.2 SVG gid 表（`i` 样品 1 起始，`k` 通道列 1 起始）

| gid | 元素 | 数量 |
| --- | --- | --- |
| `img-<i>-<k>` | 通道灰度 `image`（每幅仅一次 `imshow`） | 样品数 × 通道数 |
| `merge-<i>` | Merge `image`（仅通道数 ≥2 时存在） | 通道数 ≥2 时 = 样品数，否则 0 |
| `chlabel-<k>` | 通道列标题 `<text>`，内容为通道名 | 通道数 |
| `chlabel-merge` | Merge 列标题 `<text>`，内容 `Merge` | 通道数 ≥2 时 1 个，否则不存在 |
| `name-<i>` | 行标签 `<text>`，内容为样品名 | 样品数 |
| `scalebar-<i>` | 白色比例尺矩形（`<path>` 填充，无描边），位于该样品第 1 列图像面板内 | 样品数 |
| `scalelabel-<i>` | 比例尺标注 `<text>`，如 `5 µm` / `500 nm`，锚在该矩形右上方 | 样品数 |

全部文字元素数 = 2×样品数 + 通道数 +（通道数 ≥2 时 1），字号均在 6–8 pt（本实现统一 7 pt）。`svg.fonttype='none'` 下文字为真实 `<text>`，可用 `id` 定位并直接编辑。

## 4. 运行环境与 Harbor 流程

- 运行环境只保证 Python 3.10+ 与 matplotlib、numpy、scipy、Pillow；**不得依赖 tifffile、scikit-image**。读取多页 TIFF 用 `PIL.Image.open` + `n_frames` + `seek(i)`；单页直接 `np.asarray(im)`。
- 无外网；单案例运行时间限制（题面 120 s，自造样例实测约 5–6 s）。
- 提交包根目录的 `make_figure.py` 必须自包含：评测器直接运行 `python -X utf8 make_figure.py <输入目录> <输出目录>`，不会调用 AI 现写脚本，也不依赖 `/skills/...` 是否挂载。
- Harbor 对话式流程：读 `/input/task.md`、`/input/case.json`；工作目录 `/app/work`；把最终 `result.json` 写到 `/app/output/result.json` 时保留输入 `case_id` 并补齐 `output_contract` 要求的字段（本包的 `result.json` 已含 `case_id`、`figure_info`、`outputs`、`channel_order`、`display_ranges`、`samples`、`warnings`，缺的字段从 `figure_info.json` 或实际产物补）。
- 输入目录只读；所有写入都发生在输出目录。

## 5. 审计清单（`scripts/audit_figure.py` 检查内容）

1. 文件：五个产物存在且非空；`figure_info.json` 可解析且顶层仅 `samples`（每项仅 `name`、`pixel_size_um`、`bit_depth`、`channels`，通道项仅 `name`、`display_min`、`display_max`，类型正确）。
2. `figure_info.json`：样品名与顺序匹配输入；通道名与列序匹配；同通道跨样品 LUT 相同；LUT 与重新计算一致；`display_min <= 合并中位数`、`display_max >= 合并 p99`、`display_min < display_max`。
3. SVG：必需 gid 齐全且计数正确；`chlabel-k` 文本等于通道名；`chlabel-merge` 为 `Merge`；单通道无 `merge-*`；`name-i` 文本等于样品名；`<text>` 总数等于 2S+K+1（有 Merge 时）；每个 `<text>` 计算字号在 6–8 pt。
4. 图像：每个 `img-*`/`merge-*` 的变换矩阵无旋转、无翻转、横纵等比、宽高比误差 <1%；嵌入 PNG 像素宽 ≥ min(原图宽, 300 dpi × 显示宽)；外层裁剪矩形等于显示框（无裁剪）；嵌入 PNG 纵横比与原图一致。
5. 比例尺：`scalebar-i` 为无描边路径，几何包围盒宽度占图宽 8%–40%，位于该样品第 1 列面板内；`scalelabel-i` 文本匹配 `^数字 (µm|nm)$`（禁止 `um`），数值为 1/2/5×10^n；标注物理长度（换算 µm）与几何长度（像素宽 × 像素尺寸）相对误差 <1%；标注锚点在面板内。
6. 栅格与 PDF：`figure.png` 宽 ≈ `width_cm / 2.54 × 300`（±2.5 px）且 pHYs 为 300 dpi；`figure.pdf` 以 `%PDF-` 开头。
