# 契约：要求 JSON、preflight.json、result.json

本文件是 `graphics-export` 的数据契约，字段语义与题目《S06 规范导出与文件检查》的评测契约一致。

## 1. 要求 JSON（12 个字段）

```json
{
  "journal": "Example Energy Letters",
  "file_name": "Fig2.pdf",
  "format": "PDF",
  "width_mm": 89,
  "max_height_mm": 240,
  "dpi": 300,
  "color_mode": "RGB",
  "compression": null,
  "transparency_allowed": false,
  "fonts": "embed",
  "min_line_width_pt": 0.5,
  "max_file_size_mb": 5
}
```

| 字段 | 取值与含义 | 导出时的处理 |
|---|---|---|
| `journal` | 期刊名（备注，仅记录） | 不参与导出计算 |
| `file_name` | 目标文件名（含扩展名） | 写出到 `<输出目录>/<file_name>`，并写入 preflight 的 `file` |
| `format` | `"TIFF"` / `"PDF"` / `"EPS"` | 决定写出路径；实际格式在写完后重新读取确认，且要求单页 |
| `width_mm` | 目标成图宽度（mm），契约容差 ±0.5 mm | 等比缩放后居中放到宽度精确等于该值的页面（左右留白），闭环复核；内容不裁边 |
| `max_height_mm` | 成图高度上限（mm），保持纵横比 | 先等比缩放到目标宽度；若仍超高，整张图等比缩小并居中于目标宽度页面（不压扁布局） |
| `dpi` | 分辨率（300–1200） | TIFF：按该 dpi 真实渲染并写 dpi 标签；PDF/EPS：内嵌位图重采样到有效分辨率 ≥ 该值 |
| `color_mode` | 仅 TIFF：`"RGB"` / `"CMYK"` / `"Grayscale"` | 白底拼合后转目标色彩模式 |
| `compression` | 仅 TIFF：`"LZW"` 或 `null` | `"LZW"` 走 LZW 降级链；`null` 优先不压缩 |
| `transparency_allowed` | 布尔值 | 为 `false` 时不得有半透明/软蒙版/Alpha；流程始终按白底拼合 `c_out = alpha*c + (1-alpha)*1.0`，因此输出不含 Alpha/软蒙版 |
| `fonts` | 仅 PDF/EPS：`"embed"` 或 `"outline"` | `embed`：嵌入非 Type 3 字体且文字可提取；`outline`：全部文字转曲，无字体、无可提取文字 |
| `min_line_width_pt` | 仅 PDF/EPS：描边线宽下限（pt） | 导出前把所有描边宽度钳制到 ≥ 该值（含 0 宽发丝线、坐标轴、刻度、网格、误差棒、图例框、柱边框、等高线） |
| `max_file_size_mb` | 文件大小上限，1 MB = 1024 × 1024 字节 | 超出时按格式走降级/压缩链；仍超出则如实报告 `file_size_mb` 不通过 |

TIFF 时 `fonts` 与 `min_line_width_pt` 为 `null`；PDF/EPS 时 `color_mode` 与 `compression` 为 `null`。

## 2. 入口与调用

```
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
```

- 作图脚本须定义 `make_figure()`，返回 `matplotlib.figure.Figure`（或带 `.figure` 的对象）；脚本目录会加入 `sys.path`，模块名 `gx_user_figure`。加载脚本与执行 `make_figure()` 期间临时把工作目录切到脚本所在目录、结束后（含异常）恢复，因此脚本可用相对路径读取同目录的数据文件。
- 要求 JSON 以 `utf-8-sig` 读取（容忍 BOM）。
- 退出码：`0` = 已写出图文件、`preflight.json` 与 `result.json`（stdout 打印紧凑的 preflight JSON；即使 `all_pass` 为 `false` 也返回 0，因为导出与实测本身完成）；主写出路径异常时会降级到备用矢量或原生栅格封装并如实标注 `fallback_reason`（栅格降级还会令 `vector` 检查与 `all_pass` 为 `false`），仍返回 0。`2` = 用法错误、要求 JSON 校验失败或作图脚本无法导入/执行 `make_figure()`（stderr 以 `export_artwork: ERROR:` 开头）。
- 校验规则：必含 `file_name`、`format`、`width_mm`、`max_height_mm`、`dpi`、`transparency_allowed`、`max_file_size_mb`；`format` 必须是 TIFF/PDF/EPS；TIFF 需 `color_mode`；PDF/EPS 需 `fonts` 与 `min_line_width_pt`。
- 输出目录不存在会自动创建；目录中写出 `<file_name>`、`preflight.json` 与 `result.json`（已存在则覆盖）。
- 作图脚本在 `make_figure()` 中打印到 stdout 的内容会被重定向到 stderr，保证评测器从 stdout 读到的是单个合法 preflight JSON。
- PDF/EPS 输出为确定性字节：不写当前时间戳、不生成随机文件 ID，同一要求与作图脚本重复运行得到相同文件内容。

## 3. preflight.json

```json
{
  "file": "Fig2.pdf",
  "checks": {
    "format":            {"required": "PDF",    "measured": "PDF",      "pass": true},
    "width_mm":          {"required": 89,       "measured": 88.98,      "pass": true},
    "height_mm":         {"required": "<= 240", "measured": 66.7,       "pass": true},
    "fonts":             {"required": "embed",  "measured": "TrueType", "pass": true},
    "min_line_width_pt": {"required": ">= 0.5", "measured": 0.5,        "pass": true},
    "transparency":      {"required": "none",   "measured": "none",     "pass": true},
    "file_size_mb":      {"required": "<= 5",   "measured": 0.0877,     "pass": true}
  },
  "all_pass": true
}
```

### 必含键名

| 条件 | 必含 `checks` 键 |
|---|---|
| 所有格式 | `format`、`width_mm`、`height_mm`、`file_size_mb` |
| `format == "TIFF"` | `dpi`、`color_mode`；`compression == "LZW"` 时还须 `compression` |
| `format` 为 `"PDF"` / `"EPS"` | `fonts`、`min_line_width_pt`；文件内含嵌入位图时还须 `dpi` |
| `transparency_allowed == false` | `transparency` |

每个检查都是 `{"required", "measured", "pass"}`；`all_pass` 为布尔值且恒等于全部 `pass` 的逻辑与。键顺序固定：`format, width_mm, height_mm`（TIFF：`dpi, color_mode[, compression]`；PDF/EPS：`fonts, min_line_width_pt[, dpi]`）`[transparency], file_size_mb`。

### `measured` 的量测语义

| 键 | 量测方式（详见 `references/measurement.md`） | `pass` 判据 |
|---|---|---|
| `format` | 按文件字节解析出的真实类型 + 页数；多页时 measured 形如 `"PDF/2 pages"` | 类型等于要求且页数为 1 |
| `width_mm` | 页面/图像物理宽度（文件自身元数据换算），保留 2 位小数 | \|measured − required\| ≤ 0.5 mm |
| `height_mm` | 页面/图像物理高度（mm），保留 2 位小数；`required` 为 `"<= N"` | measured ≤ N |
| `dpi`（TIFF） | `min(dpi_x, dpi_y)`，保留 2 位小数 | 两个方向与要求差 ≤ 0.5 |
| `dpi`（PDF/EPS） | 各嵌入位图的 `像素数 ÷ (放置尺寸pt ÷ 72)` 的最小值 | ≥ 要求 dpi |
| `color_mode` | `"RGB"` / `"CMYK"` / `"Grayscale"` | 大小写不敏感相等 |
| `compression` | `"LZW"` 等标签 | 等于 `"LZW"` |
| `fonts`（embed） | 字体类型列表去重后用 `+` 连接（真实字形程序类型，如 `TrueType`、`Type1`；Type0 包装按其 DescendantFonts 报）；无任何文字时为 `"none"` | 存在字体且全部嵌入、无 Type 3、页面有可提取文字；无字体且无文字时视为通过 |
| `fonts`（outline） | 无字体且无可提取文字时为 `"outline"`；否则为字体类型或 `"text-ops"` | 无字体且无可提取文字 |
| `min_line_width_pt` | 文件内所有描边路径（含 0 宽路径）的最小线宽（pt），保留 3 位小数；没有任何描边路径时如实记 `"none"`（不编造数值） | 无描边路径时视为空集通过；否则 ≥ 要求值 |
| `transparency` | TIFF：`"alpha-channel"` / `"none"`；PDF：`"soft-mask"`（图像 SMask）/ `"alpha-state"`（被 `gs` 引用的 /ca 或 /CA < 0.999）/ `"transparency-group"` / `"none"` | 等于 `"none"` |
| `file_size_mb` | 文件字节数 ÷ 1048576，保留 4 位小数；`required` 为 `"<= N"` | 字节数 ≤ N × 1048576 |

`width_mm` / `dpi` 的 `required` 在要求值为整数时输出整数，否则输出数值。

## 4. result.json 约定

`export_artwork.py` 每次成功或降级导出都会在输出目录自动写出 `result.json`；存在 `case.json` 时也可用 `scripts/gx_audit.py assemble <case.json> <preflight.json> <输出目录>` 生成（保留 `case.json` 的全部契约字段）。内容为要求 JSON 的 12 个字段加以下键：

| 键 | 含义 |
|---|---|
| `case_id` | 案例编号（优先取 `case.json`/`req.case_id`，否则取输出文件主名） |
| `file_name` / `file` | 输出文件名 |
| `status` | `"pass"`（`preflight.all_pass` 为真）或 `"fail"` |
| `status_reason` | 一句话原因：`all preflight checks passed` 或 `failed checks: ...` |
| `uncertainty` / `uncertainties` | 字符串列表（两者内容相同）：实测来源、未验证外部软件、失败项、降级原因等 |
| `outputs` / `artifacts` | 产物清单（两者内容相同）：`{"file": 文件名, "preflight": "preflight.json", "result": "result.json"}` |
| `all_pass` / `checks` | 与 `preflight.json` 相同 |

若发生降级，`preflight.json`（及 stdout JSON）可能额外含 `fallback_reason`；栅格降级时 `checks` 额外含 `vector: {"required": "vector artwork (not rasterized)", "measured": "raster-only fallback", "pass": false}` 且 `all_pass` 为 `false`。自动生成与 `assemble` 都不手工编造数值。

## 5. 样例清单（`assets/`，全部为虚构样例）

| 文件 | 说明 |
|---|---|
| `assets/figures/demo_mixed.py` | 混合图稿：折线、填充、误差棒、散点、imshow 位图、文字、图例、网格 |
| `assets/figures/demo_vector.py` | 纯矢量柱状图 + 折线 + 误差棒 |
| `assets/requirements/pdf_embed.json` 等 7 个 | 覆盖 PDF/EPS 的 embed/outline 与 TIFF 的 RGB+LZW / CMYK / Grayscale+LZW |
| `assets/sample_case.json` | 供 `gx_audit.py assemble` 演示的 case.json |

样例数据、期刊名均为虚构，不代表官方评分。
