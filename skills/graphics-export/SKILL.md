---
name: graphics-export
description: "科研绘图规范导出与文件检查（S06）。按 12 字段要求 JSON 把提供 make_figure() 的 matplotlib 作图脚本导出为符合期刊规范的 TIFF/PDF/EPS（物理宽度、高度上限、dpi、RGB/CMYK/Grayscale、LZW、字体嵌入或转曲、最小线宽、透明度白底拼合、文件大小），并基于真实文件实测生成 preflight.json 与 result.json。Use for journal figure export and preflight: spec-compliant TIFF/PDF/EPS export of matplotlib figures, font embedding or outlining, transparency flattening, minimum line width, LZW compression, real-file measurement and verification."
---

# 科研绘图规范导出与文件检查（graphics-export）

## 何时使用

- 给定「要求 JSON（12 字段）+ 定义 `make_figure()` 的 matplotlib 作图脚本」，要求导出 TIFF / PDF / EPS 并给出 `preflight.json`。
- 需要核对某个已导出文件是否符合格式、物理尺寸、dpi、色彩模式、压缩、字体、最小线宽、透明度、文件大小的要求。
- 关键词：投稿图导出、期刊图稿、DPI、LZW、CMYK、字体嵌入、文字转曲、最小线宽、白底拼合、预检、preflight。

不做什么：不做科学数据分析，不改画稿内容；不做需要 Ghostscript / Inkscape / 联网 / LaTeX 的转换；不声称在任何外部软件中验证过。

## 快速开始

在 Skill 包根目录下：

```bash
# 1) 导出 + 实测预检（唯一必需的入口；离线、确定性）
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>

# 2) 查看输出：<输出目录>/<file_name>、<输出目录>/preflight.json 与 <输出目录>/result.json

# 3) 可选复核：用同一套量测函数重新量测文件并对比 preflight（退出码 0 = 一致）
python -X utf8 scripts/gx_audit.py verify <输出目录>/preflight.json <输出目录>/<file_name>

# 4) 可选：单独量测任意 TIFF/PDF/EPS
python -X utf8 scripts/gx_audit.py inspect <文件>

# 5) 生成平台统一约定的 result.json（保留 case.json 契约字段 + case_id/status/uncertainty）
python -X utf8 scripts/gx_audit.py assemble <case.json> <输出目录>/preflight.json <输出目录>
```

`export_artwork.py` 退出码：`0` = 已写出图文件与 `preflight.json`、`result.json`（stdout 为紧凑 preflight JSON；`all_pass` 可能为 `false`，那是对真实文件的如实判定）；主写出路径异常时会降级到备用矢量/原生栅格封装，仍写出可读的 `preflight.json` 与 `result.json` 并在其中如实标注 `fallback_reason`（栅格降级还会失败 `vector` 项），仍退出 0；`2` = 用法错误、要求 JSON 校验失败或作图脚本无法导入/执行（stderr 以 `export_artwork: ERROR:` 开头）。

## 工作流程（每个案例照做）

1. **读要求 JSON**：确认 12 个字段（`journal, file_name, format, width_mm, max_height_mm, dpi, color_mode, compression, transparency_allowed, fonts, min_line_width_pt, max_file_size_mb`）；确认作图脚本定义 `make_figure()` 且能离线运行。
2. **运行** `python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`。脚本内部完成：加载图稿 → 强制安全 rcParams → 白底拼合所有透明度 → 等比校准宽度并遵守高度上限（超高时整张图等比缩小、居中放在宽度精确等于 `width_mm` 的白色页面上，不压扁布局）→ 钳制线宽（含 hatch 线宽）→ 重采样内嵌位图 → 写出目标格式并补齐页面宽度/白底（PDF 清理 `/ExtGState` 资源并把原始内容流 `w` 操作数钳到下限，EPS 把 `setlinewidth` 钳到下限；PDF/EPS 固定元数据时间戳，同输入输出字节一致）→ **重新读取写出的文件实测** → 写 `preflight.json` 与 `result.json` → 若实测超高则再等比缩小重写（最多 4 轮）；写出异常时按「备用矢量路径 → 原生栅格封装 → 失败报告」降级并如实标注。
3. **读 `preflight.json`**：`all_pass` 为 `true` 即全部满足；为 `false` 时按 `references/rules.md` §11 的表逐项排查，并在汇报中如实说明失败项，禁止手改数值或把 `fail` 改成 `pass`。
4. **复核（推荐）**：`scripts/gx_audit.py verify` 重新量测真实文件并核对每个 `measured` 与 `pass`。
5. **result.json**：`export_artwork.py` 已自动写出（12 字段 + `case_id`/`status`/`status_reason`/`uncertainty`/`uncertainties`/`outputs`/`artifacts`/`all_pass`/`checks`）；存在 `case.json` 时也可用 `scripts/gx_audit.py assemble` 重新生成。
6. **汇报**：输出文件名、各项实测值、`all_pass`、未解决项与已知限制。

## 判定规则（要点）

- 预检数值只来自对真实文件的量测；`measured` 的单位与含义见 `references/contract.md`，量测读法与盲区见 `references/measurement.md`。
- 不要绕过 `export_artwork.py` 直接 `fig.savefig`：matplotlib 默认会写 Type 3 字体、保留半透明状态、不校准物理尺寸（对比数据见 `SUBMISSION.md`）。
- `fonts: embed` → 字体嵌入且非 Type 3、文字可提取；`fonts: outline` → 全部转曲、无字体、无可提取文字。两种模式都保持 PDF/EPS 矢量内容不被栅格化。
- `transparency_allowed: false` → 流程始终白底拼合 `c_out = alpha*c + (1-alpha)*1.0`，输出不含 Alpha 通道 / SMask；PDF 资源字典中删除 `/ExtGState` 键且内容流无 `gs` alpha 状态。
- `min_line_width_pt` → 导出前把 Line2D / Patch / Collection 的线宽（含 0 宽发丝线、坐标轴、刻度、网格、误差棒、图例框、柱边框、等高线）与 hatch 线宽钳到 ≥ 该值，并在写出后对 PDF 原始内容流 `w` 操作数与 EPS `setlinewidth` 做同样的下限钳制；真实文件没有任何描边路径时 `measured` 如实记 `"none"`（空集约定，不编造数值），有 0 宽描边路径时如实判不通过。
- `max_height_mm` → 保持版式与纵横比：超过上限时整张图等比缩小，居中放在宽度精确等于 `width_mm` 的白色页面（左右留白）；不压扁坐标轴、不造成标题/图例重叠。
- 内嵌位图：重采样提高像素数以满足「有效 dpi ≥ 要求」；这是像素插值，**不是**恢复原生高分辨率细节，汇报时不得夸大。
- 没有在外部软件（Illustrator、Inkscape、Acrobat、Ghostscript 等）中实际运行，就不得声称「已验证兼容」。

## 调用示例

```bash
cd <skill-package-root>
python -X utf8 export_artwork.py assets/requirements/pdf_embed.json assets/figures/demo_mixed.py out/pdf_embed
python -X utf8 scripts/gx_audit.py verify out/pdf_embed/preflight.json out/pdf_embed/Fig2.pdf
python -X utf8 scripts/gx_audit.py assemble assets/sample_case.json out/pdf_embed/preflight.json out/pdf_embed
```

`assets/` 全部是虚构样例（见 `assets/requirements/*.json` 的 7 个案例与 `assets/sample_case.json`）；`scripts/gx_demo.py table <输出目录>` 可复现 `SUBMISSION.md` 中的对比表（Skill 流程 vs 朴素 `fig.savefig`）。

## 包内文件

| 文件 | 作用 |
|---|---|
| `export_artwork.py` | 评测入口脚本：导出 + 实测 + `preflight.json` + `result.json`（含备用写出路径与失败报告）；自包含（stdlib + matplotlib/numpy/Pillow/PyMuPDF） |
| `references/contract.md` | 要求 JSON、`preflight.json`、`result.json` 的字段契约与 `measured` 语义 |
| `references/rules.md` | 导出流程的处理规则（rcParams、拼合、校准、线宽、重采样、压缩链、转曲、闭环）与失败排查表 |
| `references/measurement.md` | 每种格式每个指标的量测读法与盲区 |
| `scripts/gx_audit.py` | `inspect` / `verify` / `assemble` 审计工具（纯标准库 + export_artwork 的量测函数） |
| `scripts/gx_demo.py` | 自造样例的复现实验：`table` 对比 Skill 流程与朴素保存 |
| `assets/` | 虚构样例图稿与要求 JSON |
| `SUBMISSION.md` | 任务选择、设计说明、实测效果（自造样例，不代表官方评分） |

## 能力边界与限制

- 单案例限时 120 s、离线；只依赖预装的 matplotlib、numpy、Pillow、PyMuPDF（fitz）；不需要 pypdf、Ghostscript、Inkscape。
- EPS 只做文本解析量测，未实际渲染；第三方 EPS 中由过程/循环生成的线宽、字体可能量不到（本包产出的 EPS 结构固定，可完整解析）。
- 内嵌位图受单图 16M 像素预算限制，极高 dpi + 大显示区域时可能达不到要求的有效 dpi，此时如实报 `dpi` 不通过。
- EPS 位图为十六进制 `colorimage`，无压缩（约 6 字节/像素），大位图可能超出 `max_file_size_mb`；此时如实报告并建议改用 PDF 或 TIFF。
- 不做 ICC 色彩管理；CMYK 为 Pillow 直接换算；`text.usetex` 被强制关闭（matplotlib mathtext 正常）。
- 主写出路径异常时的原生栅格封装只用于保证仍能产出可读报告并退出 0：PDF/EPS 会被栅格化，preflight 增加 `vector` 检查并如实判 `false`，同时写入 `fallback_reason`；正常矢量路径不会触发。
- 更细的规则与盲区见 `references/rules.md`、`references/measurement.md`。
