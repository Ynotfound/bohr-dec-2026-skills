# graphics-export 提交说明（S06 规范导出与文件检查）

> 本包 `assets/` 全部是自造的虚构样例（期刊名、图稿、数据均为虚构），下文所有数字都来自本机对这些样例的实测：自造样例，不代表官方评分。未运行官方 playground 或任何官方评测，也未使用官方数据。

## 好任务

**面向的任务**：科研图稿的「规范导出 + 文件实测预检」。输入是「要求 JSON（12 字段：`journal`、`file_name`、`format`、`width_mm`、`max_height_mm`、`dpi`、`color_mode`、`compression`、`transparency_allowed`、`fonts`、`min_line_width_pt`、`max_file_size_mb`）」与「定义 `make_figure()`、返回 matplotlib Figure 的作图脚本」；产出是 `<输出目录>/<file_name>`（真实 TIFF/PDF/EPS，单页，正常路径下 PDF/EPS 矢量内容不栅格化）以及基于真实文件量测自动写出的 `preflight.json`（每项 `required / measured / pass` 与 `all_pass`）和 `result.json`（12 字段 + `case_id` / `status` / `status_reason` / `uncertainty` / `uncertainties` / `outputs` / `artifacts` / `all_pass` / `checks`）。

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
| `scripts/gx_audit.py` | `inspect` 单独量测；`verify` 用同一套量测函数重测并与 preflight 逐项对比（可发现被篡改的 preflight）；`assemble` 生成 `result.json`（导出器已自动写出一份；存在 case.json 时可用它保留 case.json 契约字段并重新生成） |
| `scripts/gx_demo.py` | 可复现实验：`table` 对全部虚构样例跑 Skill 流程与朴素 `savefig` 基线并打印对比表 |
| `assets/` | 2 个虚构作图脚本 + 7 个要求 JSON（PDF/EPS × embed/outline、TIFF RGB+LZW / CMYK / Grayscale+LZW）+ `sample_case.json` |

**主要步骤与判断规则**（`export_artwork.py` 内部）：加载 `make_figure()` → 强制安全 rcParams（`pdf/ps.fonttype=42`、禁 core14 字体与 AFM、禁 usetex、白底不透明、不简化路径）→ 把所有 artist 与位图（含 `AnnotationBbox` 内嵌的 RGBA `OffsetImage` 小图）的半透明按白底拼合 `c_out = alpha*c + (1-alpha)*1.0`（显式 `alpha` 覆盖颜色 alpha；全透明对象保持不绘制）→ 用 Agg tight bbox + 0.04 in（约 1 mm）留白等比校准到 `width_mm`；若超过 `max_height_mm` 则整张图等比缩小、居中放到宽度精确等于 `width_mm` 的白色页面（PDF 改 MediaBox 并平移内容流、EPS 改 BoundingBox 并平移内容、TIFF 用目标像素宽画布居中粘贴），不压扁布局 → PDF/EPS 把所有 Line2D/Patch/Collection 线宽（含 0 宽发丝线与 hatch 线宽）钳到 ≥ `min_line_width_pt` → 内嵌位图重采样到有效 dpi ≥ 要求 → 写出目标格式（PDF embed 清理 matplotlib 的 ExtGState alpha 引用并删除 `/ExtGState` 资源键，同时把原始内容流 `w` 操作数钳到 ≥ `min_line_width_pt`；PDF/EPS 固定元数据时间戳（同输入字节一致）；outline 经 PyMuPDF SVG 转路径后由自带 PDF 1.4 / EPSF-3.0 写入器输出；EPS embed 为 matplotlib PS 后端加页面后处理（含头部补 `%%Pages: 1`）并把 `setlinewidth` 钳到下限）→ **重新读取写出的文件实测**，生成 `preflight.json` 与 `result.json` → 若实测超高则继续等比缩小重写（最多 4 轮）。写出阶段异常时依次降级到备用矢量路径、原生栅格封装或失败报告（仍写出可读 preflight/result 并退出 0；栅格降级额外令 `vector` 检查失败并写 `fallback_reason`）。判定规则全部来自文件：`fonts` 看真实字体类型/嵌入/可提取文字，`transparency` 看图像 SMask、被引用的 `/ca` `/CA`、页面透明组，`dpi` 看位图像素 ÷ 放置尺寸；没有任何描边路径时 `min_line_width_pt` 的 `measured` 如实记 `"none"`，存在 0 宽描边则如实不通过。

**调用与复用**：新案例只需替换要求 JSON 与作图脚本，命令不变：

```bash
python -X utf8 export_artwork.py <要求.json> <作图脚本.py> <输出目录>
python -X utf8 scripts/gx_audit.py verify <输出目录>/preflight.json <输出目录>/<file_name>
python -X utf8 scripts/gx_audit.py assemble <case.json> <输出目录>/preflight.json <输出目录>
```

## 好效果

**验证范围**：只在本机对 `assets/` 的虚构样例、扩展自造样例矩阵与 `repo/tests/test_graphics_export_skill.py`（30 个 unittest 用例，约 130 s）做了实测；未使用官方材料，未运行官方评测；以下全部为自造样例，不代表官方评分。

**1) Skill 流程 vs 朴素 `fig.savefig(dpi=要求值)`**（`scripts/gx_demo.py table`，8 个案例，单案例导出 + 预检 2–12 s）：

| figure / requirement | 朴素保存失败的检查项 | Skill all_pass | width_mm | height_mm | dpi | min_line_width_pt | fonts / color | transparency | file_size_mb |
|---|---|---|---|---|---|---|---|---|---|
| demo_mixed / pdf_embed | width_mm, fonts, min_line_width_pt, dpi, transparency | True | 89 | 72.79 | 606 | 0.5 | TrueType | none | 0.0864 |
| demo_mixed / pdf_outline | width_mm, fonts, min_line_width_pt, dpi, transparency | True | 89 | 72.79 | 606 | 0.5 | outline | none | 0.1371 |
| demo_mixed / eps_embed | width_mm, fonts, min_line_width_pt | True | 120 | 89.43 | 303 | 0.75 | TrueType | none | 0.6607 |
| demo_mixed / eps_outline | width_mm, fonts, min_line_width_pt | True | 120 | 89.43 | 303 | 0.75 | outline | none | 0.7063 |
| demo_mixed / tiff_lzw_rgb | width_mm, compression, transparency | True | 88.98 | 72.47 | 300 | n/a | RGB | none | 0.1217 |
| demo_mixed / tiff_cmyk | width_mm, color_mode | True | 88.98 | 72.47 | 300 | n/a | CMYK | allowed | 3.4321 |
| demo_mixed / tiff_gray_lzw | width_mm, color_mode, compression, transparency, file_size_mb | True | 60 | 49.33 | 450 | n/a | Grayscale | none | 0.0315 |
| demo_vector / pdf_embed | width_mm, fonts, min_line_width_pt, transparency | True | 89 | 59.05 | n/a | 0.5 | TrueType | none | 0.0107 |

要点：8 个案例 Skill 全部 `all_pass=True`；PDF/EPS 页面宽度经居中合成精确等于 89 / 120 mm；朴素保存每例失败 2–5 项（PDF 默认 Type 3 字体、保留 alpha 状态、线宽未钳制、内嵌位图有效 dpi 远低于要求；宽度是画布尺寸而非成图尺寸；TIFF 为 RGBA 无 LZW、未转色彩模式；450 dpi 灰度样例体积超 5 MB）。`demo_vector` 是纯矢量页，preflight 正确地不输出 `dpi` 键。导出后 PDF 在 72/100 dpi 栅格化检查四边均有白边（72 dpi ≥2 px、100 dpi ≥3 px），内容不被裁切；位图有效 dpi 仍 ≥ 要求值。

**1b) 严格解析与确定性复核**（自造压力样例，非官方）：PDF embed 用 pypdf 严格模式读取，提取文字 516 字符、资源字典无 `/ExtGState`、原始内容流 `w` 操作数最小值 0.5 pt（要求 0.5）、`/CreationDate` 为空、无 `fitz: replace me!` 占位文本；同一要求与脚本连续两次导出的 PDF 与 EPS 字节完全相同（sha256 一致）；EPS 头部 `%%CreationDate` 固定为 `Thu Jan 01 00:00:00 1970`。作图脚本用相对路径读取同目录 `data.txt` 也能从包外 cwd 正常导出。

**1c) 扩展复杂自造样例矩阵**（23 个案例，全部自造样例，不代表官方评分）：覆盖 2×2 组合图（pcolormesh+contour+clabel+colorbar、violin+box、stackplot+hatch、quiver）、极坐标、3D 曲面+流线、serif/STIX 多字体、带框 `AnnotationBbox` 内嵌 RGBA `OffsetImage`、半透明 Patch/Text、1200 dpi、`min_line_width_pt=1.0`、文件名含空格与括号、89 mm 高度上限与 180 mm@600 dpi 大图；23 个案例导出 rc=0 且 stdout 与 `preflight.json` 一致，22 个通过独立复核（PDF 用 PyMuPDF 栅格化查四边留白/墨量/SMask/字体文字/线宽/位图 dpi，EPS 文本解析 DSC/字体/线宽，TIFF 查帧数/模式/dpi/压缩/alpha）。修复前该矩阵有 8 个问题（6 个 PDF 边缘贴边/裁切、1 个 RGBA OffsetImage 留下 `/SMask` 且 preflight `transparency` 不通过、1 个下述 TIFF 压缩取舍）；修复后前两类清零：72 dpi 四边白边 ≥2 px、100 dpi 约 3–5 px，RGBA OffsetImage 案例 PDF 无 `/SMask` 且 `all_pass=true`，EPS 头部补齐 `%%Pages: 1`。唯一未标 OK 的是 `compression=null` 且未压缩体积超过 `max_file_size_mb` 的 TIFF：导出器为守住体积上限回退到 LZW（见限制）。

**2) 测试用例覆盖**（`python -B -X utf8 -m unittest discover -s tests -p `test_graphics_export_skill.py`，30 个用例全部通过，约 130 s）：包结构与文本卫生（文件数/大小/无禁用扩展名/UTF-8 无 BOM）；SKILL.md YAML frontmatter 用 `yaml.safe_load` 严格解析（description 带冒号故用双引号包裹）与文档契约；要求 JSON 12 字段校验；CLI 用法与要求校验错误（退出码 2、无 preflight 残留）、作图脚本异常；全部导出子进程都从包外临时 cwd 调用，验证入口自包含；PDF embed（Type0 嵌入、文字可提取、矢量绘图项、位图 dpi ≥ 600、透明 none）；PDF outline（无字体、无可提取文字、仍为矢量 + 位图）；embed 与 outline 两种 PDF 用 PyMuPDF 栅格化逐像素对比（100 dpi 抽样不匹配 < 3%，自测约 0.1%）；EPS embed（`/FontType 42` + `/sfnts`、文字操作符、`%%HiResBoundingBox`、位图 dpi 303）；EPS outline（无字体、无文字操作符、`colorimage` 矩阵与位图 dpi）；TIFF 三种模式（Pillow 直接读标签：300 dpi RGB LZW、300 dpi CMYK raw、450 dpi 灰度 LZW，四角为白底无 alpha）；高度上限 45 mm 的 PDF embed、PDF outline 与 EPS embed 样例（均 `all_pass`：宽度仍为 89 / 120 mm、高度 ≤ 45 mm、渲染验证左右白边且内容居中、纵横比保持）；hatch 线宽 0.2 pt 且 `make_figure()` 向 stdout 打印噪声的 PDF/EPS 样例（导出仍全过、stdout 为单个合法 JSON、噪声只在 stderr、min_line_width_pt ≥ 要求）；白底拼合公式（显式 `alpha` 覆盖颜色 alpha、`edgecolor='none'` 的透明颜色不被“复活”）与半透明描边叠加半透明填充的边界差异检查；无描边时 `min_line_width_pt` 如实报 `"none"`、0 宽描边如实不通过；每个成功样例都自动生成 `result.json` 且字段/状态与 preflight 一致；同一实现随要求变化（PDF embed/outline 字体、TIFF RGB/CMYK/Grayscale、300/450 dpi 等）输出文件与 preflight 实测值确实变化；降级写出（monkeypatch 让 outline 失败→embed 备用并如实 fonts fail；再让 embed 也失败→原生栅格封装，`vector` 检查失败、`all_pass=false`、仍退出 0 并有可读 preflight/result）；`gx_audit.py verify` 通过真实 preflight、拒绝被篡改的 measured/pass、`assemble` 生成 result.json；PDF embed 额外断言原始字节不含 `/ExtGState`、`fitz: replace me`、`/SMask`，内容流 `w` 操作数最小值 ≥ 要求且嵌入字体为 TrueType，PDF 元数据 `creationDate` 为空；EPS embed 断言固定 `%%CreationDate`；result.json 断言含 `status_reason`、`uncertainties`、`outputs.result` 与 `artifacts`；新增作图脚本用相对路径读同目录数据文件、以及 PDF/EPS 两次保存字节一致的确定性用例；新增回归用例断言 demo PDF 在 72/100 dpi 四边白边 ≥2 px、EPS embed 头部含 `%%Pages: 1`、带边框的 RGBA `OffsetImage` 内嵌小图导出 PDF/EPS 均 `all_pass` 且 PDF 无 `/SMask`、`/ExtGState` 并保留彩色像素；朴素基线确实失败。

**3) 仍会失败或有限制的情况（如实说明）**：

- EPS 里的位图是十六进制 `colorimage`（约 6 字节/像素、无压缩）：大位图在 EPS 里可能超出 `max_file_size_mb`，此时 `file_size_mb` 如实判 `false`；建议改 PDF 或 TIFF（本包不自动换格式）。
- 单个内嵌位图有 16M 像素预算：显示区域很大又要求很高 dpi 时可能达不到要求的有效 dpi，`dpi` 如实判 `false`。
- EPS 量测只解析 PostScript 文本，未实际渲染（本机无 Ghostscript）；第三方 EPS 中由过程/循环生成的线宽、字体可能量不到；本包产出的 EPS 结构固定，可完整解析。
- 未在 Illustrator、Inkscape、Acrobat、Ghostscript 等外部软件中运行验证；PDF 已用 PyMuPDF 解析并栅格化自检、另用 pypdf 严格模式核验资源与文字，EPS 仅文本解析。
- 主写出路径失败时的原生栅格 PDF/EPS 封装仅用于保证报告可读与退出 0：该文件已栅格化，preflight 会新增 `vector` 检查（`pass: false`）与 `fallback_reason`，不会伪装成通过的矢量文件。
- TIFF 要求 `compression=null` 且未压缩体积超过 `max_file_size_mb` 时：先写 raw，超限后按体积降级链改用 LZW/deflate（必要时量化）以满足体积上限；此时 TIFF 标签实测为 LZW，preflight 因要求为 null 不输出 `compression` 键。
- 作图脚本若指定环境未安装的字体或缺少字形（如中文），matplotlib 会告警并可能缺字；本包不打包字体文件，默认使用 matplotlib 自带的 DejaVu/STIX（embed 以 TrueType 子集嵌入，outline 转路径）。
- 不做 ICC 色彩管理（CMYK 为 Pillow 直接换算）；`text.usetex` 被强制关闭。
