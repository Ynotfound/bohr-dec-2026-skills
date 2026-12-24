---
name: graphics-counts
description: "按 design.json 对生物实验原始长表做样本汇总、技术重复聚合、配对个体剔除，计算线性或对数口径的均值与 SD、SEM 或 95% CI 误差线，并生成带 pts/mean/err/pair gid 的 figure.svg、600 dpi figure.png 与一致的英文 caption.txt。适用于实验样本计数、误差线统计作图与图注生成，尤其是技术重复与独立个体区分、配对缺失剔除、线性/对数中心值口径等场景。Use for biological replicate sample counts, technical-replicate aggregation, paired exclusion, arithmetic or geometric mean, SD/SEM/95% CI error bars, SVG/PNG figures with gid prefixes, and English captions."
---

# Sample Counts and Error Bars · 生物实验样本计数与误差线

把原始实验长表按 `design.json` 汇总为独立生物学个体层级，输出可复算的统计图与英文图注。所有统计口径由输入给定，不自行选择检验方法，不计算 p 值，不推导新结论。脚本离线、确定性运行；统计与审计只用 Python 标准库，绘图使用评测环境预装的 `matplotlib`。

## 何时使用

- 输入为 `raw.csv`（长表，UTF-8，可能含 BOM、空白、缺失标记、科学计数法）与 `design.json`（列映射、组顺序、配对开关、误差线类型、线性/对数口径、纵轴标题、生物学单位、图宽）。
- 需要生成 `figure.svg`（`svg.fonttype = 'none'`）、`figure.png`（600 dpi）和英文 `caption.txt`；评测器会直接查找并执行 `python -X utf8 make_plot.py <raw.csv> <design.json> <输出目录>`。
- 不处理：显著性检验或 p 值、非长表数据（宽表/图片）、自行挑选统计方法、没有 `design.json` 的自由绘图。

## 1. 先读实际材料

先打开本轮提供的题面、`/input/case.json`（若有）与输入文件本身，确认：

1. `columns` 中 `group`、`unit`、`value` 对应的真实列名，`technical` 是否存在（`null` 表示无技术重复）；兼容常见别名（`errorbar`/`error`，`STD`/`STDEV`/`SE`/`95% CI`/`95% confidence interval`，`lin`/`logarithmic`/`log10`/`log_scale`，`ylabel`、`figure_width_cm`，`technical` 为空串或 `"null"` 视为无技术重复）。
2. `groups` 的固定从左到右顺序；不在列表内的组必须剔除。
3. `paired`、`error_bar`（`SD` / `SEM` / `CI95`）、`scale`（`linear` / `log`）、`y_label`、`unit_name`、`width_cm`。
4. 规则与边界见 [references/contract.md](references/contract.md) 和 [references/statistics.md](references/statistics.md)。

如材料与题面冲突，以本轮题面和实际输入文件为准，并在结果中如实记录不确定项。

## 2. 直接运行脚本（不要在运行时现写绘图脚本）

```sh
S=/skills/weekly-skill
python -X utf8 "$S/make_plot.py" /input/raw.csv /input/design.json /app/output
python -X utf8 "$S/scripts/audit.py" /input/raw.csv /input/design.json /app/output
python -X utf8 "$S/scripts/plot_core.py" /input/raw.csv /input/design.json
```

普通环境把 `S` 指向本 Skill 目录。`make_plot.py` 位于包根目录，会导入同级 `scripts/plot_core.py`（解析、统计、图注）与 `scripts/render_mpl.py`（matplotlib 排版与自适应布局）。成功时退出码 0，标准输出打印 JSON 摘要（各组 `n`、`mean`、`err`、`excluded_units`、`dropped` 计数）；退出码 2 表示参数、设计或输入错误（含非 UTF-8 文件），标准错误有可读说明且不打印 Traceback；退出码 1 表示渲染/落盘错误。

工作流：

1. **解析**：UTF-8（含 BOM）读取，表头与字段两端去空白；缺值（空、`NA`、`nan`、`null`、`none`、`.`、`-`）与非法数值跳过并计数；兼容 Unicode 负号（−）与千分位写法（`1,234.5`）；表头仅一列且含 `;` 或制表符时自动切换分隔符；`scale="log"` 时非正数不能取对数，同样跳过并计入 `nonpositive_log`。
2. **聚合技术重复**：按 `(group, unit)` 把同一独立个体的技术重复先聚合：线性口径取算术均值；对数口径先对原始值取 `log10`，在 log10 尺度取均值（等价于几何均值）。
3. **配对剔除**：`paired=true` 时，只保留在所有 `groups` 中都至少有一个有效聚合值的个体；缺任一组的个体从所有组整体剔除，列入 `excluded_units`。非配对时个体编号只在组内唯一。
4. **统计**：每组有效独立个体数即 `n`；线性中心值为算术均值，对数中心值为几何均值（log10 尺度均值换回 `10^x`）；误差线按 `SD`（`ddof=1`）、`SEM`（`SD/sqrt(n)`）或 `CI95`（`t(0.975, n-1) * SEM`）计算；对数口径误差在 log10 尺度计算后用 `10^(mean ± err)` 换回原单位，画在对数纵轴上，故误差线在原尺度不对称。`n < 2` 时误差线无定义：不画 `err` 元素，图注说明。
5. **落盘**：先写 `caption.txt`，再写 `figure.svg` 与 `figure.png`（先有诚实可读结果，再补齐图稿）。排版自检：纵轴刻度显式给出可读数值（对数轴在窄范围内也给出 3 个以上普通数字刻度），左边界按最长刻度文字估算；随后用 Agg 实测文本包围盒，长组名先降到 6 pt、仍重叠则按 35/55/75/90° 固定档旋转，必要时把图高从 6 cm 增至不超过 8 cm，并补足左右/底部留白，保证文字不越界、不重叠。
6. **审计**：运行 `scripts/audit.py`；它复核 gid 计数、字号、图宽高、PNG dpi、x 刻度顺序与组顺序一致、y 刻度数值可解析且递增、数据元素落在坐标轴裁剪矩形内、文本锚点在画布内，以及 caption 措辞（含被剔除个体编号）；若 `ok` 为 false，按 `problems` 回到输入或设计核对，绝不手改 SVG 坐标来凑数字。

## 3. 输出契约速览

- `figure.svg`：`svg.fonttype = 'none'`，字体优先 Arial（缺失时回退 Liberation Sans / DejaVu Sans），所有文字 6–8 pt，横轴按 `groups` 顺序，每组上方标 `n = <整数>`（含 `n = 0`），图宽等于 `width_cm`（±0.05 cm），图高默认 6 cm、长组名旋转时可增至 ≤ 8 cm；纵轴为普通数值刻度（对数轴同样显示可读数字），所有点、连线、误差线都在坐标轴范围内；均值菱形画在散点下层，个体点不会被遮挡。
- 必填 `gid` 前缀：每个独立个体一个 `pts-*`，每组均值一个 `mean-*`，每组误差线一个 `err-*`（含端帽的单个路径），`paired=true` 时每个个体一条 `pair-*` 连线。
- `figure.png`：600 dpi，像素尺寸与 SVG 宽高一致（按 600 dpi 换算）。
- `caption.txt`：英文；写明中心度量（`log` 必含 `geometric mean`，`linear` 用 `arithmetic mean` 且不提 geometric）；误差线类型三选一且唯一（`SD` / `SEM` / `95% CI`），并给出定义（SD：`n - 1` 分母的样本标准差；SEM：标准差除以 `sqrt(n)`；CI95：t 分布 `n - 1` 自由度）；说明每个点与 `n` 代表独立生物学个体并含 `unit_name`；`columns.technical` 非空时写明该点为 `technical replicates` 的聚合结果，为空时只写单次测量且不出现 technical 字样；`paired=true` 时写明配对连线与缺失个体整组剔除，并列出被剔除个体编号（无剔除时写 `no individuals were excluded`）；列出每组 `n = <整数>`。

若运行时还要求符合统一约定的 `/app/output/result.json`：保留原契约全部字段与 `case_id`，把 `make_plot.py` 输出的 `summary`（每组 `n`、`mean`、`err`、`excluded_units`、`dropped`）、生成文件清单与状态写入允许的字段；缺失或无法计算的量如实说明，不编造。

## 4. 合成样例演示（全部为虚构示例）

`assets/` 下三组自造虚构样例（design.json 内 `note` 已标注虚构，不代表官方数据）：

```sh
S=/skills/weekly-skill
python -X utf8 "$S/make_plot.py" "$S/assets/example/raw.csv" "$S/assets/example/design.json" /tmp/demo-example
python -X utf8 "$S/scripts/audit.py" "$S/assets/example/raw.csv" "$S/assets/example/design.json" /tmp/demo-example
python -X utf8 "$S/make_plot.py" "$S/assets/cases/log_paired/raw.csv" "$S/assets/cases/log_paired/design.json" /tmp/demo-paired
python -X utf8 "$S/scripts/audit.py" "$S/assets/cases/log_paired/raw.csv" "$S/assets/cases/log_paired/design.json" /tmp/demo-paired
python -X utf8 "$S/make_plot.py" "$S/assets/cases/ci95_plain/raw.csv" "$S/assets/cases/ci95_plain/design.json" /tmp/demo-ci95
python -X utf8 "$S/scripts/audit.py" "$S/assets/cases/ci95_plain/raw.csv" "$S/assets/cases/ci95_plain/design.json" /tmp/demo-ci95
```

- `example`：线性 + SEM + 3 组技术重复（mice，n = 3/4/3），算术均值 ± SEM 为 12.30 ± 0.89、371.04 ± 52.19、62.07 ± 5.12；32 行原始记录中剔除 2 行非目标组与 3 个缺值，保留 27 行聚合为 10 个独立个体（数据为虚构）。
- `log_paired`：对数 + 配对 + SD + 技术重复（donors）；D02 缺一组、D05 某组全缺，二者整组剔除，保留 3 对；中心值为几何均值，误差线在 log10 尺度计算后换回原单位（数据为虚构）。
- `ci95_plain`：线性 + CI95 + 无技术重复（patients，n = 4/5），t 分布自由度 n-1（数据为虚构）。

## 5. 限制与异常处置

- 仅支持题面规定的长表与字段；表格或 design.json 不是 UTF-8、缺必需列、设计缺 `error_bar`/`scale`/`groups` 等会返回退出码 2 与可读错误（不打印 Traceback），不输出伪造图稿。
- 空组（`n = 0`）仍保留横轴位置与 `n = 0` 标注，但不画点、均值与误差线；`n = 1` 不画误差线并在 caption 说明。
- `technical = null` 时若同组同个体出现多行，按技术重复同样先平均并计数，不额外报错。
- `log` 口径下非正测量被跳过并计入 `nonpositive_log`；若某组因此为空，按空组处理。
- 图像渲染依赖 `matplotlib`（评测环境已预装）；统计与审计脚本只用标准库。系统缺少 Arial 时自动回退到 Liberation Sans / DejaVu Sans 并在 SVG 字体列表中保留 Arial 优先项。
- `$` 在 SVG 文本中按字面转义，不作为 mathtext 解析；纵轴标题保持单行且最小 6 pt，超长标题可能贴近图边，建议在 design.json 中使用简洁 `y_label`。
- caption 为固定英文模板，不做语言润色；不计算 p 值或显著性标记。
