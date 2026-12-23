# 输入与输出契约

本文件是 `make_plot.py`、`scripts/plot_core.py` 与 `scripts/audit.py` 共同遵守的字段与验收清单。若本轮题面或 `task.md` 给出不同约定，以题面为准并在此记录差异。

## 1. 输入 `design.json`

| 字段 | 类型 | 规则 |
|---|---|---|
| `columns.group` | string | 分组列名；必需，两端空白被忽略 |
| `columns.unit` | string | 独立生物学个体列名；必需；配对时跨组共享编号，非配对时仅组内唯一 |
| `columns.technical` | string 或 `null` | 技术重复列；`null` 表示每个值为一个独立测量 |
| `columns.value` | string | 测量值列名；必需；四个列名不得指向同一列 |
| `groups` | string 列表 | 作图组名与从左到右固定顺序；非空；重复项去重；原始表中不在列表的组整行剔除 |
| `paired` | bool | `true` 时缺少任一目标组数据的个体整组剔除；也接受 `"true"`/`"false"` |
| `error_bar` | string | `SD`（样本标准差 `ddof=1`）、`SEM`（`SD/sqrt(n)`）或 `CI95`（t 分布 95% 置信区间，自由度 `n-1`）；接受 `STD`、`CI_95`、`95CI` 等同义写法 |
| `scale` | string | `linear`（算术均值）或 `log`（原始测量先取 `log10`，在 log10 尺度聚合技术重复并计算均值/误差，再换回原单位画在对数纵轴）；接受 `log10` 等写法 |
| `y_label` | string | 纵轴标题，原样使用；缺失时回退为 `columns.value` |
| `unit_name` | string | `n` 对应的生物学单位英文复数；缺失时回退为 `samples` |
| `width_cm` | number | 成图宽度（cm）；结果须在 ±0.05 cm 内；图高固定 6 cm（上限 8 cm） |

额外的说明键（如样例中的 `note`）会被忽略。缺失必需字段、JSON 非法、列名不存在或 CSV 非 UTF-8 时，脚本打印 `design error: ...` 并以退出码 2 结束，不生成伪造图稿。

## 2. 输入 `raw.csv`

- UTF-8，可能带 BOM；表头与字段两端空白先 `strip()`，空行跳过。
- 组名两端可能有空白：比较前对原始值与 `groups` 都去空白；大小写敏感。
- 缺值标记（大小写不敏感）：空串、`NA`、`n/a`、`nan`、`null`、`none`、`.`、`-`；`inf`/`-inf` 等非有限值按缺值处理；无法解析为浮点数的文本计入 `invalid_values`。
- 数值可为科学计数法（如 `1.40e1`）。
- `scale="log"` 时 `value <= 0` 不能取 log10，该行跳过并计入 `nonpositive_log`。
- `unit` 为空的行无法归属个体，跳过并计入 `missing_unit_rows`。
- 非配对设计中个体编号只在本组内唯一，不同组的同名个体互不相关。
- `technical = null` 时若同组同个体出现多行，按技术重复同样先平均并计数（不报错）。

## 3. 输出 `figure.svg`

- 设置 `plt.rcParams['svg.fonttype'] = 'none'`，SVG 内文字为 `<text>` 而非轮廓路径；字体列表优先 Arial（`['Arial', 'Liberation Sans', 'DejaVu Sans']`）。
- 所有文字 6–8 pt（本实现默认 7 pt；组名过长或多组时横轴标签降到 6 pt），不重叠、不出画布。
- 图宽 = `width_cm`（SVG `width` 属性按 pt 换算后误差 ≤ 0.05 cm），图高 6.0 cm（≤ 8 cm）。
- 横轴刻度为 `groups` 顺序，文字与组名完全一致；每组在坐标区顶部附近标注 `n = <整数>`，空组标 `n = 0`。
- 纵轴标题为 `y_label` 原文；`scale="log"` 时使用对数纵轴且刻度以普通数字文本显示。
- 坐标范围覆盖所有个体点、均值标记和误差线端点（含对数换回后的上下界），并留出顶部 `n` 标注空间；横轴范围按首尾标签宽度估计留边，避免文字出画布。
- 必填 `gid` 前缀与数量（评分器按 `gid` 识别元素；每个 `gid` 唯一）：

| 元素 | 必填 `gid` 前缀 | 本实现示例 | 数量 |
|---|---|---|---|
| 单个生物学个体数据点 | `pts` | `pts-1-1`（组序号-个体序号） | 各组 `n` 之和 |
| 均值/几何均值标记 | `mean` | `mean-1` | `n > 0` 的组数 |
| 误差线（竖线 + 上下端帽，单个路径） | `err` | `err-1` | `n >= 2` 的组数；`n < 2` 无定义不画 |
| 配对个体连线（仅 `paired=true`） | `pair` | `pair-1` | 保留个体数（至少两组时） |

## 4. 输出 `figure.png`

- 600 dpi（PNG `pHYs` 为 23622 像素/米，换算 599.999 dpi）；像素宽度约 `width_cm / 2.54 * 600`（matplotlib 向下取整至多差 1 px），高度对应 6 cm。
- 与 `figure.svg` 同一画布、同一坐标范围、同一配色与数据位置；不含 `bbox_inches='tight'` 导致的尺寸漂移。

## 5. 输出 `caption.txt`

英文单段文本，UTF-8、`\n` 换行。模板按以下顺序拼接，审计脚本逐项核对：

1. **中心值 + 误差线**：`linear` 写 `arithmetic mean ± <误差>` 且不出现 `geometric`；`log` 写 `geometric mean ± <误差>`、说明在 log10 尺度计算并换回原尺度（误差线在原尺度不对称）、纵轴为对数，且不出现 `arithmetic mean`。
2. **点与 n 的含义**：每个点为一个生物学个体（写入 `columns.unit`）；`n` 为每组独立生物学 `<unit_name>` 数。`columns.technical` 非空时写明该点为 `technical replicates` 的聚合结果（线性：算术均值；对数：几何均值）。
3. **每组样本量**：`Sample sizes: <组1>, n = <整数> <unit_name>; ...`，空组写 `n = 0`。
4. **配对规则**（`paired=true`）：写明连线连接同一个 `<unit>` 的配对观测，缺任一组数据的个体从所有组整体剔除（含 `paired` 与 `excluded` 措辞）。
5. **`n < 2` 组**：附加说明误差线无定义。

误差线类型必须唯一：`SD`、`SEM`、`95% CI` 三选一。审计用词边界与 `95% CI`/`95% confidence interval` 模式检查，出现冲突词即失败。

## 6. 退出码与落盘顺序

- `make_plot.py`：0 成功并在标准输出打印 JSON 摘要；1 渲染失败；2 用法、设计或输入错误（错误信息在标准错误）。
- 先写 `caption.txt`，再写 `figure.svg` 与 `figure.png`，即使渲染失败也保留可读图注与明确错误。
- 运行 `scripts/audit.py` 输出 JSON 报告（`ok`、`problems`、`info`），全部通过返回 0，否则返回 1。

## 7. 与统一 `result.json` 的衔接

平台自动化评测直接运行包内 `make_plot.py`，不要求提交结果文件。若测试时的 AI 运行框架另外要求写 `/app/output/result.json`：保留其 `output_contract` 全部字段与原始 `case_id`，把 `make_plot.py` 摘要中的每组 `n`、`mean`、`err`、`excluded_units`、`dropped`、生成文件清单与退出状态填入框架允许的字段；不可计算的量如实标注，不得编造或改写输入。
