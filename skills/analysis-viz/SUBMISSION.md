# analysis-viz · 科研数据可视化 Skill

玻尔 12 月赛题目 `Research Data Visualization`（challenge-9562cc8d，slug `analysis-viz`）的参赛作品。Skill 名 `analysis-viz`，内置工具集 `vizkit 1.0`（含可选显著性层 `vk_stats.py`），全部为 Python 标准库文本脚本，离线、确定性运行。

> 本文中的全部对比数字均来自随附自造合成样例（虚构电池老化数据）与本仓库单元测试的自测结果，**自造样例，不代表官方评分**，也不冒充正式案例结果。

## 好任务

科研数据可视化不是“画张图”，而是一条从原始数据表到可投稿图件的链条：确认数据口径（类型、缺失、重复、标识列）→ 判断分析目的与统计假设 → 选择图型与编码 → 标注坐标轴、单位、图例、误差线定义、样本量与图注 → 按目标格式导出 → 留下能被他人逐元素复核的证据。基础 Agent 的典型失败包括：图表类型与数据结构不匹配（无序分类用折线、把时间序列画成并列柱）、柱状图截断零基线、误差线不写清 SD/SEM/95% CI、图注缺 n、配色对色觉障碍与灰度打印不友好、字号过小、清洗与统计口径无记录导致换一台机器重跑就变样。这道题把上述高频、可检查的失败点变成 3 个固定案例上的实际交付：既要交可编辑图件，也要交与图上一个图元一一对应的数值、规则和校验证据，因此适合用一套规则化、可复验的 Skill 来稳定完成并公平对照。

## 好作品

`analysis-viz` 是一套“探查 → 选型 → 渲染 → 校验 → 契约落盘”的确定性流水线，入口为 `SKILL.md`，核心在 `scripts/`：

- `scripts/vizkit.py`：命令行 `inspect / candidates / plan / render / verify / run / demo`，一条命令把 `/input/case.json` + `task.md` 变成 `/app/output/result.json`、`figure1.svg`、`figure1.html`、`plan.json`、`verification.json`，带最多 4 个备选图型的回退链、契约形状的失败结果与未预期异常兜底（任何内部异常都会写出 `status: failed` 的 `result.json`，不会停在 `running`）；`candidates` 列出全部候选，`--candidate N --figure-id figureX` 可追加其他图型的图件；题面点名 ≥ 2 个图型族时，主图通过后再自动追加至多 2 张图（`figure2.svg`/`figure2.html`/`plan2.json`，最多到 `figure3`，每族一张并各自走族内回退链），合并 `figures`、`artifacts`、`export.figures`、`verification.figure`、`significance`、`notes` 与 `uncertainty`；执行了显著性检验时写出顶层 `significance`（方法、alpha、总览检验、逐对 p 原始/校正值、95% CI、Cohen d、星号与字母）。
- `scripts/vk_io.py`：读取 CSV/TSV/TXT（UTF-8/BOM → GB18030 → Latin-1 自动回退解码、`;`/制表符/竖线分隔符、重复列名、表头括号内未加引号逗号的合并修复 `header_repairs`（原始字节不变）、参差行）、JSON 表与 SQLite（自动发现 `case.json` 引用及输入目录内的数据），做列画像（数值/分类/日期、id-like 识别、缺失统计、重复行数、IQR 离群数、混入非数值文本计数、五数概括、Pearson/Spearman/OLS、分组与系列汇总、括号单位与 `columns` 单位提示）。
- `scripts/vk_plan.py`：规则 R1–R12 与意图识别（中英文：趋势、相关、分布、构成、排序、比较），对 7 种图型候选打分并输出 `rationale`、`alternatives`、`avoid`；题目点名的列优先进入候选（支持英文复数后缀，跳过通用词及 ash/phenols 等复合列名共享词；括号后缀表头用括号前短语匹配，复合列名兼容空格/下划线/连字符写法），目标感知散点（题面把某数值列写成响应：against/versus/vs、predict/explain/affect/determine/drive、related to/associated with/correlated with/regress/model、effect of X on Y、is the response/target/outcome 时只为该列生成 x=预测变量、y=响应 的候选并给 |r| 加权 4.0，题面点名的预测变量同样保留提及加分），小基数可重复非负整数列（如 wine `class` 1/2/3）作分组因子而不作数值轴，分组内单调的整数列（如 `cycle`）保持有序轴；多表时行数 < 5 的小表（疑似查找/元数据表）在另一表 ≥ 20 行时扣 3.0 分、题面点名的表名加 2.0 分；题面要求分组柱且 ≥ 2 个数值测度时生成宽表分组柱（`encoding.series`，最多 8 个测度，画布 183×95 mm）；热图上限 16 字段（≤ 9 字段按标签长度与格宽自适应 89×82/89×110/183×110/183×150/183×175 mm，> 9 字段固定 183×175 mm；长列名在轴上缩写、完整名保留在 `data-value` 与元数据；题面点明特征数而整数分组码不计入该数时分组码不进矩阵）；题面出现显著性/检验/p 值/星号/字母标记等要求（或契约含 tests/significance 等字段）时自动为柱状/分组柱/箱线候选开启 `stats.significance` 并解析 `alpha`（默认 0.05）；识别题面点名的多个图型族（`requested_charts`，区分分组柱）；再按字段名与字段描述把 `output_contract` 映射为结果字段（新增 `charts`、`code`、`significance`/`tests`、`interpretation`，含 `cleaning`、`export` 等），未识别字段显式标记 `status: unmapped`；`code` 字段的 `reproduce_command` 为可直接执行的 `python3 /skills/weekly-skill/scripts/vizkit.py run /input/case.json --outdir /app/output`。
- `scripts/vk_chart.py`：纯标准库生成自包含 SVG（89 mm 单面板 / 183 mm 多面板、viewBox、`role="img"`、`<title>/<desc>`、内嵌 `<metadata id="vizkit-meta">` 记录坐标轴/图元数值/统计量，图元带 `data-*` 源值）与内联 SVG 的 HTML 预览；覆盖柱状、分组柱（含按 `encoding.series` 融表的宽表多测度分组柱）、折线、散点（含 OLS 与 r）、箱线、直方图、相关热图（≤ 9 字段自适应画布、长标签缩写），固定 Okabe-Ito 配色与线型/点形/纹理辅助通道，自动生成含 n 与统计量的图注；柱状/分组柱/箱线开启显著性时另绘制紧凑字母（`data-role="sig-letter"`），简单柱状图对显著对绘制嵌套括号与星号（`sig-bracket`/`sig-stars`），并把每对检验的 `diff/se/t/df/p_raw/p_adj/ci95/cohen_d/stars` 与字母写入面板元数据 `significance` 与 `data-*` 属性；宽表分组柱按测度序列内 Welch t + 全部配对合并 Holm 标字母（`structure: within_series`），图注逐序列列出总览（最多前 3 个）；值轴不含 0 时柱底贴齐轴边界，图元不越出画布。
- `scripts/vk_stats.py`：纯标准库显著性层：双侧 Welch t 检验（不完全 beta 函数求 p）、one-way ANOVA（F 分布生存函数）、Kruskal-Wallis（含结校正卡方近似）、Holm 步降校正、星号（`*`/`**`/`***`/`ns`，阈值 alpha、alpha/5、alpha/100）、精确最大团算法的紧凑字母标记（≤ 8 组）；`compare_groups` 对不足两组 n ≥ 3 或超过 8 组返回 None，小组列入 `untested` 不检验；`compare_groups_within(series_names, buckets, ...)` 处理宽表多测度分组柱：在每个测度序列内部做两两 Welch t 检验（每组 n ≥ 3），全部序列的所有 p 值合并做一次 Holm 校正，字母按序列内生成，结果带 `structure: "within_series"` 与 `per_series` 逐序列总览。
- `scripts/vk_check.py`：从源数据重算并逐元素校验：V01–V23（在容器、字号 ≥ 6 pt、单位轴标目、零基线、误差线定义、图例覆盖、色觉/灰度区分度、图注要素、图元数值与像素几何、热图颜色条与格值、n 守恒等基础上，V22：按源行重算显著性检验并核对元数据、检出的字母/括号标记与图注定义，宽表分组柱按序列内 Welch t 与合并 Holm 重算，篡改 p 值或缺少显著性块即 FAIL，图注未定义检验/校正/阈值仅 WARN；V23：遍历全部绘制图元（跳过 defs/clipPath 等定义节点与背景矩形），用包围盒核对是否越出 viewBox，容差 1 px，越界即 FAIL 并列出越界图元与超出像素）与 R01–R05（`case_id`、状态、产物落盘、来源/不确定性/备注、契约字段齐全）；`verify` 可独立重跑。
- `scripts/vk_style.py`：Okabe-Ito 调色板、Lab 色差与色盲/灰度模拟、发散色标、nice 刻度与对数轴、日期解析、确定性的文本宽度估算。

适用条件：`/input` 下有 `case.json`、`task.md` 与 CSV/JSON/SQLite 表格；输出写入 `/app/output`。调用方式：

```sh
python3 -B /skills/weekly-skill/scripts/vizkit.py run /input/case.json --input-dir /input --task-file /input/task.md --outdir /app/output
```

`SKILL.md` 另外写清了分步命令（含 `candidates` 与 `--candidate/--figure-id`、多图任务自动追加与手工补图、`stats.significance`/`alpha` 用法与字母/星号/括号含义）、如何阅读 FAIL/WARN 并编辑 `plan.json` 重跑、如何补全 unmapped 契约字段、多面板 Python API 与已知限制（不直接栅格化 PNG/PDF、不做单位换算、显著性层只覆盖 Welch t + Holm 与 ANOVA/Kruskal 总览且假定独立/近似正态、自动选型为启发式等）。`references/rules.md` 给出 R1–R12 与 V/R 校验项全表，`references/contract.md` 给出 `plan.json`/`result.json` 字段、字段映射表与边界情况，`assets/demo_case.json` 是标明虚构的合成示例输入说明。`result.json` 的 `sources` 记录每个源文件的 `sha256`/`bytes`/`encoding` 原始快照，`cleaning` 记录重复行、参差行、缺失列、IQR 离群点与非数值编码的处置口径（只报告不静默删除），`export` 记录矢量格式、mm 尺寸、字号下限与栅格化说明。

## 好效果

以下均为自造合成样例（虚构的 3 种电池体系 × 12 次循环，36 行，见 `demo` 子命令生成）与本仓库测试的自测数字；**自造样例，不代表官方评分**。

复现命令：

```sh
python3 -B scripts/vizkit.py demo --outdir /tmp/vizkit-demo      # 在 Skill 目录内运行
python -B -m unittest discover -s tests -p test_analysis_viz_skill.py   # 在仓库根目录运行
```

1. 方法对照（同一份合成数据）：

| 做法 | 图型/规则 | 图件校验（16 项） | 未通过项 |
|-|-|-|-|
| 本 Skill 自动流水线 | 折线图，R5（x=cycle，y=capacity_mAh，颜色+点形+线型区分 chemistry） | 16 通过 / 0 警告 / 0 失败 | 无 |
| 朴素做法（均值柱、无误差线、去掉零基线、5 pt 字号、默认红绿蓝） | 柱状图 | 13 通过 / 0 警告 / 3 失败 | V03（字号 < 6 pt）、V14（长度编码缺零基线）、V18（图注缺 n 与误差线定义） |

   完整结果契约校验（图件 + 结果）：本 Skill 为 22 通过 / 1 警告 / 0 失败，唯一警告是 `thumbnail` 字段未做自动映射（占位并说明，不伪造位图）。

2. 配色可读性（CIE Lab 色差，阈值：protan/deutan 最小 ΔE ≥ 12，亮度差 < 10 需辅助通道）：

| 配色 | 最小 protan ΔE | 最小 deutan ΔE | 最小 tritan ΔE | 最小 ΔL* |
|-|-|-|-|-|
| Okabe-Ito 三色 `#0072B2 #E69F00 #009E73` | 51.6 | 55.7 | 17.0 | 11.8 |
| 朴素红绿蓝 `#D62728 #2CA02C #1F77B4` | 37.6 | 7.3（低于 12） | 17.9 | 1.1（低于 10） |

3. 可复现性：两次独立运行（不同输出目录）逐字节一致，五件产物大小与 sha256（前 16 位）为：`figure1.svg` 16,963 B `512667e64025cd56`、`figure1.html` 20,489 B `e46dd534a0664961`、`plan.json` 2,641 B `a12d57ec1eeea568`、`verification.json` 4,448 B `6e005945f1a2ab71`、`result.json` 15,607 B `1294884de30495f6`；朴素对照图 `naive_bars.svg` 7,196 B `600bec5f6f38a82e`。完整 sha256 记录在 `result.json` 的 `artifacts` 与 `sources`（原始数据快照）中并逐项校验。

4. 单元测试：`tests/test_analysis_viz_skill.py` 共 88 个用例全部通过（16 个读入/统计、7 个配色/刻度、15 个规则选型、8 个图型渲染与校验、11 个流水线/CLI/失败路径/确定性/证据/演示、4 个显著性统计函数、9 个契约别名与显著性/多图规划、5 个显著性渲染与 V22 复核、2 个多图流水线、6 个鲁棒规划与画布自适应、5 个宽表系列校验与 V23 画布边界）。测试覆盖：BOM 与分号/竖线分隔、GB18030 中文 CSV 自动回退解码（含端到端出图并标注 encoding fallback）、参差行、JSON 四种表形状、SQLite 单表/多表/查询、缺失与非法数值、重复行与 IQR 离群与混合数值列画像、分组/系列汇总、7 种图型的渲染与 V 检查、多面板 183 mm 与 HTML、朴素柱状图恰好 3 项失败、篡改图元数值或几何分别触发 V10/V19 与 V11、朴素色板仅触发 V17、删去误差线定义触发 V15、零基线理由将 V14 降为 WARN、坏 SVG 触发 V00/V01/V05/V06、SQLite 案例端到端、仅文本表失败路径仍写契约形状结果、未预期异常兜底写 `status: failed`、`cleaning`/`export`/源文件 sha256 与 bytes 证据、题目点名列优先与英文复数匹配、整数编码分组因子（wine 类 `class` 不当数值轴）、`candidates` 与 `--candidate N`/`--figure-id` 越界报错、CLI 全链路与 `demo` 报告。新增覆盖：分布函数与 Welch/ANOVA/Kruskal、Holm/星号/最大团字母与 `compare_groups`；`output_contract` 同义键/嵌套 schema/容器抽取及字段名与描述回退映射；显著性中英文触发与 `alpha` 解析、未要求时不开启、极小查找表降权、热图 13 字段放宽画布与 > 16 字段报错、箱线族多图链；柱状显著性字母/括号/星号与 V22 独立重算一致、分组柱只标字母且单观测组不误报（V10 修复）、箱线 `alpha = 0.01`、篡改 `p_adj` 精确触发 V22 FAIL、缺显著性块 FAIL 与自定义图注缺定义 WARN；多图任务（bar + scatter）产物清单与 sha256、合并校验 0 失败、契约 7 字段全部映射（含 `charts`/`code`/`tests`/`interpretation`）、顶层 `significance` 与 `export.figures`、两次运行逐字节一致，以及单图结果不出现多图/显著性多余键。再次新增覆盖：表头括号内未加引号逗号的合并修复（`header_repairs` 进入 `sources`/`cleaning`/`notes`）、`short_label` 缩写与自动标题、目标感知散点（against/versus 与 affect 线索都保持响应在 y）、`mentioned_counts` 识别英文数字并排除整数分组码、热图 ≤ 9 字段自适应画布（4 短名 89×82、13 短名 183×175、9 长名 183 宽）、宽表分组柱序列内 Welch t + 合并 Holm 与 V22/V23 独立重算（篡改 `p_adj` 只触发 V22 FAIL）、宽表规划 183×95 画布与标题、热图缩写标签与完整名元数据、V23 注入越界矩形只触发 V23 FAIL（背景矩形不计）、端到端修复+宽表分组柱+热图流水线（`significance.panels[].structure = within_series` 与 `per_series`）；本轮补测：`code` 的复现命令可被 CLI 解析且不再使用无效的 `--case`、目标散点优先选择题面点名的预测变量（同时响应保持在 y）、列名提及不因共享词 `ash`/`phenols` 跨列误命中并可匹配 `Fly Ash (component 3)…`/`Age (day)`/`total_phenols` 等表头。

已知不足：未在隐藏的 3 个官方固定案例上运行（由平台执行）；无 PNG/PDF 栅格化与字体嵌入能力（交付 SVG + HTML 文本图稿）；自动选型是启发式规则，遇到题目未点名图型、字段语义模糊或特殊领域图（森林图、生存曲线、地图等）时需要按 `SKILL.md` 第 4 节手工调整 `plan.json` 或扩展脚本；小基数整数编码列的分组判定（2–12 个水平、可重复、非负）也是启发式，若语义上应作连续测量可在 `plan.json` 中改回数值轴；不做单位换算；宽表多测度分组柱把多个测度放在同一条原始值轴，仅在同一测度序列内比较柱高（写入 `uncertainty`）；目标列识别与表头合并也是启发式（只识别有限英文线索；表头只在数据行等宽且括号可重新配平时合并，否则仍按参差/重复列名原样报告）；显著性层为可选补充，仅覆盖两两双侧 Welch t 检验 + Holm 校正、k ≥ 3 组时的 one-way ANOVA 与 Kruskal-Wallis 总览、≤ 8 组紧凑字母与每组 n ≥ 3 的检验（分组柱只标字母不画括号，宽表分组柱为序列内 Welch t 且全部配对合并 Holm，重复测量/双向方差分析、混合模型、Dunn/Tukey 事后检验不在范围内，假定观测独立且近似正态并写入 `uncertainty`）；多图自动追加仅针对题面明确点名的图型族（至多 2 张附加图、每族一张单面板），未点名图型族或需要组合面板时仍按 `SKILL.md` 手工补图表或使用 Python API。
