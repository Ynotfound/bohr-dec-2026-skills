# SUBMISSION — graphics-curve（科研绘图·曲线图片的数据恢复与可编辑重绘）

> 说明：以下全部效果数字来自本技能自带的**自造合成样例**（`assets/demo_specs.json`，虚构数据），通过 `python3 -B "$S/digitize.py" demo <new_dir>` 实测得到，**自造样例，不代表官方评分**。官方评测数据、格式与评分规则以比赛平台为准。

## 好任务

- 赛题：科研绘图·曲线图片的数据恢复与可编辑重绘（challenge-c429b75d）。
- 真实痛点：论文与报告中大量科研成果只以位图形式存在，数据无法复核、无法二次绘图；人工读图既慢又不可复现。任务要求从位图恢复可计算的数值表，并给出真正可编辑的矢量重绘，而不是把原图嵌回去。
- 输入契约清晰、输出客观可验证：`data.csv`（`series,x,y`）、`figure.svg`（可编辑矢量）、`result.json`（含 case_id 与 output_contract 字段）；恢复是视觉估计而非原始测量，这一点在产物与文档中均如实披露。
- 题目覆盖折线/柱状、线性/对数/高度比例等常见科研图型，有明确的能力区分度（朴素像素读取无法处理对数轴、高度比例、图例干扰与多系列）。

## 好作品

- 结构：`SKILL.md` + `digitize.py`（包根目录入口，等价于 `scripts/digitize.py`）+ `references/contract.md` + `references/algorithms.md` + `scripts/`（`digitize.py`、`curvelib.py`、`imgio.py`、`synthviz.py`，四个脚本合计约 154KB，纯 Python 标准库，确定性输出）+ `assets/demo_specs.json` + `agents/openai.yaml` + `GITHUB_URL.txt` + `LICENSE.txt` + `SUBMISSION.md`，共 13 个文件、合计约 194KB；仓库单测 `tests/test_graphics_curve_skill.py` 共 31 项，全部通过。
- 契约稳健：兼容评测挂载路径（技能目录 `/skills/weekly-skill`，以 SKILL.md 所在目录 `$S` 为准）；除 `python3 -B "$S/digitize.py" <image> <meta.json> <output_dir>` 标准入口外，支持 `--input-dir`/`--out`、`auto` 与无参数全自动（按 `GC_INPUT_DIR`、`/input`、`/app/input`、`/data/input`、`./input`、当前目录依次查找任意文件名的图片与 meta），输出默认 `/app/output`（可由 `GC_OUTPUT_DIR`/`--out` 覆盖）。
- meta 宽松解析扩展：中英文/别名/嵌套、`axes` 列表或字典、`ticks` 为列表/字符串/复合字典、`range` 字符串、分类刻度自动映射序数、`colors` 颜色池、全局 `chart_type`、`log2`/`ln` 修正（`normal` 归为线性）；meta 颜色与图中实际颜色不一致时，按自动发现的替代颜色救援并记录警告。
- 诚实降级且不中断：无框/无刻度/颜色无法区分时 `status` 置为 `partial` 并在 `warnings`/`uncertainties` 中说明；任何输入错误或未预期异常都会写出三件套（空表头 CSV + 占位 SVG + error 结果）并以退出码 0 结束；`result.json` 自动补全契约缺失字段（`null`）并记录 `contract_missing_fields`、`output_files`。
- 可审计：`result.json` 记录每个轴的标定方法、残差、刻度像素与数值；`figure.svg` 附带 `curve-metadata` 元数据供往返校验；`verify` 子命令可独立复检。

## 好效果

**自造样例，不代表官方评分。** `demo` 子命令端到端实测（误差按坐标轴跨度的百分比、在变换空间统计）：

| 样例（虚构） | 图型 | 本技能 max_err | mean_err | coverage | outlier | 朴素基线 max_err | mean_err | coverage | outlier |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| logline | 双系列折线，y 对数轴，图例在右下 | 0.497% | 0.104% | 100.0% | 0.00% | 58.0% | 30.8% | 0.0% | 100.0% |
| linear2 | 双系列折线，线性轴，图例在左上 | 0.508% | 0.115% | 100.0% | 0.00% | 0.8% | 0.1% | 100.0% | 2.1% |
| bars | 分组竖棒柱状图，y 按坐标框高度比例（百分比） | 0.170% | 0.088% | 100.0% | 0.00% | 93.0% | 60.4% | 0.0% | 100.0% |

补充实测：

- 三个样例的 `result.json` 均 `status=completed`、`verification.ok=true`，CSV↔SVG 往返最大像素偏差约 0.002–0.0044 像素（阈值 0.1 像素）。
- 输出点数：logline 每系列 528 点，linear2 每系列 488 点，bars 每系列 6 个柱点（x 对齐到类别刻度 1–6）。
- 异构输入验证（均为虚构合成图）：从无关临时目录用包根 `digitize.py` 分别跑 `logline` 与 `linear2`（显式参数、`--input-dir`/`--out`、`auto`、无参数自动发现），均退出 0、产物齐全且自动发现结果与显式调用逐字节一致；另以第三张全新合成折线图（520×360，单系列 Solo）验证恢复数据与 SVG 随输入显著变化（三份 `data.csv` 与 `figure.svg` 两两不同，Solo 样例 max_err < 1.5%、coverage > 95%，x=4 处恢复 y≈24）。
- 复现实验命令：`python3 -B "$S/digitize.py" demo /tmp/gc-demo`（打印对比表并写出 `summary.json`）。
- 单测：`python -B -m unittest discover -s tests -p test_graphics_curve_skill.py -v` → Ran 31 tests, OK（覆盖 PNG/JPEG 解码、meta 新旧写法与颜色池/axes 列表/分类刻度、log2/ln 标定、高度比例范围、端到端精度、字节级确定性、篡改检测、契约自动补全与 override、颜色救援、空白图降级、根入口与自动发现、三类异构输入输出显著不同、错误路径恒退出 0）。
- 朴素基线仅在 linear2 这类最简线性场景勉强可用（仍有 2.1% 离群点），在对数轴与高度比例柱状图上完全失效——说明本技能的标定、图例过滤与柱顶反算带来了实质提升。
