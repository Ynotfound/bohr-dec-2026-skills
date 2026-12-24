# 输入与输出契约

本文件是 `make_plot.py`、`scripts/plot_core.py` 与 `scripts/audit.py` 共同遵守的字段与验收清单。若本轮题面或 `task.md` 给出不同约定，以题面为准并在此记录差异。

## 1. 输入 `design.json`

| 字段 | 类型 | 规则 |
|---|---|---|
| `columns.group` | string | 分组列名；必需，两端空白被忽略 |
| `columns.unit` | string | 独立生物学个体列名；必需；配对时跨组共享编号，非配对时仅组内唯一 |
| `columns.technical` | string 或 `null` | 技术重复列；`null` 表示每个值为一个独立测量；空串或 `"null"`/`"none"` 等等价写法按 `null` 处理 |
| `columns.value` | string | 测量值列名；必需；四个列名不得指向同一列 |
| `groups` | string 列表 | 作图组名与从左到右固定顺序；非空；重复项去重；原始表中不在列表的组整行剔除 |
| `paired` | bool | `true` 时缺少任一目标组数据的个体整组剔除；也接受 `"true"`/`"false"` |
| `error_bar` | string | `SD`（样本标准差 `ddof=1`）、`SEM`（`SD/sqrt(n)`）或 `CI95`（t 分布 95% 置信区间，自由度 `n-1`）；接受 `STD`/`STDEV`/`SDEV`、`SE`/`STDERR`/`STANDARDERROR`、`CI_95`/`95CI`/`95% CI`/`95% confidence interval` 等同义写法；兼容键名 `errorbar`/`error` |
| `scale` | string | `linear`（算术均值）或 `log`（原始测量先取 `log10`，在 log10 尺度聚合技术重复并计算均值/误差，再换回原单位画在对数纵轴）；接受 `lin`/`arithmetic`/`log10`/`logarithmic`/`log_scale`/`log-scale` 等写法 |
| `y_label` | string | 纵轴标题，原样使用（`$` 按字面转义，不解析为 math）；缺失时回退为 `columns.value`；兼容键名 `ylabel`/`y_axis_label` |
| `unit_name` | string | `n` 对应的生物学单位英文复数；缺失时回退为 `samples`；兼容键名 `unit_label` |
| `width_cm` | number | 成图宽度（cm）；结果须在 ±0.05 cm 内；图高默认 6 cm，长组名旋转排版时可增至不超过 8 cm；兼容键名 `figure_width_cm` |

额外的说明键（如样例中的 `note`）会被忽略。缺失必需字段、JSON 非法、文件非 UTF-8、列名不存在时，脚本打印 `design error: ...` 并以退出码 2 结束（不打印 Traceback），不生成伪造图稿。

## 2. 输入 `raw.csv`

- UTF-8，可能带 BOM；表头与字段两端空白先 `strip()`，空行跳过；NUL 字节被忽略。
- 组名两端可能有空白：比较前对原始值与 `groups` 都去空白；大小写敏感。
- 缺值标记（大小写不敏感）：空串、`NA`、`n/a`、`nan`、`null`、`none`、`.`、`-`（含 Unicode 负号 `−`/`–`/`—` 单独出现时）；`inf`/`-inf` 等非有限值按缺值处理；无法解析为浮点数的文本计入 `invalid_values`。
- 数值可为科学计数法（如 `1.40e1`）、Unicode 负号（`−3.5`）与千分位写法（`1,234.5`）；不符合千分位格式的逗号文本（如 `1,23`）计入 `invalid_values`。
- 分隔符默认逗号；若表头仅解析出一列且该单元格含 `;` 或制表符，则自动按对应分隔符重新解析（兼容 `;`/Tab 分隔与 CRLF 换行）。
- `scale="log"` 时 `value <= 0` 不能取 log10，该行跳过并计入 `nonpositive_log`。
- `unit` 为空的行无法归属个体，跳过并计入 `missing_unit_rows`。
- 非配对设计中个体编号只在本组内唯一，不同组的同名个体互不相关。
- `technical = null` 时若同组同个体出现多行，按技术重复同样先平均并计数（不报错）。

## 3. 输出 `figure.svg`

- 设置 `plt.rcParams['svg.fonttype'] = 'none'`，SVG 内文字为 `<text>` 而非轮廓路径；字体列表优先 Arial（`['Arial', 'Liberation Sans', 'DejaVu Sans']`）。
- 所有文字 6–8 pt（本实现默认 7 pt；组名过长或多组时横轴标签降到 6 pt），不重叠、不出画布。
- 图宽 = `width_cm`（SVG `width` 属性按 pt 换算后误差 ≤ 0.05 cm），图高默认 6.0 cm；长组名经 6 pt 仍重叠时按固定档位旋转（35/55/75/90°），旋转后垂直方向不足时图高以 0.75 cm 步进增加，上限 8 cm。
- 横轴刻度为 `groups` 顺序，文字与组名完全一致（旋转标签仍保持同一顺序与完整 `<text>`）；每组在坐标区顶部附近标注 `n = <整数>`，空组标 `n = 0`。
- 纵轴标题为 `y_label` 原文（单行 `<text>`）；纵轴为显式 `FixedLocator` 普通数值刻度，`scale="log"` 时同样显示可读数字：跨度 ≥ 2.4 个数量级用 10 的整数幂，窄跨度用 1/2/5 × 10^k，仍不足 3 个时加密到 1/1.5/2/2.5/3/4/5/6/7/8/9 × 10^k，极端窄范围用几何内点；刻度统一用 `%.6g` 文本，刻度数字为递增正值。
- 坐标范围覆盖所有个体点、均值标记和误差线端点（含对数换回后的上下界），并留出顶部 `n` 标注空间；左右边界按首尾标签估算并可由实测文本包围盒继续追加；排版循环用 Agg 实测文本包围盒迭代（最多 10 轮），保证横轴标签互不重叠且不出画布，左侧按最宽 y 刻度文字与 ylabel 留白。
- 散点水平抖动确定：每组的偏移为 `(-0.5 + k/(n-1)) * min(0.60, 0.10*(n-1))`（`n=1` 时为 0）；配对模式按所有组共有个体的固定次序取偏移。点数多时点径从 3.4 pt 递减（8–10 个 2.7 pt，≥ 11 个 2.2 pt）；均值菱形（4.6 pt）绘制在散点下层，个体点带 0.35 pt 白色描边，保证与均值重合的个体仍可见。
- 必填 `gid` 前缀与数量（评分器按 `gid` 识别元素；每个 `gid` 唯一）：

| 元素 | 必填 `gid` 前缀 | 本实现示例 | 数量 |
|---|---|---|---|
| 单个生物学个体数据点 | `pts` | `pts-1-1`（组序号-个体序号） | 各组 `n` 之和 |
| 均值/几何均值标记 | `mean` | `mean-1` | `n > 0` 的组数 |
| 误差线（竖线 + 上下端帽，单个路径） | `err` | `err-1` | `n >= 2` 的组数；`n < 2` 无定义不画 |
| 配对个体连线（仅 `paired=true`） | `pair` | `pair-1` | 保留个体数（至少两组时） |

## 4. 输出 `figure.png`

- 600 dpi（PNG `pHYs` 为 23622 像素/米，换算 599.999 dpi）；像素宽度约 `width_cm / 2.54 * 600`（matplotlib 向下取整至多差 1 px），高度对应成图高度（6–8 cm）。
- 与 `figure.svg` 同一画布、同一坐标范围、同一配色与数据位置；不含 `bbox_inches='tight'` 导致的尺寸漂移。

## 5. 输出 `caption.txt`

英文单段文本，UTF-8、`\n` 换行。模板按以下顺序拼接，审计脚本逐项核对：

1. **中心值 + 误差线（含定义）**：`linear` 写 `arithmetic mean ± <误差> (...)` 且不出现 `geometric`；`log` 写 `geometric mean ± <误差> (...)`、说明在 log10 尺度计算并换回原尺度（误差线在原尺度不对称）、纵轴为对数，且不出现 `arithmetic mean`。误差定义随类型唯一：SD 写 `sample standard deviation using the n - 1 denominator`；SEM 写 `standard error of the mean, computed as the standard deviation divided by the square root of n`（不含独立 `SD` 词元）；CI95 写 `95% confidence interval of the mean using the t distribution with n - 1 degrees of freedom`（不含 `SD`/`SEM` 词元）。
2. **点与 n 的含义**：每个点为一个生物学个体（写入 `columns.unit`）；`n` 为每组独立生物学 `<unit_name>` 数。`columns.technical` 非空时写明该点为 `technical replicates` 的聚合结果（线性：算术均值；对数：几何均值）；为空时写 `with a single measured value`，且不出现 `technical` 字样。
3. **每组样本量**：`Sample sizes: <组1>, n = <整数> <unit_name>; ...`，空组写 `n = 0`。
4. **配对规则**（`paired=true`）：写明连线连接同一个 `<unit>` 的配对观测，缺任一组数据的个体从所有组整体剔除（含 `paired` 与 `excluded` 措辞），并列出被剔除个体编号（最多列前 15 个，其余以 `... (<总数> individuals in total)` 概括；无剔除时写 `no individuals were excluded`）。
5. **`n < 2` 组**：附加说明 `Error bars are undefined for groups with n < 2 (...)`。

误差线类型必须唯一：`SD`、`SEM`、`95% CI` 三选一。审计用词边界与 `95% CI`/`95% confidence interval` 模式检查，出现冲突词即失败；`technical = null` 时出现 `technical` 字样也会失败；配对 caption 缺少任一被剔除个体编号（前 15 个）同样失败。

## 6. 审计覆盖（`scripts/audit.py`）与退出码

- `audit_svg`：gid 计数与唯一性、SVG 宽高（±0.05 cm / ≤ 8 cm）、字号 6–8 pt 与 Arial 字族、`y_label` 与组名文本、`n = <整数>` 数量、x 刻度文本与顺序必须等于 `groups`、y 刻度 ≥ 2 个且可解析为严格递增数值（log 轴须全为正）、每个 data gid 的 `use`/`path` 坐标落在坐标轴裁剪矩形内（±3 pt）、`<text>` 锚点在画布内。
- `audit_caption`：上述措辞、误差词元唯一性、technicals 有无、配对/剔除与个体编号、组名与每组 `n`。
- `audit_png`：PNG 签名、IHDR 宽度（±2.5 px）与高度（≤ 8 cm）、`pHYs` 600 dpi（±1）。
- `make_plot.py`：0 成功并在标准输出打印 JSON 摘要；1 渲染或落盘失败；2 用法、设计或输入错误（错误信息在标准错误，绝不输出 Traceback）。
- 先写 `caption.txt`，再写 `figure.svg` 与 `figure.png`，即使渲染失败也保留可读图注与明确错误。
- 运行 `scripts/audit.py` 输出 JSON 报告（`ok`、`problems`、`info`），全部通过返回 0，否则返回 1。

## 7. 与统一 `result.json` 的衔接

平台自动化评测直接运行包内 `make_plot.py`，不要求提交结果文件。若测试时的 AI 运行框架另外要求写 `/app/output/result.json`：保留其 `output_contract` 全部字段与原始 `case_id`，把 `make_plot.py` 摘要中的每组 `n`、`mean`、`err`、`excluded_units`、`dropped`、生成文件清单与退出状态填入框架允许的字段；不可计算的量如实标注，不得编造或改写输入。
