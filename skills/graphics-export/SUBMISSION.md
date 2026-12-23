# graphics-export 提交说明（S06 规范导出与文件检查）

> 本包 `assets/` 全部是自造的虚构样例（期刊名、图稿、数据均为虚构），下文所有数字都来自本机对这些样例的实测：自造样例，不代表官方评分。未运行官方 playground 或任何官方评测，也未使用官方数据。

## 好任务

**面向的任务**：科研图稿的「规范导出 + 文件实测预检」。输入是「要求 JSON（12 字段：`journal`、`file_name`、`format`、`width_mm`、`max_height_mm`、`dpi`、`color_mode`、`compression`、`transparency_allowed`、`fonts`、`min_line_width_pt`、`max_file_size_mb`）」与「定义 `make_figure()`、返回 matplotlib Figure 的作图脚本」；产出是 `<输出目录>/<file_name>`（真实 TIFF/PDF/EPS，单页，PDF/EPS 矢量内容不栅格化）以及基于真实文件量测的 `preflight.json`（每项 `required / measured / pass` 与 `all_pass`）；平台测试时再由 AI 用随包脚本生成符合平台统一约定的 `result.json`。

**适用对象与场景**：投稿前按期刊要求导出图稿（mm 级物理宽度、高度上限、300–1200 dpi、RGB/CMYK/Grayscale、LZW、字体嵌入或文字转曲、最小线宽、禁用半透明、体积上限）；以及对已导出的 TIFF/PDF/EPS 做独立复核（`scripts/gx_audit.py verify`）。

**明确不处理**：不重画图、不改数据与标注；不做需要 Ghostscript / Inkscape / 联网 / LaTeX 的转换；不声称在任何外部软件中验证过兼容性；不把插值放大说成恢复原生高分辨率细节。

**为什么值得做**：matplotlib 直接 `savefig` 的默认输出在字体（Type 3）、半透明（ExtGState/SMask）、物理尺寸、线宽、内嵌位图有效 dpi 上系统性不合规，而这些在作图软件预览里看不出来；预检又必须来自真实文件而不是导出参数。把导出变换与实测做成确定性脚本和明确规则，AI 按固定步骤调用即可稳定复现，也能如实报告无法满足的项。

## 好作品

**分工**：

| 文件 | 分工 |
|---|---|
| `SKILL.md` | 入口：触发条件、快速开始命令、每案例工作流程、判定要点、能力边界；YAML frontmatter 含 `name` 与中英文 `description` |
| `export_artwork.py` | 评测入口（包根目录，自包含）：`python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>`；依赖仅 stdlib + matplotlib/numpy/Pillow/PyMuPDF |
| `references/contract.md` | 要求 JSON 字段语义、`preflight.json` 必含键与 `measured` 语义、`result.json` 约定、样例清单 |
| `references/rules.md` | 处理规则：强制 rcParams、白底拼合、尺寸校准与闭环、线宽钳制、位图重采样、TIFF 压缩降级链、PDF/EPS embed 与 outline 路径、诚实规则、失败项排查表 |
| `references/measurement.md` | 每个指标从文件里怎么读出来、各格式量测盲区、不量测的内容 |
| `scripts/gx_audit.py` | `inspect` 单独量测；`verify` 用同一套量测函数重测并与 preflight 逐项对比（可发现被篡改的 preflight）；`assemble` 生成 `result.json`（保留 case.json 契约字段 + `case_id` + `status` + `uncertainty`） |
| `scripts/gx_demo.py` | 可复现实验：`table` 对全部虚构样例跑 Skill 流程与朴素 `savefig` 基线并打印对比表 |
| `assets/` | 2 个虚构作图脚本 + 7 个要求 JSON（PDF/EPS × embed/outline、TIFF RGB+LZW / CMYK / Grayscale+LZW）+ `sample_case.json` |

**主要步骤与判断规则**（`export_artwork.py` 内部）：加载 `make_figure()` → 强制安全 rcParams（`pdf/ps.fonttype=42`、禁 core14 字体与 AFM、禁 usetex、白底不透明、不简化路径）→ 把所有 artist 与位图的半透明按白底拼合 `c_out = alpha*c + (1-alpha)*1.0`（有效 alpha 与 matplotlib 渲染一致：显式 `alpha` 覆盖颜色 alpha；全透明对象保持不绘制）→ 用 Agg tight bbox + 0.012 in 留白等比校准到 `width_mm`（超高则压缩画布高度重排）→ PDF/EPS 把所有 Line2D/Patch/Collection 线宽（含 0 宽发丝线）钳到 ≥ `min_line_width_pt` → 内嵌位图重采样到有效 dpi ≥ 要求 → 写出目标格式（PDF embed 另剥离 matplotlib 的 ExtGState alpha 引用；outline 经 PyMuPDF SVG 转路径后由自带 PDF 1.4 / EPSF-3.0 写入器输出）→ **重新读取写出的文件实测**并生成 `preflight.json` → 若实测宽度偏差 > 0.2 mm 或超高，则按实测比例修正重写（最多 4 轮）。判定规则全部来自文件：例如 `fonts` 看真实字体类型/嵌入/可提取文字，`transparency` 看图像 SMask、被引用的 `/ca` `/CA`、页面透明组，`dpi` 看位图像素 ÷ 放置尺寸。

**调用与复用**：新案例只需替换要求 JSON 与作图脚本，命令不变：

```bash
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
python -X utf8 scripts/gx_audit.py verify <输出目录>/preflight.json <输出目录>/<file_name>
python -X utf8 scripts/gx_audit.py assemble <case.json> <输出目录>/preflight.json <输出目录>
```

## 好效果

**验证范围**：只在本机对 `assets/` 的虚构样例与 `repo/tests/test_graphics_export_skill.py`（20 个 unittest 用例）做了实测；未使用官方材料，未运行官方评测。

**1) Skill 流程 vs 朴素 `fig.savefig(dpi=要求值)`**（`scripts/gx_demo.py table`，8 个案例，总耗时约 70 s，单案例导出 + 预检 2–12 s）：

| figure / requirement | 朴素保存失败的检查项 | Skill all_pass | width_mm | height_mm | dpi | min_line_width_pt | fonts / color | transparency | file_size_mb |
|---|---|---|---|---|---|---|---|---|---|
| demo_mixed / pdf_embed | width_mm, fonts, min_line_width_pt, dpi, transparency | True | 88.95 | 72.32 | 606 | 0.5 | Type0 | none | 0.0877 |
| demo_mixed / pdf_outline | width_mm, fonts, min_line_width_pt, dpi, transparency | True | 88.95 | 72.32 | 606 | 0.5 | outline | none | 0.1396 |
| demo_mixed / eps_embed | width_mm, fonts, min_line_width_pt | True | 120.06 | 89.6 | 303 | 0.75 | TrueType | none | 0.7357 |
| demo_mixed / eps_outline | width_mm, fonts, min_line_width_pt | True | 120.06 | 89.6 | 303 | 0.75 | outline | none | 0.7813 |
| demo_mixed / tiff_lzw_rgb | width_mm, compression, transparency | True | 88.98 | 72.05 | 300 | n/a | RGB | none | 0.1234 |
| demo_mixed / tiff_cmyk | width_mm, color_mode | True | 88.98 | 72.05 | 300 | n/a | CMYK | allowed | 3.4121 |
| demo_mixed / tiff_gray_lzw | width_mm, color_mode, compression, transparency, file_size_mb | True | 60.06 | 48.94 | 450 | n/a | Grayscale | none | 0.0326 |
| demo_vector / pdf_embed | width_mm, fonts, min_line_width_pt, transparency | True | 88.99 | 58.44 | n/a | 0.5 | Type0 | none | 0.0109 |

要点：8 个案例 Skill 全部 `all_pass=True`；朴素保存每例失败 2–5 项（PDF 默认 Type 3 字体、保留 alpha 状态、线宽未钳制、内嵌位图有效 dpi 远低于要求；宽度是画布尺寸而非成图尺寸；TIFF 为 RGBA 无 LZW、未转色彩模式；450 dpi 灰度样例体积超 5 MB）。`demo_vector` 是纯矢量页，preflight 正确地不输出 `dpi` 键。

**2) 测试用例覆盖**（`python -B -X utf8 -m unittest discover -s tests -p test_graphics_export_skill.py`，20 个用例全部通过，约 60 s）：包结构与文本卫生（文件数/大小/无禁用扩展名/UTF-8 无 BOM）；SKILL.md frontmatter 与文档契约；要求 JSON 12 字段校验；CLI 用法与要求校验错误（退出码 2、无 preflight 残留）、作图脚本异常；PDF embed（Type0 嵌入、文字可提取、矢量绘图项、位图 dpi ≥ 600、透明 none）；PDF outline（无字体、无可提取文字、仍为矢量 + 位图）；embed 与 outline 两种 PDF 用 PyMuPDF 栅格化逐像素对比（100 dpi 抽样不匹配 < 3%，120 dpi 自测约 0.1%）；EPS embed（`/FontType 42` + `/sfnts`、文字操作符、`%%HiResBoundingBox`、位图 dpi 303）；EPS outline（无字体、无文字操作符、`colorimage` 矩阵与位图 dpi）；TIFF 三种模式（Pillow 直接读标签：300 dpi RGB LZW、300 dpi CMYK raw、450 dpi 灰度 LZW，四角为白底无 alpha）；宽度达标但高度上限 45 mm 的纯矢量 PDF（被压缩到 ≤ 45 mm 且宽度仍 88.99 mm）；白底拼合公式（显式 `alpha` 覆盖颜色 alpha、`edgecolor='none'` 的透明颜色不被“复活”）与「半透明图元互不重叠且无描边叠加时，拼合后重新渲染与原图逐像素最大差 ≤ 1/255；半透明描边叠加半透明填充（如默认 linewidth 的 fill_between）时差异只在形状边界（< 5% 像素，最大 ≤ 45/255）」；`gx_audit.py verify` 通过真实 preflight、拒绝被篡改的 measured/pass、`assemble` 生成 result.json；朴素基线确实失败。

**3) 仍会失败或有限制的情况（如实说明）**：

- EPS 里的位图是十六进制 `colorimage`（约 6 字节/像素、无压缩）：大位图在 EPS 里可能超出 `max_file_size_mb`，此时 `file_size_mb` 如实判 `false`；建议改 PDF 或 TIFF（本包不自动换格式）。
- 单个内嵌位图有 16M 像素预算：显示区域很大又要求很高 dpi 时可能达不到要求的有效 dpi，`dpi` 如实判 `false`。
- EPS 量测只解析 PostScript 文本，未实际渲染（本机无 Ghostscript）；第三方 EPS 中由过程/循环生成的线宽、字体可能量不到；本包产出的 EPS 结构固定，可完整解析。
- 未在 Illustrator、Inkscape、Acrobat、Ghostscript 等外部软件中运行验证；PDF 已用 PyMuPDF 解析并栅格化自检，EPS 仅文本解析。
- 不做 ICC 色彩管理（CMYK 为 Pillow 直接换算）；`text.usetex` 被强制关闭。
