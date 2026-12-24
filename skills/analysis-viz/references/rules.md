# 规则表与校验项（vizkit 1.0）

本文件对应 `scripts/vk_plan.py`、`scripts/vk_chart.py`、`scripts/vk_check.py`、`scripts/vk_style.py` 的实现；若脚本与本表不一致，以脚本为准并在结果中说明。

## 1. 图表选择规则 R1–R12

| 规则 | 触发条件（数据结构 + 分析目的） | 图型与编码 | 统计 |
|-|-|-|-|
| R1 | 标识类列：全整数且唯一且行数 > 8 且非负；或唯一值 > 12 且占比 ≥ 90% 的非混合数值列 | 不参与任何编码，只在 `notes` 中列出 | — |
| R2 | 一个分类列（2–12 个水平）+ 一个数值列，问题为比较、排序、构成 | 柱状图：x=分类、y=数值；第二分类因子 → 分组柱（颜色 + 纹理）；题面要求分组柱且 ≥ 2 个数值测度 → 宽表分组柱：最多 8 个测度列入 `encoding.series` 融成序列（每序列一种颜色 + 纹理，画布 183×95 mm） | 默认均值（题面出现 median/中位数改中位数）；默认 SD 误差线（题面出现 SEM/标准误 → SEM；出现 95%/confidence/置信 → 95% t 置信区间） |
| R3 | 两个数值列，问题为关系/相关（题面把某数值列写成响应时只生成 x=预测变量、y=响应 的候选，见 §2 目标列识别） | 散点图 + OLS 拟合线，Pearson r 与 n 标注；分类列 ≤ 8 水平时兼作颜色 | OLS：slope、intercept、r、n；逐系列计算 |
| R4 | 3–16 个数值列（取前 16 个），问题为相关/矩阵 | 相关热图：成对完整观测 Pearson r，发散色标（-1 蓝 / 0 白 / +1 红），格内印数值；颜色条标签；画布自适应：≤ 9 字段依次尝试 89×82 → 89×110 → 183×110 → 183×150 → 183×175 mm，取第一个格宽 ≥ 15 px 的规格，> 9 字段固定 183×175 mm；长列名在轴上显示缩写（去尾部括号单位、> 32 字符截断加省略号，重名回退全名；完整名保留在 `data-value` 与元数据 `display_labels`），题面点名的特征数不计整数分组码列（如 `class`）时分组码不进矩阵 | 每对 (n_min, n_max) 与实际 r |
| R5 | 日期/时间列，或在分组内严格单调递增的整数列（5 ≤ 唯一值 ≤ 60）+ 数值列，问题为趋势 | 折线图：x=有序轴、y=数值；分类列 ≤ 8 水平时作系列（颜色 + 点形 + 线型） | 每系列点数、x 范围；按 x 排序连线，不外推 |
| R6 | 分类 + 数值且问分布（箱线图/分布/离散） | 箱线图：中位数、Q1/Q3、1.5×IQR 须、离群点；每组 n | 五数与离群点数 |
| R7 | 单数值列且问分布 | 直方图：Freedman–Diaconis 或 Sturges 分箱，组距与规则写进图注 | 分箱数、组距、n |
| R8 | 颜色组 > 8 | 不循环配色：合并小类或分面；分类列 > 12 水平不进入分类候选 | — |
| R9 | 柱状/分组柱/直方图等长度编码 | 值轴必须包含 0；确需截断时写 `options.zero_justification`（V14 降为 WARN） | — |
| R10 | 对数轴仅用于正值且跨多个数量级；柱状值轴不使用对数 | 折线/散点可用 `options.x_scale: "log"` 或 `options.y_scale: "log"` 启用对数轴（非正值会报错）；柱状/分组柱/直方图值轴使用对数会缺少零基线并触发 V14 | — |
| R11 | 硬上限：热图 ≤ 16 字段；颜色系列 ≤ 8；箱线系列 ≤ 4 | 超限时截断或回退到其他候选（热图 > 16 字段由 `chart_heatmap_corr` 报错，可用 `options.fields` 取子集） | — |
| R12 | 所有图 | 图注含 n 与统计量；Okabe-Ito 配色；字号 ≥ 6 pt；单面板 89 mm、多面板 183 mm（宽表分组柱 183×95 mm）；所有图元须落在 viewBox 画布内（V23） | — |

补充：小基数、可重复的非负整数列（2–12 个水平、观测数 ≥ 2×水平数、非 id-like、不在分组内单调递增；如 wine 的 `class` 1/2/3）在候选生成时按分组因子处理：可作 R2/R6 的 x、R2 分组柱的 color、R3/R5 的 color，但不作 R3/R5/R7 的数值轴；R4 热图仍包含这些列。演示数据中的 `cycle`（每组内严格递增）属于 R5 的有序数值轴，不当作分组因子。

补充（宽表分组柱，R2）：题面用分组柱措辞（grouped bar/分组柱等）点名且 ≥ 2 个数值列（点名列优先、最多 8 个）时生成 `chart=grouped_bar`、`encoding={"x": 分类列, "y": 第一个测度, "series": [测度列...]}`、`options.wide_series=true` 的候选。每根柱为各测度在组内的均值（或中位数）± 误差线，显著性标签为 `分类|测度`；显著性在每个测度序列内部做两两 Welch t 检验（组内 n ≥ 3），所有序列的全部 p 值合并做一次 Holm 校正，字母在每个序列内计算（`structure="within_series"`），V22 按此重算；图注逐序列给出总览（最多前 3 个序列，其余在 `result.json`），`uncertainty` 说明各测度共享一条原始值轴、只应在同一序列内比较。

补充（目标列识别，R3）：`find_target(text, 数值列名)` 按列名在题面中首次出现的位置寻找响应线索——名上前 56 字符内命中 predict/explain/affect/determine/drive/associated with/related to/correlat* with/regress/model* 或 “effects|influences|impacts of X on”，或名后 44 字符内命中 “against/versus/vs”（X against Y）或 “is|as the response/dependent/target/outcome/result/y”。命中时只为该列生成 `x=其他数值列, y=该列` 的散点候选，评分时 |r| 权重 4.0（无目标时 2.0），不再生成反向组合。

补充（表头合并，vk_io）：分隔文本首行单元格数 n 多于每条数据行一致的字段数 D（D ≥ n−6）、前 D−1 个表头括号配平、末尾 n−D+1 个表头重新拼接后括号配平且拼接前开括号未闭合（如 `strength (MPa, raw)` 中括号内未加引号的逗号把表头多拆成两格）时，把末尾单元格以 “, ” 拼回最后一列，使表头与数值重新对齐；原始文件字节不变，修复记录 `merged_from/merged_name/header_cells/data_fields/reason` 写入加载 `note["header_repairs"]`，并在 `result.json` 的 `sources[].header_repairs`、`cleaning.sources[].header_repairs` 与 `notes` 中说明。

规则只负责给出候选与解释；最终 `plan` 中记录 `rule`、`rule_text`、`rationale`、`alternatives`、`avoid`、`candidates_considered`，任何人工调整都应保留这些字段或说明改动。

## 2. 意图识别与打分

- 意图 `trend`（趋势/时间序列/走势/over time/monthly…）、`correlation`（相关/关系/影响因素/correlat/relationship…）、`distribution`（分布/直方图/箱线/distribution/histogram…）、`composition`（占比/构成/份额/share/proportion…）、`ranking`（排名/最高/最低/rank/top…）、`comparison`（比较/对比/差异/组间/compar/versus…）。中英文模式均可命中；按首次出现位置排序，最多取前 3 个加权（1.0 / 0.45 / 0.2）。无意图命中时按 `comparison` 处理。
- 基础分：bar 0.6、grouped_bar 0.8、scatter 0.5、heatmap 0.9、line 0.9、box 0.6、histogram 0.4，另有统一基数 1.0。
- 加分：意图加成（如 trend→line +3、correlation→scatter +2.5 / heatmap +2.4、distribution→histogram +3 / box +2.4、comparison→bar +2.6、ranking→bar +2.8、composition→bar +2.2）；题目点名图型族 +6（中英文“折线图/柱状图/箱形图/散点图/直方图/热图/line chart/bar chart/…”）；题目提到编码列名每个 +1.5（目标感知散点只生成响应在 y 的候选，题面点名的预测变量仍保留提及加分）；热图在出现 matrix/pairwise/多变量 时 +1.5；散点加 2×|Pearson r|（题面所指响应列的目标感知候选加 4×|Pearson r|），|r| < 0.15 再 −1.0。多表时，行数 < 5 的小表（另一表 ≥ 20 行）−3.0（`why` 注明疑似查找/元数据表），题面点名的表名（非 SQLite `文件#表`） +2.0。
- 显著性开关：`wants_significance(text)` 在题面出现 `significan`、`p-value`/`p 值`/`p < 0.05`、`hypothesis test`/`statistical test`/`t-test`/`welch`/`anova`/`kruskal`/`mann-whitney`/`post-hoc`/`holm`/`bonferroni`/`tukey`/`dunn`、`显著性`/`显著差异`/`假设检验`/`统计检验`/`差异检验`/`星号`/`显著性标记`/`多重比较`/`两两比较`/`事后检验`/`字母标记`，或 `output_contract` 字段名含 tests/significance/p_values/inference/hypothesis/effect_size/confidence_interval 等时为真；此时柱状/分组柱/箱线候选自动带 `stats.significance: true`，`sig_alpha` 解析 `alpha = 0.01` / `显著性水平 0.01`（0.0001–0.2，默认 0.05）写入 `stats.alpha`。
- 多图族识别：`requested_charts(text)` 按首次出现顺序返回 `[{"family", "prefer"}]`（`bar`/`grouped_bar` 归并为 `bar`；`grouped bar`/`分组柱` 等措辞使 `prefer` 为 `grouped_bar`）；`run` 对主图族之外的族各生成一张追加图（至多 2 张）。
- 候选生成：题目文本点名的列优先排入 R2/R3/R5/R6/R7 的候选（`_prioritize`；英文列名匹配不区分大小写、容许复数后缀 `s`/`es`、跳过通用词 `GENERIC_TOKENS`（data/value/group/class/feature/unit/day 等）与 `ash`/`phenols` 等复合列名共享词，如 `sites` 命中 `site`；带括号后缀的表头用括号前短语匹配（如 `Fly Ash (component 3)…`、`Age (day)`），复合列名同时尝试空格/下划线/连字符分隔短语（如 `total_phenols` 命中 “total phenols”），再按 ≥ 3 字符的独立词元匹配）；R3/R5 跳过 `y == x` 的自相关组合；散点颜色取优先级最高的分组因子（≤ 8 水平）；散点若有目标列（`find_target`）只保留 `x=其他数值列, y=目标列` 的候选。
- 排序键 `(-score, rule, chart, repr(encoding))`，完全确定；`list_candidates` 返回全部候选并降序排序，`candidates` 子命令列出 `[index] chart rule score table encoding`；`plan_candidates` 把选中的候选（`candidate_index`/`--candidate N`，默认 0）排第一，其后是其余得分最高的候选（共 6 个），`run` 最多尝试前 4 个候选作为回退。`--candidate` 越界时返回可读错误（`plan` 退出码 2）。

## 3. 列类型判定（profiler）

- 数值列：去除千分位逗号、百分号、尾部括号单位（如 `x (mg/L)`）后可解析为有限浮点；`<`、`>`、`≤`、`≥`、`~` 前缀与 `NA/NaN/null/-/--/?/.` 等缺失标记不计入数值。数字用 `%.6g` 输出。
- 分类列：非数值且唯一值 ≤ 12（或非混合数值且唯一值足够多）；`top_values` 记录最高频取值；数值列中混有非数值文本时按 `mixed_numeric` 处理。
- 日期列：`YYYY-MM-DD`、`YYYY-MM`、`YYYY`；记录 min/max 与重复时间戳数。
- 统计量：n、mean、sd（样本，n−1）、sem、min、q1、median、q3、max；n < 2 时误差量不可用。
- 重复与异常：`profile_table` 另给出 `duplicate_rows`（整行完全相同的重复行数）、数值列的 `n_outliers_iqr`（1.5×IQR 之外的离群点数）、分类列的 `n_unparseable`（仅当列中混有数值时统计不可解析文本数，纯文本列为 0）与 `mixed_numeric`（可解析为数值的比例 > 50%）；这些只报告，不修改源数据，`run` 会把重复行、离群点与缺失列写入 `notes`/`uncertainty`/`cleaning`。
- 编码：分隔文本与 JSON 表按 UTF-8（含 BOM）→ GB18030 → Latin-1 回退解码，实际编码记在加载 `note['encoding']`，并进入 `result.json` 的 `sources[].encoding` 与 `cleaning.sources[].encoding`；`sha256`/`bytes` 按原始字节计算。

## 4. 编码与可读性

- 颜色：Okabe-Ito 八色 `#0072B2 #E69F00 #009E73 #CC79A7 #D55E00 #56B4E9 #F0E442 #000000`，按系列固定顺序分配，永不循环。分组/系列同时用形状、线型或纹理（hatch）作为第二通道。
- 色觉与灰度：在 CIE Lab 下计算正常、绿色盲（deutan）、红色盲（protan）、蓝色盲（tritan）模拟的最小色差 ΔE76 与最小亮度差 ΔL*；要求 protan 与 deutan 的最小 ΔE ≥ 12；ΔL* < 10 时必须有纹理/线型/点形等非颜色通道；tritan < 10 记 WARN。发散色标锚点 `#2166AC` → `#F7F7F7` → `#B2182B`。
- 坐标轴：线性轴用 1/2/5×10^k 的 nice step；对数轴只在正值跨度大时启用（按数量级给刻度，十年内给次刻度）；柱状/直方图/箱线值轴包含 0，散点/折线按数据范围加边距。刻度标签按步长自动取小数位；每根轴有标目与单位（来自列名括号、`split_unit` 或 `case.json` 的 `columns` 单位提示）。
- 图注：自动图注包含图型、编码、统计量与误差线定义、n、剔除行数与来源说明；也可用 `--caption` 或 plan 的 `caption` 覆盖。图注同时写入 SVG `<desc>`、`<metadata>` 与可见文本。
- 显著性标注（`stats.significance` 或 `options.significance`，柱状/分组柱/箱线）：两两双侧 Welch t 检验（原始观测，假定独立且近似正态），Holm 校正；星号 `***` p_adj < alpha/100、`**` < alpha/5、`*` < alpha，否则 `ns`；k = 2 时 omnibus 为 Welch t，k ≥ 3 时给 one-way ANOVA（F、df1、df2、p、eta2）并附 Kruskal-Wallis（H、df、p）；紧凑字母由最大团算法生成（≤ 8 组）；每组/系列 n < 3 不检验并列入 `untested`；分组柱标签为 `x|series`。字母标在柱顶/须顶上方（负值在下方），简单柱状图另对显著对画嵌套括号并标星号（分组柱与对数轴只标字母）；宽表多测度分组柱（`encoding.series`）改用 `vk_stats.compare_groups_within`：在每个测度序列内部做两两 Welch t 检验（每组 n ≥ 3），全部序列的所有 p 值合并做一次 Holm 校正，`structure` 为 `within_series`，配对带 `series` 键且 `a`/`b` 为 `分类|测度` 标签，字母按各序列的校正后 p 值在序列内生成，omnibus 逐序列给出（`per_series`）；标注写入 `data-role="sig-letter"`/`sig-bracket`/`sig-stars` 与面板元数据 `significance`；图注追加检验方法、校正、总览、显著对数与字母/星号/阈值定义。
- 导出规格：`<svg>` 以 mm 定宽（89 或 183，按面板数），带 `viewBox`、`role="img"`、`<title>`、`<desc>`、内嵌 `<metadata id="vizkit-meta">` 与 `generator: vizkit 1.0`；自包含，不含 `<script>`、`<image>`、`<foreignObject>` 或外部链接。字体栈含通用 `sans-serif` 与 CJK 字族（Noto Sans CJK / Source Han / WenQuanYi / YaHei / PingFang），最小 6 pt；刻度标签字号自动下限保护。`figure1.html` 内联同一 SVG（无 `<?xml` 声明）并列出面板表与来源说明，便于浏览与打印为 PDF。`result.json` 的 `export` 节记录 figure_id、矢量格式、宽高 mm、画布 px、基准字号、6 pt 下限、配色与栅格化说明；`sources[].sha256`/`bytes` 与 `cleaning` 节提供原始快照与清洗证据。

## 5. 图件校验项（verify_figure / verify_all）

| ID | 检查内容 | 失败后果 |
|-|-|-|
| V00 | SVG 能解析且包含基本元素 | FAIL |
| V01 | 容器：mm 宽度、viewBox、role=img、非空 title/desc、metadata generator/panels、无外部引用 | FAIL |
| V02 | 宽度为 89 mm 或 183 mm | 否则 WARN |
| V03 | 所有文本字号 ≥ 6 pt | FAIL |
| V04 | 字体栈含通用回退与 CJK 字族 | 否则 WARN |
| V05 | 图注存在于 `<desc>`、metadata 与可见文本，且可见文本不过短 | FAIL / WARN |
| V06 | metadata 面板数与图规格一致 | FAIL |
| V09 | 从源文件重新加载数据、图型已知 | FAIL |
| V10 | 由源行重算每根柱的 n、均值/中位数、误差（与图元 `data-*` 比对）；组内 n < 2 时重算无误差线，若图元却带误差值则报错；散点重算 r/斜率/截距（V10f） | FAIL |
| V11 | 每个图元的像素坐标与 metadata 中的尺度映射一致（容差 0.6 px） | FAIL |
| V12 | 误差线端点几何与数值一致 | FAIL |
| V13 | 轴标目与单位存在并与 spec 一致；刻度单调、数量与声明一致（V13t） | FAIL |
| V14 | 柱状/直方图零基线；非长度图自动通过；有 `zero_justification` 时 WARN | FAIL / WARN |
| V15 | 误差线类型在 legend 或 caption 中明确定义（SD / SEM / 95% CI 或对应中文） | FAIL |
| V16 | 图例条目覆盖全部系列（热图用颜色条标签，V21） | FAIL |
| V17 | 实际使用的系列颜色组合满足 CVD 区分度（≥ 12）；亮度差 < 10 需非颜色通道；tritan 不足 WARN（V17t） | FAIL / WARN |
| V18 | 图注包含该图型必需要素：柱状/分组柱（均值或中位数 + n）、箱线（IQR/四分位 + 中位数 + n）、直方图（组距/分箱 + n）、散点（Pearson/r/相关 + n）、折线（n）、热图（Pearson/r/相关 + n） | FAIL |
| V19 | 各柱 n 之和等于 `n_values`；剔除行 > 20% 时 WARN（V19w） | FAIL / WARN |
| V20 | 几何数值均为有限数 | FAIL |
| V21 | 热图颜色条（唯一、范围与声明一致、至少 3 个刻度标签）与每格印出的数值标签数量（热图 r 与成对 n 的复算在 V10，格位在 V11，格数在 V19） | FAIL |
| V22 | 显著性：spec 或元数据请求显著性时面板必须带 `significance` 块；由源行重算 `compare_groups` 并核对每组 n/均值、逐对 p_raw/p_adj/t/df/diff/cohen_d/ci95/stars/significant、omnibus、字母与 `untested`；核对图上 `sig-letter` 与 `sig-bracket` 和元数据一致（多余/篡改的字母或非显著对括号均报错）；宽表分组柱按序列内 Welch t（`structure=within_series`，全部配对合并 Holm）重算并核对；图注需含检验名（Welch/ANOVA/Kruskal）、校正名（Holm）与星号/字母阈值说明（缺定义仅 WARN） | FAIL / WARN |
| V23 | 画布边界：遍历 `<svg>` 下所有绘制的形状（rect/circle/line/polygon/polyline/path；跳过 defs/symbol/pattern/clipPath/mask/marker 内的定义与 `data-role="background"` 背景矩形），用元素包围盒核对是否超出 viewBox，容差 1 px；越界即 FAIL 并列出越界的图元与超出像素 | FAIL |

## 6. 结果契约校验项（verify_result）

| ID | 检查内容 | 失败后果 |
|-|-|-|
| R01 | `case_id` 与输入一致（字符串化比较） | FAIL |
| R02 | `status` 为非空字符串（`run` 写入 ok / needs_review / failed；needs_review 或 failed 由人工处理，不自动改写） | FAIL |
| R03 | `artifacts` 中列出的文件在输出目录存在且路径可解析 | FAIL |
| R04 | `sources`、`uncertainty`、`notes` 为非空列表/结构（逐项缺失给 WARN） | WARN |
| R05 | `output_contract` 每个字段都出现在结果中：缺失 → FAIL；值为 unmapped 占位 → WARN；无契约字段 → WARN | FAIL / WARN |

## 7. 多图与多面板

- 单图默认 89 mm；`vk_chart.render_figure({"figure_id": ..., "title": ..., "panels": [spec_a, spec_b]})` 生成 183 mm 多面板图（面板编号 p1、p2…），每个面板可来自不同源表；`verify_figure` 逐面板执行 V09–V21 与公共项。
- 箱线图每组叠画原始散点；分组柱同时给出颜色与纹理（如 3 个水平），超过 8 个系列违反 R8/R11。
- 自动多图：题面点名 ≥ 2 个图型族时，`run` 在主图通过后对每个其余族用 `build_family_chain`（族内最佳候选 + 最多 3 个回退）生成 `figure2.svg`/`figure2.html`/`plan2.json`（至多再一张 `figure3`），跳过同族与全部候选失败的族，并把 `figures`、`artifacts`、`export.figures`、`verification.figure`（含 `figures` 汇总与 `figureN/p1` 前缀的检查项）、`notes`、`uncertainty` 合并进主 `result.json`。
- 手工追加图件：`candidates` 查看候选，`plan --candidate N --figure-id figure2` + `render` 生成 `figure2.*` 并单独 `verify`；补登进 `result.json` 的 `artifacts`/`figure_files` 并在 `notes` 说明用途。
