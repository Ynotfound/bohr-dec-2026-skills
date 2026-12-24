# graphics-counts 提交说明

说明：下文所有数字均来自随包自造样例（虚构数据）的实测结果；自造样例，不代表官方评分。

## 好任务

- 题目：科研绘图·生物实验样本计数与误差线（challenge-c4f793cd，slug `graphics-counts`）。
- 评测要求从原始长表与 `design.json` 出发，正确完成样本计数与误差线计算，并输出满足 gid 契约的 SVG、600 dpi PNG 与英文 caption。
- 真实难点集中在：每个点与 n 代表生物个体而非原始行（技术重复需先按个体聚合）；log 尺度需在对数空间聚合与计算误差再反变换；配对设计需将缺失任一目标组的个体在全部组整行剔除；captions 需明确中心度量、误差线类型、单位名、技术重复与配对规则。这些均是生信/药理日常作图中高频出错点，且图形结构与文本可客观校验，适合作为可自动评分的 Agent 任务。

## 好作品

- 交付可直接运行的 `make_plot.py`，以及 `scripts/plot_core.py`（纯标准库统计与 caption 生成）、`scripts/render_mpl.py`（matplotlib 渲染与自适应排版）、`scripts/audit.py`（纯标准库 SVG/PNG/caption 自检）；另附契约与统计说明文档和 3 个标记为虚构的合成样例。
- 统计实现：线性口径下技术重复取算术均值；log 口径取 log10 后聚合与计算误差，中心值 10^mean 为几何均值，误差线以 10^(mean±err) 反变换呈非对称；配对模式对个体 ID 取各组交集，缺失任一目标组即全部剔除；CI95 使用 t 分布分位数（不完全 Beta 函数 + 二分，与标准表在 1e-8 内一致）；n < 2 不画误差线，空组保留占位。输入鲁棒性：兼容 `errorbar`/`error` 与 `STD`/`SE`/`95% CI` 等别名、`lin`/`logarithmic`/`log10` 等尺度写法、`ylabel`/`figure_width_cm`、`technical` 空串；支持 Unicode 负号、千分位、`;`/Tab 分隔与 CRLF、BOM；非 UTF-8 或缺失字段返回退出码 2 且不打印 Traceback。
- caption 实现：误差线给出唯一定义（SD：`n - 1` 分母样本标准差；SEM：标准差除以 `sqrt(n)`；CI95：t 分布 `n - 1` 自由度）；`technical = null` 时不出现 technical 字样；配对 caption 列出被剔除个体编号（如 `excluded individuals: D02, D05`，超过 15 个时概括总数；无剔除写 `no individuals were excluded`）。
- 渲染实现：Agg 后端，`svg.fonttype='none'`、Arial、6–8 pt 文本，`pts-*`、`mean-*`、`err-*`、`pair-*` 各自独立 gid（errorbar 的均值线与误差竖线分开）；纵轴用显式 `FixedLocator` 普通数值刻度，修复旧默认 LogLocator 在窄范围只显示 1 个刻度（实测 1000）的问题：`log_narrow`（150–700）实测刻度 `['150','250','400','600','800']`；排版用 Agg 实测文本包围盒迭代：长组名先降 6 pt 再按 35/55/75/90° 旋转、必要时图高增至 ≤ 8 cm，左边界按最宽 y 刻度文字留白；`log_paired` 实测刻度 `['500','1000','2000']`；均值菱形置于散点下层并给散点加白色细描边，奇数 n 位于中心的个体不再被遮挡；点数 > 7 时点径递减、抖动封顶 0.60；固定 hashsalt 且不写日期元数据，两次运行输出字节一致；PNG 600 dpi。
- 自测（自造样例，虚构数据）：3 个虚构样例（`assets/example` 线性+SEM+技术重复；`assets/cases/log_paired` 对数+配对+SD；`assets/cases/ci95_plain` 线性+CI95+无技术重复）运行 `make_plot.py` 退出码均为 0，`audit.py` 均为 ok（0 问题）；gid 计数分别为 {pts:10, mean:3, err:3, pair:0}、{pts:9, mean:3, err:3, pair:3}、{pts:9, mean:2, err:2, pair:0}；SVG 宽 8.3/9.0/7.0 cm、高 6.0 cm，字号 [7.0] pt，PNG dpi 599.999；输出字节 SVG 11674/11722/10154、PNG 60549/107563/58876、caption 403/687/367；三者几何审计均 0 个元素越出坐标轴（检查 16/18/13 个元素）；重复运行输出字节完全一致。另实测：`log_narrow`（2 组 log+SD）刻度 5 个递增正值；`long_labels`（5 组长名 8.3 cm）自动旋转 -55°、高仍 6.0 cm、字号 [6.0, 7.0]、几何越界 0；`many_points`（每组 9 点，7.0 cm）gid {pts:18, mean:2, err:2, pair:0}、22 个元素几何越界 0。37 个 unittest 全部通过（覆盖别名、Unicode/千分位/分号 CSV、非 UTF-8、误差定义与剔除名单、log 窄刻度、长组名旋转、9 点/组、配对无剔除、审计对篡改几何/刻度/顺序的检出）。

## 好效果

自造样例，不代表官方评分。以“朴素做法”（原始有效行直接当作独立样本 n、不做技术重复聚合、log 尺度直接用原始值算术均值、配对不做缺失个体剔除、caption 固定写 mean ± SD）为对照，与正确实现的实测差异如下：

| 自造样例 | 指标 | 正确实现 | 朴素做法 | 偏差 |
| --- | --- | --- | --- | --- |
| example（线性+SEM） | n（Vehicle/LPS/LPS+Dex） | 3/4/3 | 9/11/6 | 行数虚高 |
| example（线性+SEM） | 中心值 LPS | 371.0417 | 359.0909 | 3.22% |
| example（线性+SEM） | 误差线半宽 Vehicle/LPS/LPS+Dex | 0.8909/52.1920/5.1174 | 0.4740/27.0506/3.3889 | 46.79%/48.17%/33.78% |
| log_paired（对数+配对+SD） | n（Control/Drug A/Drug B） | 3/3/3 | 9/11/10 | 行数虚高且未剔除 D02/D05 |
| log_paired（对数+配对+SD） | 中心值 Control/Drug A/Drug B | 1112.5870/641.5373/1410.4407 | 1298.8889/770.0000/1438.0000 | 16.74%/20.02%/1.95% |
| log_paired（对数+配对+SD） | 误差线半宽 | 849.3052/445.7254/950.1597 | 648.5647/287.6456/673.5115 | 23.64%/35.47%/29.12% |
| ci95_plain（线性+CI95） | n；中心值；半宽 | 4/5；4.5000/2.7200；0.9635/0.5916 | 相同 | 0%（无技术重复且非配对时不扭曲） |

Caption 自检对照：正确 caption 在 3 个样例上均为 0 问题；朴素模板（固定写 mean ± SD、缺少单位名与技术重复/配对说明）分别触发 6/6/5 项问题，会被 `audit.py` 拦截。
