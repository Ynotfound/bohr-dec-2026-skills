# 输入 / 输出契约与平台执行步骤

## 1. 图稿包输入（`<图稿包目录>`）

| 文件 | 说明 |
|---|---|
| `figure.svg` | 约定双面板 XRD 图稿，元素均包裹在带 `id` 的 `<g>` 中（ids 见 `rules.md` §0） |
| `figure.png` | 随包位图（可能分辨率不足或缺少 dpi 元数据） |
| `data.json` | 作图数据：`column`、`width_cm`、`panels.a/b.x_range`、`samples[]`（`name`、`two_theta`、`intensity`、`peaks`、可选 `card`） |
| `tools/svg2png.py` | 参考导出脚本：`python tools/svg2png.py <in.svg> <out.png> [dpi]` |
| `style.json`（可选） | 覆盖版式参数：`dpi`(≥300)、`font_min_pt`、`font_max_pt`、`default_font_pt` |

`data.json` 约定：`column` 为 `"single"`（`width_cm=8.3`）或 `"double"`（`width_cm=17.1`）；
`samples` 按数组顺序对应 `i=1,2,...`（1-indexed）；`peaks` 为标注峰位（1 位小数）；
`card` 为可选对象 `{name, two_theta[], intensity[]}`。

## 2. 可执行入口

```
python -X utf8 fix_figure.py <图稿包目录> <输出目录> [--style style.json] [--quiet]
```

- `fix_figure.py` 位于提交包根目录，单文件、纯标准库、离线、确定性；评测器直接运行它，
  不需要运行时生成脚本。
- 退出码：`0` 输出完整（status = ok）；`0` 且 status = partial 表示 PNG 仅能使用内置回退
  或某步骤降级（见 stdout JSON 的 `notes`/`attempts`）；`2` 输入缺失或不可解析
  （stderr 给出原因）。
- stdout 最后一行是修复摘要 JSON：`status`、`width_cm`、`issues_count`、`issue_elements`、
  `png_method`、`png`（宽/高/dpi）、`notes`、`attempts`。

## 3. 输出目录（必须包含三个文件）

| 文件 | 契约 |
|---|---|
| `figure.svg` | 修复后的矢量图：画布尺寸、全部元素 `id` 不变；不增删文字；不改实验曲线路径数据与原本正确的卡片竖线坐标 |
| `figure.png` | 从修复后的 `figure.svg` 导出，≥300 dpi，带 `pHYs` 元数据，`像素宽度 / dpi == width_cm` |
| `issues.json` | JSON 数组，每项 `{"element": <svg id 或 "figure.png">, "problem": <中文问题>, "fix": <中文修复说明>}`；漏报与误报均不通过 |

`issues.json` 只记录真实修改/发现的问题：每项 `element` 必须出现在输出 SVG 的 id 中
（PNG 问题固定为 `figure.png`）；无问题案例输出 `[]`。

## 4. 平台（Harbor）运行时的 result.json 约定

执行时 Skill 位于 `/skills/weekly-skill`，输入在 `/input/...`，工作目录 `/app/work`，
输出目录 `/app/output`。AI 需要完成：

1. 读取 `/input/case.json`（若存在）与 `/input/task.md`（或等价题面），记录其中的
   统一 `result.json` 契约字段与 `case_id`；定位图稿包目录（包含 `figure.svg`、
   `data.json` 的目录）；不编造缺失文件或数据。
2. 运行：
   ```
   python -X utf8 /skills/weekly-skill/fix_figure.py <图稿包目录> /app/output
   ```
   得到 `/app/output/figure.svg`、`figure.png`、`issues.json`。
3. 复核：
   ```
   python -X utf8 /skills/weekly-skill/scripts/verify_outputs.py <图稿包目录> /app/output
   ```
   退出码 0 表示三文件齐全、issues 结构合法、画布/id/曲线保持、PNG 元数据合规。
4. 写 `/app/output/result.json`：以 `/input/case.json` 的原始结构为底稿，**保留全部原字段
   与 `case_id`**，按统一契约填写结果部分（例如修复是否完成、输出文件位置、问题数量/
   清单摘要、PNG 方法、复核是否通过、`uncertainty`/`notes`）。若统一契约未给出具体字段名，
   则添加 `status`（`ok`/`partial`/`error`）、`issues`（issues.json 内容）、`outputs`
   （三文件路径）、`summary`（stdout 摘要）与 `uncertainty`（列表）。
5. 尽早落盘：在开始修复前先写出带 `case_id` 与当前状态的 `result.json`，完成后再覆盖为
   `ok`/`partial`/`error` 的最终版本。失败时如实写明原因（stderr/摘要 notes），不伪造产物。

`SUBMISSION.md` 只是提交包说明文件，不替代 `result.json`。

## 5. 错误与降级

| 情形 | 行为 |
|---|---|
| 缺 `data.json` 或 `figure.svg`，或 JSON/XML 解析失败 | 退出码 2，stderr 说明缺哪个文件/哪一行；不写半成品 |
| 缺少某些 id（如某样品无 `card`） | 跳过对应检查；不报不存在元素 |
| 曲线点数与 `two_theta` 不一致（裁剪/抽稀） | 端点或刻度拟合推断映射；在 `notes` 注明 |
| 卡片竖线不是 `<line>` 或数量无法对应 | 仅做颜色一致性检查；在 `notes` 注明 |
| `tools/svg2png.py` 缺失或失败 | 依次回退 PyMuPDF、内置标准库光栅器 |
| 坐标轴为类别刻度（非等步长数值） | 只校正文案与对齐，不回归数值 |
