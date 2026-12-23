# Graphics Microscopy · 荧光显微组图与比例尺

[作品目录](https://github.com/Ynotfound/bohr-dec-2026-skills/tree/main/skills/graphics-microscopy) · [SKILL.md](SKILL.md) · [规则与算法](references/rules.md) · [契约与字段](references/contract.md)

## 好任务

论文里的多通道荧光显微图通常由几件事组成：多个样品各有多页 16 位灰度 TIFF，一页一个通道，页顺序未必和通道顺序一致；元数据在 TIFF 的 OME-XML（tag 270）或同名 JSON 里，单位、位深、键名大小写各不相同；最终要排成"一行一样品、一列一通道、末列 Merge"的组图，所有文字 6–8 pt，图像不裁剪不变形，同通道跨样品用同一显示范围，伪彩按波长阈值合成，每个样品还要有一条按自身像素尺寸精确换算的 1/2/5 整值比例尺。

平台评测器会直接提交包内运行 `python -X utf8 make_figure.py <输入目录> <输出目录>`，要求产出 `figure.svg`（`svg.fonttype='none'`，文字可编辑，带规定 gid）、`figure.pdf`、`figure.png`（300 dpi）和精确结构的 `figure_info.json`；环境只预装 matplotlib/numpy/scipy/Pillow，没有 tifffile 和 scikit-image。

本 Skill 面向这一整套"读元数据 → 对齐页与通道 → 共用显示范围 → 渲染与标注 → 自检"环节；不处理从像素做生物学推断，也不处理需要多 Z/T 平面或配准的去卷积、最大投影。

## 好作品

**分工。** 根目录 `make_figure.py` 是自包含评测入口（仅依赖 numpy、Pillow、matplotlib），负责解析元数据、计算统一 LUT、渲染与写出四个产物及 `result.json` 摘要。`references/rules.md` 给出单位换算、TiffData 页映射、直方图百分位与 LUT 公式、伪彩阈值、比例尺选择与绘制几何、版面几何、确定性设置与 warning 清单；`references/contract.md` 给出输入/输出字段、`figure_info.json` 精确结构、SVG gid 表、CLI 退出码、Harbor 流程与审计清单。`scripts/audit_figure.py` 独立复核产物（不改文件）；`scripts/make_demo_case.py` 从 `assets/demo_case.json`（**虚构合成样例**）生成输入并打印"朴素做法 vs 本方法"对照。测试 `tests/test_graphics_microscopy_skill.py` 共 24 项。

**主要步骤与判断规则。** 元数据优先读 OME-XML：`Pixels` 的 `PhysicalSizeX`/`PhysicalSizeXUnit`（默认 µm，兼容 `&#181;`/`&#x3BC;` 实体）、`SignificantBits`（默认 16）、`Channel` 的 `Name`/`EmissionWavelength`（缺失回退 `ExcitationWavelength`），页↔通道按 `TiffData` 的 `IFD`/`FirstC`/`PlaneCount` 映射（支持单 `TiffData` 省略 `PlaneCount` 的顺序特例），否则回退同名 JSON（剥 `.ome.tiff`/`.ome.tif`/`.tiff`/`.tif`/`.ome` 后缀候选，键名大小写不敏感，`Channels` 按页序）。通道列按（波长缺失置后，发射波长升序，首次出现序）排列；伪彩 `<490 nm` 蓝、`490–560` 绿、`560–640` 品红、`≥640` 或缺失灰白。显示范围：每通道把所有含该通道的样品直方图合并，用与 `numpy.percentile(..., method='linear')` 等价的精确百分位，取 `display_min = max(0, floor(p1))`、`display_max = min(max(2^bits-1, 观测最大值), ceil(p99.5)+1)`，并保证 `dmin ≤ 中位数`、`dmax ≥ p99`、`dmin < dmax`；同通道所有样品共用同一对值。比例尺：物理图宽 = 像素宽 × 像素尺寸，在 1/2/5×10^n 中选占图宽 8%–40% 且最接近 20% 的长度，`≥1 µm` 用 µm、否则用 nm（如 `500 nm`，不写 `um`）；无描边白矩形条，标签在条右上方，位于该样品第 1 列面板内。版面用实测字体宽度（`TextPath`）定行标签栏，`fig.add_axes` 精确放置 + `set_aspect('equal')` + 隐藏刻度，`imshow(..., interpolation='none')` 单次绘制，`clip_on=True`；固定 `svg.hashsalt`、关闭时间戳元数据，跨进程字节级确定。

**调用与复用。** 新案例直接 `python -X utf8 make_figure.py <输入目录> <输出目录>`，随后 `python -B scripts/audit_figure.py <输入目录> <输出目录>` 复核（退出码 0 才算通过），Harbor 流程再把 `result.json` 落到 `/app/output/result.json` 并补齐 `output_contract` 字段。`audit_figure.py` 也可在评测/答辩中作为独立检查器。`assets/demo_case.json` 为标注"虚构"的自造样例。

## 好效果

以下数字全部来自本机实际运行自造虚构样例（**自造样例，不代表官方评分**；未使用官方案例或预写答案）：

1. 审计：虚构样例（17.1 cm，2 样品 × 4 通道，Control 为 108 nm/12 位 OME-XML，siRNA 为 0.16 µm/16 位 mixed-case JSON，页序 GFP/Cy5/DAPI/Cy3 故意打乱）运行 `audit_figure.py` 共 156 项检查、0 失败：`figure_info.json` 结构与 LUT 约束、SVG gid（img 8、merge 2、chlabel 5、name 2、scalebar 2、scalelabel 2）、9 个可编辑 text、字号 7 pt、无裁剪/均匀缩放、嵌入分辨率、比例尺几何全部通过。两行比例尺都选 `5 µm`，占面板宽 24.11% 与 16.28%，标注物理长度与图中几何长度相对误差最大 7.4e-7（<1%）。产物体积：SVG 550,798 B、PDF 345,811 B、PNG 581,062 B（2019×648，300 dpi）、figure_info.json 1,091 B、result.json 4,780 B；`warnings` 为空。整次运行约 5–6 s（题面限时 120 s）。
2. 对照（同一虚构输入；朴素做法 = 按页序直接当通道、逐样品各自算显示范围、把原始灰度按 0..255 截断、比例尺固定 20 µm 画在图宽 25% 处或把 10 px 当 10 µm；本方法 = 按通道名映射、跨样品共享 LUT、1/2/5 整值比例尺）：

| 指标（虚构样例） | 朴素做法 | 本方法（实测） |
| --- | ---: | ---: |
| 通道格与页对应错误数（共 8 格） | 4（Control 0/4、siRNA 4/4） | 0 |
| 跨样品 LUT 不一致的通道数（共 4） | 4 | 0 |
| 同通道跨样品 LUT 跨度最大相对差 | 37.89%（Cy5：Control [0,1557] vs siRNA [0,967]） | 0 |
| 按 0..255 截断时被截断像素比例 | Control 62.65% / siRNA 65.26% | 共享 LUT 下各通道被裁到显示范围外的比例 0.06%–1.49% |
| 比例尺标注相对误差（固定 20 µm @ 25% 图宽） | Control 285.8% / siRNA 160.4% | 7.4e-7 / 7.1e-7 |
| 比例尺标注相对误差（10 px 当 10 µm） | Control 825.9% / siRNA 525.0% | 同上 |
| 嵌图与线性映射的逐像素最大差 | — | 灰度 1.853/255（8 面板）、Merge 1.0/255（2 面板） |

最后一行差异来自 matplotlib `gray` colormap 的 256 级量化与 8 位截断（探针确认 `cmap` 输出 33.0 但 `astype(uint8)` 得 32），不是线性映射错误；`figure_info.json` 记录的是精确 LUT 参数。

3. 回归测试：`python -B -m unittest discover -s tests -p test_graphics_microscopy_skill.py -v` 共 24 项全部通过（约 7 s），覆盖单位换算与未知单位 warning、OME-XML 默认值/实体与 `TiffData` 置换、同名 JSON 大小写不敏感与字符串通道、后缀候选与路径解析、通道排序、直方图百分位与 `numpy` 一致性、LUT 约束与常量/全零/低位深边界、伪彩阈值、比例尺 1/2/5 与 8%–40% 全组合、`500 nm` 标注、2 样品 3 通道端到端（结构/顺序/页映射/共用 LUT/SVG gid/文字数/字号/无旋转缩放/PNG 300 dpi/PDF/审计）、单通道无 Merge 与 8.3 cm、4 样品 8.3 cm（含 `500 nm` 标签）、两次运行 5 个产物逐字节一致、嵌入 PNG 灰度与 Merge 逐像素误差 ≤2.5/255 及方向校验、虚构样例报告、6 类输入错误退出码 2 与合法输入退出码 0、篡改 `figure_info.json` 与 SVG 文字/比例尺标注被审计检出。

复现命令（普通环境把 `S` 指向本目录）：

```sh
S=/skills/graphics-microscopy
python -X utf8 "$S/make_figure.py" /input /app/output
python -B "$S/scripts/audit_figure.py" /input /app/output
python -B "$S/scripts/make_demo_case.py" --report /tmp/micro-demo
```

**仍会失败或有限制的情况**：嵌入 SVG/PNG 的灰度经 matplotlib 256 级 colormap 量化，与 float32 线性映射最多差约 1.85/255，逐像素比对需留 ≥2.5/255 容差；仅支持题面范围的多通道单平面 16 位（兼容 8/12 位 `SignificantBits`）灰度 TIFF，多 Z/T 平面需输入预先给出单层；样品名极长或图像纵横比极端时版面会压缩或改竖排行标签，可能拥挤但不裁剪不变形；像素尺寸超出 0.065–0.5 µm 或样品数多于 4 时仍照常绘制并记 warning，未针对这些越界输入优化；所有验证只反映虚构自造样例，没有据此推断在官方隐藏案例上的得分。
