---
name: graphics-xrd
description: "XRD 双面板图稿自查与修复：按 data.json 自动核对样品名、峰位/卡片标注、化学式下标、字号、配色、刻度、文字压线/重叠/越界与 PNG 300 dpi 元数据，只修正错误并输出 figure.svg、figure.png 与 issues.json。Use when an XRD figure package (figure.svg, figure.png, data.json, tools/svg2png.py) must be audited and repaired via fix_figure.py <package_dir> <output_dir>. English keywords: XRD, figure audit, SVG repair, typography check, issues.json."
---

# XRD 图稿自查与修复（约定双面板模板）

## 适用场景

- 输入是题面约定的双面板 XRD 图稿包：`figure.svg`、`figure.png`、`data.json`、
  `tools/svg2png.py`，元素用约定 `id` 包裹（`curve-a1`、`name-2`、`plabel-1-1`、
  `legend-1`、`xtick-b2`、`panel-a` 等）。
- 需要对照 `data.json` 找出并修复：峰位标签/样品名/卡片名称写错、化学式未下标或 PDF
  编号被误下标、字号越界、样品配色不一致、刻度值与位置错、文字压线/重叠/越界、
  卡片竖线位置/颜色错、`figure.png` 分辨率或 dpi 元数据不合规；同时**保留**画布尺寸、
  全部元素 id、原本正确的曲线与卡片竖线坐标，不增删文字元素。
- 交付：修复后的 `figure.svg`、从修复后 SVG 导出的 `figure.png`（≥300 dpi）、逐项
  `issues.json`，以及平台统一契约的 `result.json`。
- 不处理：物相识别、晶体结构分析、峰拟合、数据本身的新结论；不扩展到任意科研图修复。

## 包内文件

| 路径 | 作用 |
|---|---|
| `fix_figure.py` | **可执行入口**（单文件、纯标准库、离线、确定性，v1.4.0；共识式几何/配色/刻度判定 + 分阶段降级；支持内联 style、CSS 后代选择器与 `font:` 简写优先级、`<tspan x/y>`/`dx dy` 文本定位、物理字号换算、裁剪曲线与 `<line>/<path>/<polyline>/<rect>` 竖线、按锚点判定的刻度位置、PyMuPDF 显式 pt 尺寸精确 dpi 导出，异常数据也能保证三文件齐全）。评测器直接运行它，无需运行时写脚本 |
| `scripts/verify_outputs.py` | 独立复核器：三文件齐全、issues 契约、画布/id/实验曲线/竖线（line/path/polyline）保持、PNG dpi 与宽度 |
| `scripts/demo_pack.py` | 自造合成图稿包生成器 + 缺陷注入（虚构数据，仅演示/自测） |
| `scripts/demo_bench.py` | 离线基准：逐例修复、独立验收、幂等/确定性、朴素基线对照 |
| `references/rules.md` | 完整检查与修复规则表 |
| `references/contract.md` | 输入/输出/result.json 契约、平台步骤、错误降级 |
| `references/geometry.md` | 坐标反推、刻度回归、锚点与几何修复算法与阈值 |
| `assets/style.json` | 可选样式覆盖示例（dpi/字号范围） |
| `assets/demo_cases.json` | 合成演示场景与缺陷目录（虚构） |

## 平台运行时步骤（Harbor）

目标：在 `/app/output` 产出 `figure.svg`、`figure.png`、`issues.json`，并写出符合平台
统一约定的 `/app/output/result.json`（含原契约全部字段与 `case_id`）。

1. **读输入**：读取 `/input/case.json`（若存在）、`/input/task.md` 与 `/input` 下的图稿包
   （含 `figure.svg`、`figure.png`、`data.json`、`tools/svg2png.py`）。记下统一
   `result.json` 契约字段与 `case_id`；先写出一个带 `case_id` 和当前状态的
   `/app/output/result.json` 骨架（尽早落盘，后续覆盖更新）。缺文件时如实记录，不编造。
2. **运行修复器**（不要重写脚本）：
   ```
   python -X utf8 /skills/weekly-skill/fix_figure.py <图稿包目录> /app/output
   ```
   退出码 0 表示三文件已生成（`status=ok/partial`；partial 表示 PNG 走了回退/占位，见
   `notes`/`attempts`）；stdout 最后一行为修复摘要 JSON（`status`、`issues_count`、
   `issue_elements`、`png_method`、`png`、`notes`、`attempts`）。退出码 2 表示输入缺失/不可
   解析（读 stderr，把原因写入 result.json，状态设为 error）；其他内部异常降级后若三文件
   仍不齐返回 1。
   若实际安装路径不是 `/skills/weekly-skill`，用本文件所在目录定位脚本，不要复制/改写逻辑。
3. **复核**：
   ```
   python -X utf8 /skills/weekly-skill/scripts/verify_outputs.py <图稿包目录> /app/output
   ```
   退出码 0 表示产物的契约不变量全部通过；非 0 时把 stderr/JSON 中的错误如实写入
   `result.json` 的 `uncertainty`/`notes`，必要时重跑步骤 2。
4. **核对 result.json**：若 `/input/case.json` 存在，`fix_figure.py` 已自动在输出目录写出
   `result.json`（以原始结构为底稿，保留所有原字段与 `case_id`，补 `status`、`issues`
   （issues.json 内容）、`outputs`（三个文件路径）、`summary`（修复摘要）与 `uncertainty`）。
   检查并按其要求补齐字段；不伪造任何未实际执行的检查或产物。

## 修复规则速查

| 类别 | 判定 | 修复 |
|---|---|---|
| 文案 | `name-i`/`legend-i` ← `samples[i-1].name`；`card-i` ← `card.name`；`plabel-i-j` ← `peaks[j-1]` 1 位小数；`panel-*` ← `(a)`/`(b)`；轴标题含 `θ/deg/°`、`intens` | 改文本为数据/规范值 |
| 化学式排版 | 元素+计量数 token（≥2 元素且含数字）计量数须为下标；`PDF#...` 不可下标；`tspan` 的 `baseline-shift`/`dy`/更小 `font-size` 与 Unicode 上下标均可作下标线索；按逐字符 normal/sub/super 样式比较，忽略空白/破折号差异 | 规范渲染为 Unicode 下标（如 `Co₉S₈`、`CoS₂ PDF#99-0102`、`6H₂O`） |
| 字号 | `<text>` 物理字号须在 6–8 pt（±0.06；下标可更小）。`pt` 取原值；`px` 或无单位值按画布物理宽度换算：值 × `(width_cm/2.54×72)/viewBox宽`（matplotlib 的 `7px` 在单/双栏画布约等于 7 pt） | 按合法字号中位数（默认 7 pt）写回，按同一比例反算并保持原单位风格；`font:` 简写中的字号参与解析，CSS 声明按选择器匹配与优先级覆盖 |
| 配色 | 同一样品在曲线 (a)/(b)、样品名、图例、图例句柄、卡片、竖线颜色一致（读取内联 style 优先于 CSS 与呈现属性，图形按全部子形状的 stroke/fill 判定，含 `<rect>` 填充色并去除 `!important` 尾缀）；刻度/轴标题/分图编号族内统一。有正确项时只改离群；非竖线角色全族同色错配时按目标色纠正（纯黑/灰的中性标签族保留）；竖线族 ≥60% 偏离才纠错，全组中性灰视为模板约定保留，全组同色但等于某样品色时只纠正偏离的样品，多组错换按目标色整体纠正 | 按加权投票得到的样品目标色/族色改写，并同步内联 style/CSS 声明 |
| 位置 | 文本坐标按 `<text>` 自身或子 `<tspan>` 的 x/y 加 `dx/dy` 求有效锚点；样品名/峰位标签按面板内多数锚点约定 + 中位偏移/间距（±3×MAD）判定；刻度位置与曲线映射一致并吸收整组偏移，按 `text-anchor`（start/middle/end）换算锚点误差后判定；卡片名称贴近自身竖线：≥3 个竖直对齐卡片用 Theil–Sen 线性堆叠模型识别离群并还原，仅剩两张对齐卡片时用两点直线模型（步长过小退化为横向归位）还原离群，卡片落到竖线另一侧也按所在侧共识间距判定；规则等距/同间距堆叠视为自然布局不误判 | 按多数锚点与共识间距归位，只改超差项 |
| 竖线 | 支持 `<line>`、`<path>`、`<polyline>`、`<rect>` 全部竖线形状（含单组多条竖线），自动匹配所属 a/b 面板与 x 区间子集，与 `card.two_theta/intensity` 的映射 x、基线、相对高度一致；各样品可各自斜率，多数共享基线时才用统一基线 | 按局部坐标逆矩阵重写端点（`<rect>` 改写 x/y/height），保持线序与方向 |
| 几何 | 文本不得超出画布、压线（曲线/竖线/图例句柄，曲线按 clip-path 裁剪或面板范围裁剪后判定）、压字（核心框 x22%/y26%，重叠阈值 34%/30%）；越界判定阈值 0.4 pt，归位目标留 0.55 pt 缓冲以保证重跑稳定；图例文字压线/压字时，若相对自身句柄的偏移偏离其他图例共识（±max(2 pt, 0.9×字号)）则判为被移位 | 图例优先移回句柄旁共识位置（“移回所属图例旁的规范位置”），其余按最小步长搜索最近无冲突位置；责任评分纳入图例归位偏差 |
| PNG | ≥300 dpi、含 `pHYs`、`width/dpi×2.54 == width_cm`（pHYs 用向上取整 ppm，比例误差 <0.5%） | 无改动且输入合规时原字节复制；否则从修复后 SVG 经包内 `tools/svg2png.py`（30 s 超时）重导，再依次回退 `pHYs` 归一/PyMuPDF（显式注入 pt 宽高后按 300 dpi 重渲染）/内置光栅器/合规占位 |

不检查、不改动：实验曲线 `d` 数据与位置、画布尺寸、任意 id 的增删、未知 id 元素、
未涉及的文本内容。

## 输出契约

- `figure.svg`：画布、id 集合、文字节点数、曲线数据与合规竖线坐标保持不变。
- `figure.png`：由修复后 SVG 导出，`pHYs` 给出 ≥300 dpi，像素宽度与 `width_cm` 一致。
- `issues.json`：JSON 数组，每项 `{"element": "<svg id 或 figure.png>", "problem": "...", "fix": "..."}`；
  只记录真实缺陷，无问题输出 `[]`；PNG 问题 `element` 固定为 `"figure.png"`。

## 本地离线演示（虚构合成数据，不代表官方评分）

```
python -B scripts/demo_pack.py build /tmp/xrd_demo/pkg --scenario single3 --faults mixed
python -X utf8 fix_figure.py /tmp/xrd_demo/pkg /tmp/xrd_demo/out
python -B scripts/verify_outputs.py /tmp/xrd_demo/pkg /tmp/xrd_demo/out
python -B scripts/demo_bench.py
```

`--faults` 可写 `mixed` 或逗号分隔的缺陷名（`python -B scripts/demo_pack.py list` 查看）；
`--scenario double4` 生成双栏 4 样品变体。`scripts/demo_pack.py` 在包内生成合规的
`tools/svg2png.py`（优先 PyMuPDF，否则写合规占位 PNG），用于离线复现。

## 配置与参数

- `fix_figure.py <包> <输出> [--style style.json] [--quiet]`；也可把 `style.json` 放在
  图稿包内。支持 `dpi`(≥300)、`font_min_pt`、`font_max_pt`、`default_font_pt`。
- 单案例离线运行时间通常 1–3 秒（120 秒限额内），仅用 Python 标准库；PNG 导出链按
  “无改动且输入合规：原字节复制 → 包内 `tools/svg2png.py` → `pHYs` 归一 → PyMuPDF →
  内置标准库光栅器 → 合规空白占位”执行。SVG 无缺陷时原字节复制，不重排文件。

## 异常与限制

- 缺 `data.json`/`figure.svg` 或解析失败：退出码 2 并给出可读原因，不写半成品。
- 缺某 id（如无 `card` 的样品）或 `tools/svg2png.py`、缺 `figure.png`：跳过或降级，不误报、
  不崩溃；三文件最终补齐。
- 数据异常（NaN/非数值/空 peaks/样本数不一致）与曲线裁剪/抽稀：跳过坏点或退化拟合，在
  摘要 `notes` 说明；卡片竖线支持 `<line>`/`<path>`/`<polyline>`，数量无法对应时只检查颜色并注明。
- 开发回归含虚构 matplotlib 风格单/双栏模板（`px` 字号、内联 style、clip-path 路径曲线与路径竖线、`<tspan x/y>` 定位、CSS 后代选择器与 `font:` 简写、`<rect>` 竖线、start 锚点刻度、PyMuPDF 无工具回退）：干净输入零误报且 SVG 原字节复制，注入缺陷精确报出且重跑为空；包外回归测试 51 项（含中性黑/灰零误报、两样品竖线错色检出、卡片跨竖线带/压卡还原、图例压线压字归位、tspan/CSS/rect/start 锚点变体与无工具 300 dpi 回退等）。
- 仅适用于题面 id 约定的双面板模板；非常规排版（例如卡片远离竖线且所有样品都远离）
  只做兜底几何微移；内置标准库 PNG 光栅器与空白占位仅作最后回退（尺寸与 dpi 正确）。
- 文本坐标优先读取首个定位 `<tspan>`，若同一 `<text>` 内多个 `<tspan>` 各带不同绝对坐标
  则按首个子节点定位；CSS 支持后代选择器与 `font:` 简写，不解析 `@media`/属性选择器；
  `<rect>` 竖线仅修复器支持，独立复核器 `verify_outputs.py` 仍以 line/path/polyline 为不变量。
- 包内不含任何账号、令牌、密码或 API Key。
