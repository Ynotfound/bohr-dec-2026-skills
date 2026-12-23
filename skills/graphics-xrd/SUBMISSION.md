# SUBMISSION — graphics-xrd

> 说明：本文件所有数字均来自本仓库脚本在本机对**自造合成 XRD 图稿包**的离线自测；
> **自造样例，不代表官方评分**。不包含任何官方案例答案。

## 好任务

- **具体、高频、可检查**：面向“双面板 XRD 图稿包”的交付前自查与修复——给定
  `figure.svg`、`figure.png`、`data.json`、`tools/svg2png.py`，自动对照 `data.json`
  找出并修复：样品名/卡片名/峰位值/图例文字写错、化学式计量数未下标或 PDF 编号被误下标、
  字号越界、同一样品配色不一致、刻度值与位置错误、文字压线/重叠/越界、卡片竖线与数据不符、
  `figure.png` 分辨率或 dpi 元数据不合规，同时保留画布、全部 id、正确曲线与合规竖线坐标，
  不增删文字节点。
- **契约明确**：评测器直接运行 `python -X utf8 fix_figure.py <图稿包目录> <输出目录>`，
  产出 `figure.svg`、`figure.png`、`issues.json`；平台运行时另按统一契约写
  `/app/output/result.json`（保留原字段与 `case_id`）。
- **离线可执行**：核心脚本单文件、仅用 Python 标准库、无网络、无随机性，单案例 1–3 秒
  （限额 120 秒），结果确定可复算。

## 好作品

- **可执行核心 `fix_figure.py`（97.2 KB（99564 字节），纯标准库）**：
  - 坐标反推：用曲线折线与 `data.json` 做最小二乘/端点/刻度内点匹配得到 `x=A·θ+B`，
    刻度位置用 Theil–Sen 回归与小数位推断复核；
  - 文本判定：Unicode/XML 实体与 `tspan` 解码后按数据比对；化学式按元素表切 token，
    仅当 ≥2 元素且含计量数时要求下标，`PDF#...` 编号保持正常字号；
  - 配色：同一样品在曲线、样品名、图例、图例句柄、卡片、竖线间多数投票统一；
  - 锚点与几何：样品名/峰位标签/卡片/图例按中位间距与仿射参照归位，卡片偏离竖线可还原；
    文本越界、压线、压字用最小步长搜索最近无冲突位置；
  - PNG：调用包内 `tools/svg2png.py` 从修复后 SVG 导出，`pHYs` 归一保证 ≥300 dpi 且
    `pixel_width/dpi == width_cm`，失败时依次回退 PyMuPDF 与内置标准库光栅器。
- **可复核配套**：独立复核器 `scripts/verify_outputs.py`（画布/id/文字数/曲线/竖线不变量、
  issues 结构、PNG 元数据）；合成图稿与缺陷注入器 `scripts/demo_pack.py`（虚构数据）；
  30 例离线基准 `scripts/demo_bench.py`（含朴素纯文本基线对照）；`references/` 记录规则、
  契约与算法阈值；`assets/` 为可选样式与虚构演示目录。
- 不内置任何官方案例答案；所有演示样品、峰位、PDF 编号与颜色均为虚构。

## 好效果

自造 30 例离线基准（2 例无缺陷 clean + 2 例混合缺陷 + 23 例单缺陷 + 3 例组合缺陷；
`python -B scripts/demo_bench.py`）：

| 方法 | 问题元素 P / R / F1 | 独立复核修复通过 | 幂等 | 确定性 |
|---|---|---|---|---|
| 本方法 `fix_figure.py` | 1.0000 / 1.0000 / 1.0000（tp=53, fp=0, fn=0） | 30/30 | 30/30 | 6/6 |
| 朴素纯文本基线（只按 data 改文字，不修排版/颜色/坐标/几何/PNG） | 1.0000 / 0.3962 / 0.5676（tp=21, fp=0, fn=32） | 10/30 | — | — |

- 速度：1.56s/例（均值），最大 3.11s/例，远低于 120 秒/例限额。
- 单元测试：`tests/test_graphics_xrd_skill.py` 共 25 项全部通过，覆盖 clean 双栏/单栏、
  23 类缺陷定位与修复、mixed 组合、缺失/坏输入退出码 2、样式覆盖 dpi=400、幂等与确定性、
  `tools/svg2png.py` 缺失且无 PyMuPDF 的纯标准库回退、整体 `transform` 平移模板变体、复核器
  能发现篡改等。
- 演示命令（离线、自造数据）：
  ```
  python -B scripts/demo_pack.py build /tmp/xrd_demo/pkg --scenario single3 --faults mixed
  python -X utf8 fix_figure.py /tmp/xrd_demo/pkg /tmp/xrd_demo/out
  python -B scripts/verify_outputs.py /tmp/xrd_demo/pkg /tmp/xrd_demo/out
  python -B scripts/demo_bench.py
  ```
- 已知限制：仅适用于题面 id 约定的双面板模板；当曲线严重抽稀/裁剪时映射退化为刻度拟合并在
  摘要 `notes` 说明；卡片竖线不是 `<line>` 或数量无法对应时只检查颜色；非常规排版（全部
  卡片都远离竖线等）只做兜底几何微移；内置标准库光栅器仅在无工具且无 PyMuPDF 时兜底
  （尺寸与 dpi 正确、字形简化）；未做物相识别或峰拟合。
