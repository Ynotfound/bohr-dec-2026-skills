# analysis-viz · 科研数据可视化 Skill

玻尔 12 月赛题目 `Research Data Visualization`（challenge-9562cc8d，slug `analysis-viz`）的参赛作品。Skill 名 `analysis-viz`，内置工具集 `vizkit 1.0`，全部为 Python 标准库文本脚本，离线、确定性运行。

> 本文中的全部对比数字均来自随附自造合成样例（虚构电池老化数据）与本仓库单元测试的自测结果，**自造样例，不代表官方评分**，也不冒充正式案例结果。

## 好任务

科研数据可视化不是“画张图”，而是一条从原始数据表到可投稿图件的链条：确认数据口径（类型、缺失、重复、标识列）→ 判断分析目的与统计假设 → 选择图型与编码 → 标注坐标轴、单位、图例、误差线定义、样本量与图注 → 按目标格式导出 → 留下能被他人逐元素复核的证据。基础 Agent 的典型失败包括：图表类型与数据结构不匹配（无序分类用折线、把时间序列画成并列柱）、柱状图截断零基线、误差线不写清 SD/SEM/95% CI、图注缺 n、配色对色觉障碍与灰度打印不友好、字号过小、清洗与统计口径无记录导致换一台机器重跑就变样。这道题把上述高频、可检查的失败点变成 3 个固定案例上的实际交付：既要交可编辑图件，也要交与图上一个图元一一对应的数值、规则和校验证据，因此适合用一套规则化、可复验的 Skill 来稳定完成并公平对照。

## 好作品

`analysis-viz` 是一套“探查 → 选型 → 渲染 → 校验 → 契约落盘”的确定性流水线，入口为 `SKILL.md`，核心在 `scripts/`：

- `scripts/vizkit.py`：命令行 `inspect / candidates / plan / render / verify / run / demo`，一条命令把 `/input/case.json` + `task.md` 变成 `/app/output/result.json`、`figure1.svg`、`figure1.html`、`plan.json`、`verification.json`，带最多 4 个备选图型的回退链、契约形状的失败结果与未预期异常兜底（任何内部异常都会写出 `status: failed` 的 `result.json`，不会停在 `running`）；`candidates` 列出全部候选，`--candidate N --figure-id figureX` 可追加其他图型的图件。
- `scripts/vk_io.py`：读取 CSV/TSV/TXT（UTF-8/BOM → GB18030 → Latin-1 自动回退解码、`;`/制表符/竖线分隔符、重复列名、参差行）、JSON 表与 SQLite（自动发现 `case.json` 引用及输入目录内的数据），做列画像（数值/分类/日期、id-like 识别、缺失统计、重复行数、IQR 离群数、混入非数值文本计数、五数概括、Pearson/Spearman/OLS、分组与系列汇总、括号单位与 `columns` 单位提示）。
- `scripts/vk_plan.py`：规则 R1–R12 与意图识别（中英文：趋势、相关、分布、构成、排序、比较），对 7 种图型候选打分并输出 `rationale`、`alternatives`、`avoid`；题目点名的列优先进入候选（支持英文复数后缀），小基数可重复非负整数列（如 wine `class` 1/2/3）作分组因子而不作数值轴，分组内单调的整数列（如 `cycle`）保持有序轴；再按字段名把 `output_contract` 映射为结果字段（含 `cleaning`、`export`），未识别字段显式标记 `status: unmapped`。
- `scripts/vk_chart.py`：纯标准库生成自包含 SVG（89 mm 单面板 / 183 mm 多面板、viewBox、`role="img"`、`<title>/<desc>`、内嵌 `<metadata id="vizkit-meta">` 记录坐标轴/图元数值/统计量，图元带 `data-*` 源值）与内联 SVG 的 HTML 预览；覆盖柱状、分组柱、折线、散点（含 OLS 与 r）、箱线、直方图、相关热图，固定 Okabe-Ito 配色与线型/点形/纹理辅助通道，自动生成含 n 与统计量的图注。
- `scripts/vk_check.py`：从源数据重算并逐元素校验：V01–V21（容器、字号 ≥ 6 pt、单位轴标目、零基线、误差线定义、图例覆盖、色觉/灰度区分度、图注要素、图元数值与像素几何、热图颜色条与格值、n 守恒等）与 R01–R05（`case_id`、状态、产物落盘、来源/不确定性/备注、契约字段齐全）；`verify` 可独立重跑。
- `scripts/vk_style.py`：Okabe-Ito 调色板、Lab 色差与色盲/灰度模拟、发散色标、nice 刻度与对数轴、日期解析、确定性的文本宽度估算。

适用条件：`/input` 下有 `case.json`、`task.md` 与 CSV/JSON/SQLite 表格；输出写入 `/app/output`。调用方式：

```sh
python3 -B /skills/weekly-skill/scripts/vizkit.py run /input/case.json --input-dir /input --task-file /input/task.md --outdir /app/output
```

`SKILL.md` 另外写清了分步命令（含 `candidates` 与 `--candidate/--figure-id` 多图用法）、如何阅读 FAIL/WARN 并编辑 `plan.json` 重跑、如何补全 unmapped 契约字段、多面板 Python API 与已知限制（不直接栅格化 PNG/PDF、不做单位换算与显著性检验、自动选型为启发式等）。`references/rules.md` 给出 R1–R12 与 V/R 校验项全表，`references/contract.md` 给出 `plan.json`/`result.json` 字段、字段映射表与边界情况，`assets/demo_case.json` 是标明虚构的合成示例输入说明。`result.json` 的 `sources` 记录每个源文件的 `sha256`/`bytes`/`encoding` 原始快照，`cleaning` 记录重复行、参差行、缺失列、IQR 离群点与非数值编码的处置口径（只报告不静默删除），`export` 记录矢量格式、mm 尺寸、字号下限与栅格化说明。

## 好效果

以下均为自造合成样例（虚构的 3 种电池体系 × 12 次循环，36 行，见 `demo` 子命令生成）与本仓库测试的自测数字；**自造样例，不代表官方评分**。

复现命令：

```sh
python3 -B scripts/vizkit.py demo --outdir /tmp/vizkit-demo      # 在 Skill 目录内运行
python -B -m unittest discover -s tests -p test_analysis_viz_skill.py   # 在仓库根目录运行
```

1. 方法对照（同一份合成数据）：

| 做法 | 图型/规则 | 图件校验（15 项） | 未通过项 |
|-|-|-|-|
| 本 Skill 自动流水线 | 折线图，R5（x=cycle，y=capacity_mAh，颜色+点形+线型区分 chemistry） | 15 通过 / 0 警告 / 0 失败 | 无 |
| 朴素做法（均值柱、无误差线、去掉零基线、5 pt 字号、默认红绿蓝） | 柱状图 | 12 通过 / 0 警告 / 3 失败 | V03（字号 < 6 pt）、V14（长度编码缺零基线）、V18（图注缺 n 与误差线定义） |

   完整结果契约校验（图件 + 结果）：本 Skill 为 21 通过 / 1 警告 / 0 失败，唯一警告是 `thumbnail` 字段未做自动映射（占位并说明，不伪造位图）。

2. 配色可读性（CIE Lab 色差，阈值：protan/deutan 最小 ΔE ≥ 12，亮度差 < 10 需辅助通道）：

| 配色 | 最小 protan ΔE | 最小 deutan ΔE | 最小 tritan ΔE | 最小 ΔL* |
|-|-|-|-|-|
| Okabe-Ito 三色 `#0072B2 #E69F00 #009E73` | 51.6 | 55.7 | 17.0 | 11.8 |
| 朴素红绿蓝 `#D62728 #2CA02C #1F77B4` | 37.6 | 7.3（低于 12） | 17.9 | 1.1（低于 10） |

3. 可复现性：两次独立运行（不同输出目录）逐字节一致，五件产物大小与 sha256（前 16 位）为：`figure1.svg` 16,963 B `512667e64025cd56`、`figure1.html` 20,489 B `e46dd534a0664961`、`plan.json` 2,641 B `a12d57ec1eeea568`、`verification.json` 4,257 B `0aa21837357afb73`、`result.json` 15,374 B `13f3f40fd0e63849`；朴素对照图 `naive_bars.svg` 7,197 B `1e01f12dce7458ff`。完整 sha256 记录在 `result.json` 的 `artifacts` 与 `sources`（原始数据快照）中并逐项校验。

4. 单元测试：`tests/test_analysis_viz_skill.py` 共 57 个用例全部通过（16 个读入/统计、7 个配色/刻度、15 个规则选型与契约映射、8 个图型渲染与校验、11 个流水线/CLI/失败路径/确定性/证据/演示）。测试覆盖：BOM 与分号/竖线分隔、GB18030 中文 CSV 自动回退解码（含端到端出图并标注 encoding fallback）、参差行、JSON 四种表形状、SQLite 单表/多表/查询、缺失与非法数值、重复行与 IQR 离群与混合数值列画像、分组/系列汇总、7 种图型的渲染与 V 检查、多面板 183 mm 与 HTML、朴素柱状图恰好 3 项失败、篡改图元数值或几何分别触发 V10/V19 与 V11、朴素色板仅触发 V17、删去误差线定义触发 V15、零基线理由将 V14 降为 WARN、坏 SVG 触发 V00/V01/V05/V06、SQLite 案例端到端、仅文本表失败路径仍写契约形状结果、未预期异常兜底写 `status: failed`、`cleaning`/`export`/源文件 sha256 与 bytes 证据、题目点名列优先与英文复数匹配、整数编码分组因子（wine 类 `class` 不当数值轴）、`candidates` 与 `--candidate N`/`--figure-id` 越界报错、CLI 全链路与 `demo` 报告。

已知不足：未在隐藏的 3 个官方固定案例上运行（由平台执行）；无 PNG/PDF 栅格化与字体嵌入能力（交付 SVG + HTML 文本图稿）；自动选型是启发式规则，遇到题目未点名图型、字段语义模糊或特殊领域图（森林图、生存曲线、地图等）时需要按 `SKILL.md` 第 4 节手工调整 `plan.json` 或扩展脚本；小基数整数编码列的分组判定（2–12 个水平、可重复、非负）也是启发式，若语义上应作连续测量可在 `plan.json` 中改回数值轴；不做单位换算与显著性检验。
