# 工作流与命令参考（workflow）

`scripts/series.py` 是本技能唯一入口，所有子命令都只依赖 Python 标准库（Pillow 为可选增强）。输出 JSON 一律 UTF-8、`indent=2`、保留中文，不含时间戳与随机数。

## 1. 技能包目录

```
graphics-series/
├── SKILL.md                 技能说明（入口）
├── SUBMISSION.md            提交说明（好任务 / 好作品 / 好效果）
├── GITHUB_URL.txt           仓库地址
├── LICENSE.txt              MIT
├── agents/openai.yaml       可选代理元数据
├── assets/
│   └── case_demo.json       自造虚构样例（3 图、8 素材、虚构契约）
├── references/
│   ├── style-rules.md       样式令牌、对比度、SVG 锁定与审计口径
│   ├── workflow.md          本文件
│   └── output-contract.md   result.json 字段、契约解析与状态语义
├── scripts/
│   ├── series.py            CLI（inspect/style/adopt/map/render/verify/audit/svgscan/contract/result/demo/version）
│   ├── gs_style.py          样式令牌与对比度
│   ├── gs_icons.py          24 个内置图标与指纹
│   ├── gs_case.py           案例采纳、素材映射、契约解析
│   ├── gs_scene.py          SVG 渲染器与漂移基线
│   ├── gs_png.py            PNG 后端（native / pillow / external）
│   ├── gs_verify.py         SVG 审计与 verify 检查
│   └── gs_result.py         result.json 组装
└── tests（位于仓库 tests/ 目录，见 SUBMISSION.md）
```

## 2. 七步流水线

| 步骤 | 命令 | 输入 | 输出（`--out`） |
| --- | --- | --- | --- |
| 1 采纳摘要 | `inspect` | `--case case.json` | 摘要 JSON：`case_id`、`top_keys`、`series_title`、`direction`、`assets`/`figures`/`objects`/`edges` 计数、`contract_found`、`contract_required`、`heuristic_adoption`、`adopt_warnings`、`figure_summary`、`asset_summary` |
| 2 样式 | `style` | `--case`、可选 `--set KEY=VALUE`（可重复）、`--case-id` | `style_config.json`（schema `graphics-series.style/1`），见 `style-rules.md` |
| 3 归一化 | `adopt` | `--case`、可选 `--direction lr\|rl\|tb\|bt` | `scene.json`（schema `graphics-series.scene/1`）：`case_id`、`series_title`、`direction`、`assets`、`figures`（`id/title/caption/layout/direction/objects/edges`）、`adopt_report` |
| 4 映射 | `map` | `--scene` + `--style`（或 `--case` 现场构建样式，可带 `--set`） | `asset_mapping.json`（schema `graphics-series.assets/1`）：`assets` 台账（每件素材的 `id/name/type/icon/glyph/palette_slot/available/used_total/used_by_figures/unused`）、`objects`（每图每对象的绑定与匹配依据）、`unresolved`、`warnings` |
| 5 渲染 | `render` | `--scene --style --mapping --out DIR`，`--png auto\|pillow\|external\|native\|none`，`--naive` | `figures/<stem>.svg`、`figures/<stem>.png`、`render_manifest.json`（`--naive` 时为 `naive_manifest.json`，仅写 SVG/PNG 不写 style/mapping） |
| 6 校验 | `verify` | `--out DIR --scene --style --mapping`，可选 `--manifest`、`--no-png`、`--out-json FILE`、`--allow-fail` | 校验报告（schema `graphics-series.verify/1`）：`status`、`checks`、`failed`、`metrics`、`counts`、`figures`、`warnings`、`unresolved` |
| 7 结果 | `result` | `--out DIR --scene --style --mapping`，可选 `--case`、`--manifest`、`--no-png`、`--allow-partial` | 重新校验后写 `result.json`、`style_config.json`、`asset_mapping.json` 到输出目录 |

`--out` 传给 `inspect/style/adopt/map/audit/verify --out-json/svgscan/contract` 时写文件，省略则打印到 stdout。`verify` 失败（`failed` 非空）退出码 1，`result` 状态非 `completed` 退出码 1，二者分别可用 `--allow-fail` / `--allow-partial` 改为 0 仅输出报告。

### 平台上的标准调用（隐藏用例）

```bash
SK=/skills/weekly-skill
W=/app/work
O=/app/output
mkdir -p $W $O
python3 $SK/scripts/series.py adopt  --case /input/case.json --out $W/scene.json
python3 $SK/scripts/series.py style  --case /input/case.json --out $W/style.json
python3 $SK/scripts/series.py map    --scene $W/scene.json --style $W/style.json --out $W/mapping.json
python3 $SK/scripts/series.py render --scene $W/scene.json --style $W/style.json --mapping $W/mapping.json --out $O --png auto
python3 $SK/scripts/series.py result --out $O --scene $W/scene.json --style $W/style.json --mapping $W/mapping.json --case /input/case.json
```

最后一步内部会执行与 `verify` 相同的检查并把结果写入 `result.json`。若因环境缺 Pillow 与外部转换器而使用 `--png none` 渲染，可给 `verify`/`result` 加 `--no-png`：此时不产生 `png_previews` 检查项（`checks` 中无此项），其余检查照常；平台契约通常要求 PNG 预览，建议保留默认 `--png auto`。

## 3. 命令细节

### inspect
- `--direction` 强制覆盖方向后观察布局变化。
- `adopt_warnings` 来自 `gs_case.adopt_case` 的 `adopt_report`：启发式采纳（字段别名、布局推断、数量缺失等）会在此列出；`heuristic_adoption=true` 时该提示也进入 `result.json` 的 `uncertainties`。

### style
- 读取 case 中样式容器（`style_requirements` / `style` / `style_config` / `样式要求` 等别名，见 `gs_style._collect`）。
- `--set` 支持 9 角色颜色、字体家族与三档字号、线宽/强调线宽/圆角、图标尺寸、画布宽高、全局方向、`palette_slots`；未知键或越界值直接报错退出 2。
- 样式生成后立即 `validate_style`，失败即退出 2（正常情况不会失败，因为对比度已自动微调）。
- 颜色被微调时 `style.adjustments` 记录 `{token, from, to, reason}`，并进入 `result.json` 的 `uncertainties`。

### adopt
- 将中英文字段别名、不同 `figures` 写法（列表/字典 `{id: {...}}`）、`objects` 列表、`edges`（`from/to`、`source/target`、`起点/终点` 等）归一化为统一 scene。
- 对象字段：`id`、`label`（缺省用 id）、`note`、`count`（归一化 1–12，超出加 `clamped` 警告）、`asset`（可选显式绑定）、`icon`/`icon_hint`、`palette_slot`。
- 图字段：`id`、`title`、`caption`、`layout`（`flow` / `row` / `grid` / `free`）、`direction`（缺省继承全局）、`cols`（grid 列数）。
- 边字段：`from`、`to`、`label`（可选）。

### map
- 匹配顺序（`gs_case.match_assets`）：显式 `asset` id → 素材名精确匹配 → 角色/类型匹配 → 名称包含 → 字符二元组相似度（阈值 48）→ 图标关键词提示；均不命中进入 `unresolved`，**不猜测**。
- 每件素材首次绑定后固定图标键 `icon`、指纹 `glyph`（`gs_icons.icon_fingerprint`）与色位 `palette_slot`（按 `style.palette_slots` 轮转），系列各图复用同一素材时沿用同一组图标/色位。
- 统计 `used_total`、`used_by_figures`；`used_total=0` 的素材标 `unused=true`；`used_total > available` 时写 `warnings`（`asset X used N times > available M; quantity conflict flagged`），不删减实例。
- `--set`/`--case-id` 仅在未传 `--style`、现场从 `--case` 构建样式时生效（保证色位与样式一致）。

### render
- 逐图渲染 `figures/<stem>.svg`（stem 由 `figure_stems` 生成：`<sanitized id>`，冲突加序号）与 `figures/<stem>.png`，并写清单：

```json
{
  "schema": "graphics-series.render/1",
  "case_id": "demo-series-01",
  "mode": "unified",
  "png_backend_requested": "auto",
  "png_backends_used": ["pillow"],
  "figures": [
    {"figure_id": "fig1-flow", "stem": "fig1-flow",
     "svg": "figures/fig1-flow.svg", "svg_bytes": 6850, "svg_sha256": "…",
     "png": "figures/fig1-flow.png", "png_backend": "pillow", "png_bytes": 24898, "png_sha256": "…",
     "png_notes": [], "object_count": 5, "edges": 3, "edge_skips": [], "warnings": [],
     "assets_used": {"asset-lamp": {"asset": "asset-lamp", "icon": "laser", "glyph": "7da978177b2a", "palette_slot": "accent", "occurrences": 1}}}
  ],
  "warnings": []
}
```

（清单写盘后再附加 `manifest` 字段并返回给调用方；`mode` 为 `unified` 或 `naive-drift`。）

- `--png` 后端：`auto` 依次尝试 `pillow` → `external` → `native`；`pillow` 用系统字体（优先中文可用字体）；`external` 依次查找 `rsvg-convert`、`inkscape`、`magick`、`convert`；`native` 为纯标准库 SDF 光栅器 + 5×7 ASCII 点阵字（非 ASCII 以方框占位并写入 `png_notes`）；`none` 只出 SVG。要求某个具体后端但不可用时回退到 `native` 并把原因写入 `png_notes`/`png_error`。
- `--naive`：对同一 scene/style/mapping 的**每一张图按图序 i** 施加 `apply_drift(style, i)`：调色板 primary/secondary/accent/neutral/surface/border 向 `DRIFT_TINTS[i%6]` 混合 0.4、字体栈换成 `DRIFT_FONTS[i%4]`、线宽取 `[1.25, 2.5, 3.25, 1.75][i%4]`（强调线宽 = 1.5×）、圆角取 `[8, 18, 10, 22][i%4]`、图标变体 `v{i%3}` 并把图标整体旋转 `(i*30)%360` 度。仅用于对照，不写 `style_config.json`/`asset_mapping.json`，清单名为 `naive_manifest.json`。
- 布局（`build_figure`）：对象按 `count` 展开为实例（顺序即 `objects` 顺序）；`layout` 为 `free`（或全部对象都带 `x`/`y` 且未指定 layout）时用对象自带归一化坐标 `x,y ∈ [0,1]` 定位，卡片约 96–156 宽、110–190 高；其余为网格排版：`grid` 按 `cols`（1–8，缺省取 `ceil(sqrt(n))` 且上限 4）排列；`row` 在水平方向排成一行（≤5 个），超过 5 个自动分成多行，垂直方向则是单列（≤5 个）再分列；`flow` 为通用的“每行≤5 个（水平）/ 每列≤4 个（垂直）”分块排布。列距在多列时 48，行距在多行时 30（行数≥4 时收紧为 22）；卡片宽上限 156、高上限 196，下限 88×72；`rl` 反向列序，`bt` 反向行序；整体在内容区居中。超长标签/说明自动换行，纵向溢出会在 `warnings` 提示但不截断文字。
- 连线：对象中心连线扣除两端卡片边界外偏 5；箭头长 12、半宽 6.5；自环/零长度/引用缺失会被跳过并记入 `edge_skips`。
- 边的 `label` 绘制为药丸底标签（宽度按文本单位估算 `units*size_note+12`，高 `size_note+8`），水平连线标签在中点上方偏移 `高/2+6`，垂直连线标签在中点右侧偏移 `宽/2+6`。

### verify
- 读 `render_manifest.json`（或 `--manifest` 指定文件），校验清单存在、图数量、SVG 可解析、`svg_sha256` 与磁盘一致、SVG 卫生（`svgscan`：无 `<script>`、`on*` 事件属性、`javascript:`、外链 `href`/`xlink:href` 到 http(s)）、标题存在、PNG 预览存在且签名/大小/`png_sha256` 有效（`require_png`）、调色板/字体/线宽/圆角/图标/数量/标签/素材解析全部达标；`counts_preserved` 还要求 `extra_instances == 0`。
- 检查项命名：`manifest_present`、`figures_rendered`、`svg_xml_valid`、`svg_hashes`、`svg_hygiene`、`titles_present`、`png_previews`、`palette_locked`、`fonts_locked`、`strokes_locked`、`radii_locked`、`icons_consistent`、`counts_preserved`、`labels_preserved`、`assets_resolved`（`--no-png` 时省略 `png_previews`）。任一 `ok=false` 时该项进入 `failed`、`status='failed'`。
- `--out-json` 保存完整报告；`--no-png` 跳过 PNG 存在性要求；`--allow-fail` 不因失败返回 1。

### audit
- `audit --style S --svg f1.svg f2.svg … [--mapping M] [--scene SC] [--out report.json]`：对任意 SVG（包括非本流水线生成的）按同一口径计算 5 项风格指标；给出 `--scene` 时再计算标签与数量保留；给出 `--mapping` 时用素材规范图标指纹作为期望。

### svgscan
- 检查每个 SVG 是否含脚本、事件属性或外部引用；有命中时退出码 1。

### contract
- `contract --case case.json [--result result.json]`：打印解析出的契约（`found`、`path`、`required`、`raw`、`warnings`）；给出 `--result` 时检查字段，缺失则退出码 1，输出 `check.required_count/present/missing/ok`。

### demo
- 一键跑通全流程：读取 `assets/case_demo.json`（自造虚构样例），渲染统一版到 `--out`（默认当前目录 `graphics-series-demo/`）、渲染漂移基线到 `<out>/naive-baseline/`，写出 `scene.json`、`style_config.json`、`asset_mapping.json`、`result.json`、`demo_report.json`（含 `"synthetic_sample": true` 与 `comparison` 对照表）。可带 `--png` 与 `--set`。
- `demo_report.json` 的 `comparison` 逐项给出 `{unified, naive, delta}`：`palette_adherence_pct`、`font_adherence_pct`、`stroke_adherence_pct`、`radius_adherence_pct`、`glyph_consistency_pct`、`label_preservation_pct`、`count_preservation_pct`、`consistency_index`。

### version
- 打印 `version`、Python 版本、全部 schema 标识、内置图标数与 PNG 后端列表。

## 4. 复用流程（新增/替换图稿或素材）

1. 在 `case.json` 中追加新图或新对象，沿用已有素材 id/名称；新素材给出 `name`、`icon_hint` 或 `aliases` 以便命中。
2. 先跑 `map`：新对象若未命中会出现在 `unresolved`，按提示补充 `asset` 或 `aliases` 后重跑。
3. 若需调整已确认的风格（如品牌主色），用 `--set palette.primary=#XXXXXX` 生成新 `style_config.json`；所有图共享同一份配置，角色色位与字体自动沿用。
4. 重新 `render → result`；`verify` 的 `icons_consistent` 会保证同一素材跨图仍是同一图标指纹，`palette_locked`/`fonts_locked`/`strokes_locked`/`radii_locked` 保证新图不引入漂移。
5. 仅检查外部来件（如合作者交付的 SVG）是否仍符合系列风格时，直接 `audit --style style_config.json --svg …` 即可得到同样口径的指标。

## 5. 错误与退出码

| 退出码 | 场景 |
| --- | --- |
| 0 | 成功（`verify` 通过；`result` 为 `completed`；`svgscan` 无命中；`contract --result` 无缺失） |
| 1 | 校验未通过（`verify` 有 `failed`；`result` 状态非 `completed`；`svgscan` 有命中；`contract` 字段缺失）——可用 `--allow-fail` / `--allow-partial` 覆盖 |
| 2 | 输入错误：文件不存在/JSON 无法解析、缺必填参数、`--set` 键或取值非法、样式校验失败、未知子命令（stderr 以 `error:` 开头） |

常见处置：JSON 解析失败时先检查 case 编码（要求 UTF-8，可带 BOM）；`--set palette.xxx` 颜色非法会直接提示 `bad --set color`；`render` 找不到 manifest 时先确认 `--out` 与 `verify/result` 的 `--out` 指向同一目录。
