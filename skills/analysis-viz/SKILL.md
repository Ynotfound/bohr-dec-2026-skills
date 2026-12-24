---
name: analysis-viz
description: "科研数据可视化：从原始数据表到可投稿图件和可复核结果。用于探查表格结构与单位、按规则选择图型（柱状、分组柱、折线、散点、箱线、直方图、相关热图）、用标准库确定性生成 SVG 与 HTML 文本图稿、校验坐标轴/单位/刻度/误差线/配色/字号/图注与画布边界（V01–V23），按需做组间显著性检验与标记（Welch t 检验、Holm 校正、ANOVA/Kruskal-Wallis 总览、字母/星号/括号；宽表多测度分组柱按序列内检验并合并校正），并核对 result.json 输出契约；多图任务自动追加第二、三张图。Use for research data visualization: profiler, rule-based chart selection (target-aware scatter, wide grouped bars, adaptive heatmap canvas with short axis labels), deterministic SVG/HTML figure generation and element-by-element verification against source rows (incl. canvas-bounds check V23), header-comma repair, significance testing and annotation (Welch t-tests within series, pooled Holm adjustment, compact letters and brackets), multi-figure tasks, CVD-safe palette check, caption and output_contract checks."
---

# Analysis Viz · 科研数据可视化

把 `/input/case.json` 指定的科研数据表做成一张可投稿/可正式报告的矢量图，同时交付可复核的 `result.json`。所有脚本只依赖 Python 3.11 标准库，离线、确定性：相同输入得到逐字节相同的输出。先读实际文件，再规划、出图、校验、落盘；不要凭空补造数据，也不要相信未经校验的自动选型。

## 1. 读材料并尽早落盘

1. 实际打开 `/input/case.json`、`/input/task.md` 和 `/input` 下所有数据文件（CSV/TSV/TXT、JSON 表、SQLite 数据库）。字段含义、单位、`case_id`、`output_contract` 均以实际文件为准；先登记任务文本里的分析目的（趋势/相关/分布/构成/排序/比较）与必须交付的字段。
2. 在 `/app/work` 工作，把最终文件写入 `/app/output`（可用环境变量 `VIZKIT_OUT` 或 `--outdir` 指定）。`run` 会先写一份契约形状的 `status: running` 结果，结束时用完整结果覆盖，因此中断也不会没有文件。
3. 保留原始 `case_id`。`output_contract` 中每个字段都要出现在 `result.json`：能自动映射的填结果，不能映射的写 `{"status": "unmapped", "spec": ..., "reason": ..., "suggested": ...}`，后续人工补全，不得删字段或编造内容。

## 2. 运行工具

`S=/skills/weekly-skill`（普通环境指向本目录；脚本在 `$S/scripts/`）。

```sh
# 一步出结果（推荐先跑这个）
python3 -B "$S/scripts/vizkit.py" run /input/case.json --input-dir /input --task-file /input/task.md --outdir /app/output

# 分步：探查 → 候选 → 计划 → 出图 → 复核
python3 -B "$S/scripts/vizkit.py" inspect /input/case.json --input-dir /input --task-file /input/task.md
python3 -B "$S/scripts/vizkit.py" candidates /input/case.json --input-dir /input --task-file /input/task.md
python3 -B "$S/scripts/vizkit.py" plan /input/case.json --input-dir /input --task-file /input/task.md --out /app/work/plan.json
python3 -B "$S/scripts/vizkit.py" render /app/work/plan.json --input-dir /input --outdir /app/output
python3 -B "$S/scripts/vizkit.py" verify /app/work/plan.json --input-dir /input --outdir /app/output --result /app/output/result.json --case /input/case.json --out /app/output/verification.json
```

- `inspect`：列出每张表的列类型（numeric/categorical/datetime）、缺失数、重复行数、唯一值、单位、IQR 离群数与 id-like 列，给出 `recommended`（chart、rule、score、encoding、stats、rationale、alternatives、avoid）与 `errors`。
- `candidates`：列出全部候选（`index`、chart、rule、score、encoding、why），加 `--json` 输出机器可读结构；多图组合时用它挑下一个图型。
- `plan`：把选型与编码写成可编辑的 `plan.json`（含 `plan_candidates` 备选）；`--candidate N` 选第 N 个候选（默认 0），`--figure-id` 设产物前缀（默认 `figure1`），`--title`/`--caption` 覆盖标题图注。
- `render`：生成 `<figure_id>.svg` 与 `<figure_id>.html` 文本图稿（柱状/分组柱/箱线请求显著性时同时写入字母、星号与括号标注；宽表多测度分组柱按 `encoding.series` 把多个测度列融成序列，每个序列一种颜色 + 纹理）。
- `verify`：从源数据重算并逐元素校验 SVG（V01–V23；V22 独立重算显著性检验并核对元数据、图上标记与图注；V23 检查所有图元是否越出 viewBox 画布，容差 1 px），加 `--result/--case` 时再校验 `result.json` 契约（R01–R05）。
- `run`：探查 → 选型 → 出图 → 校验 → 写 `result.json`，并带最多 4 个备选图型的回退链；同样支持 `--candidate N` 与 `--figure-id`。题面点名 ≥ 2 个图型族时，主图通过后再自动生成至多 2 张追加图（`figure2.svg`/`figure2.html`/`plan2.json`，最多到 `figure3`）并合并校验。退出码 `0`=ok，`1`=needs_review，`2`=failed。
- `demo`：在 `--outdir`（默认 `out/demo`）生成虚构合成案例并对照朴素做法，见第 6 节。

## 3. 选型与编码规则（R1–R12）

详见 [规则表](references/rules.md) 与 [契约与接口](references/contract.md)。要点：

- **R1** 标识列（行号、唯一整数键）不参与任何编码。
- 小基数、可重复的非负整数列（如 wine 的 `class` 1/2/3）按分组因子使用：可作柱状/箱线/分组柱的 x 与散点/线图的颜色，但不作散点/折线/直方图的数值轴，仍保留在相关热图中；在分组内单调递增的整数列（如 `cycle`）视为有序数值轴，不当作分组因子。
- **R2** 一个分类列 + 一个数值列，比较/排序/构成 → 柱状图（均值或中位数，分组有重复时带误差线）；第二个分类因子 → 分组柱（同时用颜色 + 纹理区分）；题面要求分组柱且 ≥ 2 个数值测度时，把最多 8 个测度列融成 `encoding.series` 宽表分组柱（每根柱 = 该测度在组内的均值，画布 183×95 mm）。
- **R3** 两个数值列，关系问题 → 散点图 + OLS 直线 + Pearson r 与 n；|r| 很弱的列对会被降分。题面把某个数值列写成响应/目标（`against`/`versus`/`vs`、`predict`/`explain`/`affect`/`determine`/`drive`、`related to`/`associated with`/`correlated with`/`regress`/`model`、`effect of X on Y`、`is the response/target/outcome`）时，只为该列生成 `x=预测变量, y=响应` 的散点候选并给 |r| 加权 4.0，不再生成反向组合。
- **R4** 3–16 个数值列（最多取前 16 个），相关/矩阵问题 → 相关热图（成对完整观测 Pearson r，发散色标，格内印数值）。画布按标签长度与字段数自适应：≤ 9 字段依次尝试 89×82 → 89×110 → 183×110 → 183×150 → 183×175 mm，取第一个格宽 ≥ 15 px 的规格；> 9 字段固定 183×175 mm。长列名在坐标轴上显示缩写（去掉尾部括号单位、折叠空白、超过 32 字符截断加省略号，重名时回退全名），完整列名保留在 `data-value`、元数据 `display_labels`/`stats.fields` 与 `result.json` 中，图注注明已缩写。若题面点明特征数（如 “nine numeric variables”“13 chemical features”），而某整数分组码列（如 `class`）不计入该数且恰有相应数量的非编码数值列，则分组码留作分组因子、不进相关矩阵。
- **R5** 日期/单调有序数值作 x + 数值 y，趋势问题 → 折线；无序分类绝不用折线。
- **R6** 分类 + 数值且问分布 → 箱线图（中位数、IQR、1.5×IQR 须、离群点）。
- **R7** 单个数值列且问分布 → 直方图（Freedman–Diaconis 或 Sturges 分箱，图注写明组距与规则）。
- **R8–R12** 颜色组 ≤ 8；长度编码（柱状/直方图）必须含零基线；柱状值轴不用对数；热图 ≤ 16 字段；所有图注含 n 与统计量、Okabe-Ito 色盲友好配色、字号 ≥ 6 pt、单面板宽 89 mm / 多面板 183 mm。

规则评分 = 基础分 + 分析目的加权 + 题目点名图型（+6）+ 题目点名列名（每个 +1.5）+ 热图矩阵加分 + 散点 |r| 加分；同分按 rule、chart、encoding 排序，保证可复现。`plan.rationale` 记录加分来源，`plan.alternatives` 给出其他图型及未选原因，`plan.avoid` 列出应避免的做法。候选生成时，题目文本点名的列优先进入柱状/箱线/散点/折线/直方图候选（英文列名匹配不区分大小写、容许复数后缀，跳过通用词如 `data`/`value`/`group`/`feature`/`unit`/`day` 及 `ash`/`phenols` 等复合列名共享词；带括号后缀的表头用括号前短语匹配（如 `Fly Ash (component 3)…`、`Age (day)`），复合列名兼容空格/下划线/连字符写法，如 `sites` 命中 `site`），散点与折线跳过 `y == x` 的自相关组合；散点对题面所指响应列的 |r| 加权 4.0（其余 2.0）；目标感知散点只生成 x=预测变量、y=响应 的候选，题面点名的预测变量仍获得提及加分。多表时，行数 < 5 的小表（疑似查找/元数据表）在另一表 ≥ 20 行的情况下扣 3.0 分，题面点名的表名（非 SQLite `文件#表` 形式）加 2.0 分。题面出现显著性要求（`significan`、p 值/p 值比较、t 检验、ANOVA、Kruskal、Welch、Holm/Bonferroni、假设检验、显著性/星号/字母标记等，或 `output_contract` 含 tests/significance/p_values 等字段）时自动为柱状/分组柱/箱线候选开启 `stats.significance`，`alpha = 0.01` 或 `显著性水平 0.01` 写入 `stats.alpha`（默认 0.05）；未要求时不开启。

## 4. 复核与调整

先读 `verification.json` 的 FAIL / WARN 细节，再决定是否交付：

- 自动选型不符合题意（例如题目明确要求某种图或指定列）：直接编辑 `plan.json` 的 `chart`/`source`/`encoding`/`stats`/`options`/`axes`/`caption`/`title` 后重跑 `render` 与 `verify`；不要手改 SVG 数值——SVG 中每个图元带 `data-*` 源值，改动会被 V10/V11/V19 查出。
- 需要多张图：题面点名多个图型族（如“bar chart … scatter plot”/“柱状图…热图”）时 `run` 自动追加 `figure2`/`figure3`（各自 `figureN.svg`、`figureN.html`、`planN.json`，≤ 2 张，跳过与主图同族及无法成图的族，每族按族内最佳候选及回退链生成），并把全部产物登记进 `result.json`；若只点名一个图型族或想手工补图，用 `candidates` 看排名，再 `plan --candidate N --figure-id figure2 --out /app/work/plan2.json` → `render` → `verify`，把 `figure2.svg`、`figure2.html`、`plan2.json` 增补进 `result.json` 的 `artifacts` 与 `figure_files`，并在 `notes` 说明用途。
- `stats`：`aggregate` 取 `mean`（默认）或 `median`；`error_bar` 取 `sd`（默认）、`sem`、`ci95` 或 `none`（组内 n < 2 时不出误差线）。`significance: true`（或放在 `options.significance`）时对柱状/分组柱/箱线做组间检验：两两双侧 Welch t 检验（原始观测）+ Holm 校正，星号阈值 `alpha`、`alpha/5`、`alpha/100`，k ≥ 3 组另给 one-way ANOVA 与 Kruskal-Wallis 总览，最大团算法生成紧凑字母标记（≤ 8 组），每组 n < 3 不检验并列入 `untested`；`stats.alpha` 设显著性水平（0.0001–0.2，默认 0.05）。分组柱只在柱顶加字母，简单柱状图另加带星号的括号，箱线图只加字母。宽表多测度分组柱（`encoding.series`）在每个测度序列内部做两两 Welch t 检验（组内 n ≥ 3），把所有序列的全部 p 值合并做一次 Holm 校正，字母在每个序列内计算（`structure: within_series`，配对标签 `cat|series`），图注逐序列列出总览（最多前 3 个，其余在 `result.json`）。图注写出检验方法、校正、总览统计量、显著对数以及字母/星号/阈值含义。误差线必须在图例或图注中写明含义（V15）。
- `options`：`zero_baseline`（柱状默认 true）、`zero_justification`（确需截断基线时写明理由，V14 由 FAIL 降为 WARN）、`regression`（散点默认 true）、`fields`（热图字段，≤ 16）、`significance`/`significance_alpha`（等价于 `stats.significance`/`stats.alpha`）。箱线、柱状等分面多面板可调用 Python API `vk_chart.render_figure({"panels": [...]})`（183 mm）。
- 常见 FAIL 的修法：V03 字号过小 → 提高 `font_pt`；V14 柱状缺零基线 → 开启 `zero_baseline` 或给出 `zero_justification`；V15 误差线无定义 → 改图注或 `error_bar`；V17 配色区分度不足 → 用默认 Okabe-Ito（≥ 8 组会被截断并提示，需合并类别或分面）；V18 图注缺少 n / 统计量 → 补写或让自动图注生效；V22 显著性标注与元数据不一致或重算 p 值不符 → 用带 `significance` 的 plan 重新渲染，不要手改星号/字母（图注未定义检验/校正/阈值只会 WARN）；V23 图元越出画布 → 恢复 `width_mm`/`height_mm` 或缩短 `title`/`caption`（默认自动选型不会越界）；R05 契约字段未映射 → 在 `result.json` 中补全并重跑 `verify`。
- WARN 不等于失败，但要在 `result.json` 的 `uncertainty`、`notes` 或未映射字段中如实说明。`status` 为 `needs_review` 时不得改写成 `ok`。

## 5. 输出契约

`/app/output/result.json` 必含：`case_id`、`status`（ok / needs_review / failed）、`generator`、`artifacts`（`figure1.svg`、`figure1.html`、`plan.json`、`verification.json`，多图时还有 `figure2.svg`、`figure2.html`、`plan2.json`…，各带 bytes 与 sha256）、`figures`（每图 chart、encoding、stats_options、axes、n、dropped_rows、stats、correlation、palette、plan、render_attempts）、`caption`、`title`、`sources`（数据文件、格式、行数、列名、`sha256` 与 `bytes` 原始快照、`encoding`，有表头合并时带 `header_repairs`）、`palette`、`cleaning`（清洗口径：逐源记录编码、重复行、参差行、`header_repairs`、缺失列、IQR 离群点与非数值编码）、`export`（figure_id、矢量 SVG、宽高 mm、画布 px、基准字号与 6 pt 下限、配色、栅格化说明、HTML 预览；多图时 `figures` 列出每张图）、`uncertainty`、`notes`、`method`、`summary_text`、`verification`（多图时 `figure.figures` 给出每图汇总、`figure.checks` 带 `figure` 键与 `figureN/p1` 面板前缀）、`contract`，以及 `output_contract` 的每个字段。执行了显著性检验时另有顶层 `significance`（`performed`、`method`、`alpha`、`omnibus`、`panels`（逐对 `diff`、`t`、`df`、`p_raw`、`p_adj`、`ci95`、`cohen_d`、`stars`、`significant` 与各组 `letters`）、`summary`、`notes`）。契约字段 `charts`、`code`/`reproduction_code`、`tests`/`significance`/`p_values`、`interpretation`/`conclusion` 可自动映射。字段映射与逐项检查见 [契约与接口](references/contract.md)。

- 无法读取数据或选型失败时 `run` 仍会写出 `status: failed`、带 `error`、`details` 和未映射契约字段的结果文件（退出码 2）；流水线内部任何未预期异常也会被捕获并写出同样诚实的 `failed` 结果（`error` 以 `pipeline error: <异常类型>: ...` 开头），不会停在半成品 `running` 状态；此时如实保留失败原因，不要伪造图件。
- 图件为可编辑文本：`figure1.svg` 自包含、以内嵌 `<metadata id="vizkit-meta">` 保存坐标轴、图元数值与校验元数据；`figure1.html` 内联同一 SVG 并列出面板与来源，便于浏览器直接预览。
- `thumbnail`、位图预览等二进制产物不在标准库能力内，会以 `status: unmapped` 说明；若环境要求位图，用外部工具从 SVG 转换并登记到 `artifacts`。

## 6. 合成示例与对照

```sh
python3 -B "$S/scripts/vizkit.py" demo --outdir /tmp/vizkit-demo
```

示例数据（3 种虚构电池体系 × 12 次循环，36 行，见 [assets/demo_case.json](assets/demo_case.json)）全部为自造，不代表任何官方案例或评分。实测：本方法按 R5 选折线（x=cycle，y=capacity_mAh，颜色+点形+线型区分 chemistry），图件校验 16 通过 / 0 警告 / 0 失败，结果契约 22 通过 / 1 警告 / 0 失败（唯一警告是未映射的 `thumbnail`）；朴素做法（无误差线的均值柱、截断零基线、5 pt 字号、默认红绿蓝色）为 13 通过 / 0 警告 / 3 失败（V03、V14、V18）。配色：Okabe-Ito 三色最小色差 deutan 55.7、protan 51.6、tritan 17.0、亮度差 11.8；朴素 R/G/B 最小 deutan 7.3（低于 12 阈值）、亮度差 1.1。

## 7. 限制与异常处置

- 仅标准库、离线运行；不直接栅格化 PNG/PDF（不依赖 matplotlib、浏览器或网络）。输出为 SVG + HTML 文本图稿。
- `run` 默认生成一张主图；题面点名列多个图型族时自动追加至多 2 张（`figure2`/`figure3`，每个图型族只出一张、单图单面板）；更多图或组合面板用 `candidates` + `--candidate N --figure-id figureN` 或 Python API 多面板，并在 `result.json` 中登记全部产物。
- 非 UTF-8 文本按字节自动回退解码（UTF-8/BOM → GB18030 → Latin-1），实际编码记录在 `sources[].encoding`、`cleaning.sources[].encoding` 与 `notes`。重复行、参差行与 IQR 离群点只报告不静默删除（图元仍按源值绘制），只把编码列中缺失/非数值的单元格剔除并计数。若表头行因括号内未加引号的逗号被拆成多于数据列（如 `strength (MPa, raw)`），只在数据行等宽且尾部括号能重新配平时把末尾多余表头单元格合并为最后一列，原始字节不变，修复记录写入 `notes`、`sources[].header_repairs` 与 `cleaning.sources[].header_repairs`。
- 规则是启发式的：任务文本未点名图型且意图不明确时默认“比较”，应结合 `inspect` 的 `recommended`、`alternatives`、`avoid` 人工确认；字段名与单位只做原样传递（括号单位、`case.json` 的 `columns` 单位提示），不做单位换算。宽表多测度分组柱把多个测度放在同一条原始值轴，只应在同一测度序列内比较柱高，单位/量纲不同的测度不直接可比（写入 `uncertainty`）。所有图元必须落在 viewBox 画布内（V23，容差 1 px；`defs`/`clipPath`/`mask` 等定义节点与 `data-role="background"` 背景不计）。
- 缺失/非数值单元格按行剔除并记入 `dropped_rows` 与 `uncertainty`；组内 n < 3 会被标记为不稳定；相关与回归只表示线性关联，不代表因果；直方图依赖分箱规则，均在 `uncertainty` 中说明。
- 显著性层是可选、纯标准库的补充：两两双侧 Welch t 检验（原始观测，假定观测独立且近似正态）+ Holm 校正；k ≥ 3 组给 one-way ANOVA，另附 Kruskal-Wallis 总览；组数上限 8，每组 n < 3 不检验；非显著不等于相等。重复测量/双向或多因素方差分析、混合模型、Dunn/Tukey 事后检验与因果推断不在范围内，相关假设写入 `result.json` 的 `uncertainty`。
- 字体栈声明通用 sans-serif 与 CJK 字族（Noto Sans CJK、Source Han、WenQuanYi、YaHei、PingFang）；渲染端缺少中文字体时中文标签可能显示为方框，需在目标环境安装字体或改用英文列名后重出图。
