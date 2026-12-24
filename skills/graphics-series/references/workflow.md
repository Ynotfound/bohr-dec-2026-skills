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
│   ├── series.py            CLI（inspect/style/adopt/map/render/verify/audit/svgscan/contract/result/run/demo/version）
│   ├── gs_style.py          样式令牌与对比度
│   ├── gs_icons.py          32 个内置图标与指纹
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
| 1 采纳摘要 | `inspect` | `--case case.json`，可选 `--input-dir`、`--base-style`、`--base-mapping` | 摘要 JSON：`case_id`、`top_keys`、`series_title`、`direction`、`assets`/`figures`/`objects`/`edges` 计数、`contract_found`、`contract_required`、`contract_files`、`input_files`、`prior_style`、`prior_mapping`、`prior_warnings`、`reference_style`、`reference_warnings`、`heuristic_adoption`、`adopt_warnings`、`figure_summary`、`asset_summary` |
| 2 样式 | `style` | `--case`、可选 `--set KEY=VALUE`（可重复）、`--case-id`、`--base-style FILE`、`--no-reuse` | `style_config.json`（schema `graphics-series.style/1`），见 `style-rules.md` |
| 3 归一化 | `adopt` | `--case`、可选 `--direction lr\|rl\|tb\|bt` | `scene.json`（schema `graphics-series.scene/1`）：`case_id`、`series_title`、`direction`、`assets`、`figures`（`id/title/caption/layout/direction/stem/objects/edges`）、`adopt_report` |
| 4 映射 | `map` | `--scene` + `--style`（或 `--case` 现场构建样式，可带 `--set`、`--base-style`），可选 `--base-mapping FILE`、`--no-reuse` | `asset_mapping.json`（schema `graphics-series.assets/1`）：`assets` 台账（每件素材的 `id/name/type/icon/glyph/palette_slot/available/used_total/used_by_figures/unused`）、`objects`（每图每对象的绑定与匹配依据）、`unresolved`、`warnings` |
| 5 渲染 | `render` | `--scene --style --mapping --out DIR`，`--png auto\|pillow\|external\|native\|none`，`--naive` | `figures/<stem>.svg`、`figures/<stem>.png`、`render_manifest.json`（`--naive` 时为 `naive_manifest.json`，仅写 SVG/PNG 不写 style/mapping） |
| 6 校验 | `verify` | `--out DIR --scene --style --mapping`，可选 `--manifest`、`--no-png`、`--out-json FILE`、`--allow-fail` | 校验报告（schema `graphics-series.verify/1`）：`status`、`checks`、`failed`、`metrics`、`counts`、`figures`、`warnings`、`unresolved` |
| 7 结果 | `result` | `--out DIR --scene --style --mapping`，可选 `--case`、`--manifest`、`--no-png`、`--allow-partial` | 重新校验后写 `result.json`、`style_config.json`、`asset_mapping.json` 到输出目录 |

`--out` 传给 `inspect/style/adopt/map/audit/verify --out-json/svgscan/contract` 时写文件，省略则打印到 stdout。`verify` 失败（`failed` 非空）退出码 1，`result` 状态非 `completed` 退出码 1，二者分别可用 `--allow-fail` / `--allow-partial` 改为 0 仅输出报告。

一键命令 `run` 按顺序执行 adopt → style → map → render → verify → result，默认 `--case /input/case.json`、`--out /app/output`、`--work /app/work`、`--png auto`，并支持 `--set`、`--direction`、`--base-style`、`--base-mapping`、`--no-reuse`、`--no-png`、`--allow-partial`，以及恢复参数 `--scene FILE`、`--style-file FILE`、`--mapping-file FILE`（分别替换启发式采纳/样式/映射结果）。渲染后调用 `ensure_contract_files` 把契约要求的预览/导出路径从已生成产物复制到位，复制记录写入 `render_manifest.contract_copies`、`result.notes` 与 `output_files`。它会把 `scene.json`、`style_config.json`、`asset_mapping.json` 写入 `--work`，把图件、清单与最终产物写入 `--out`；任一阶段抛出异常时仍向 `--out` 写出一份 `status=failed` 的诚实 `result.json`（含 `run_exception` 检查与 `run failure` 不确定性，契约字段按别名/case 标量/空值补齐），stderr 输出 `error: run aborted during ...`，退出码 1。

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

最后一步内部会执行与 `verify` 相同的检查并把结果写入 `result.json`；也可以直接执行 `python3 $SK/scripts/series.py run --case /input/case.json --out $O --work $W --png auto` 一步完成（默认参数即平台路径）。若因环境缺 Pillow 与外部转换器而使用 `--png none` 渲染，可给 `verify`/`result` 加 `--no-png`：此时不产生 `png_previews` 检查项（`checks` 中无此项），其余检查照常；平台契约通常要求 PNG 预览，建议保留默认 `--png auto`。

## 3. 命令细节

### inspect
- `--direction` 强制覆盖方向后观察布局变化。
- 输出还含 `contract_files`（契约必需文件清单）、`input_files`（`--input-dir` 或 case 所在目录前 40 个文件的 `{name, ext, bytes}`）、`prior_style`、`prior_mapping`（case 引用的既有样式/映射来源，或 `--base-style`/`--base-mapping`）与 `prior_warnings`（引用但缺失的文件等）；显式指定的文件无法解析时记为 `error`。
- `adopt_warnings` 来自 `gs_case.adopt_case` 的 `adopt_report`：启发式采纳（字段别名、布局推断、数量缺失、SVG-only 标签抽取、素材自动合成、源 SVG 不可读、无对象列表或位图源图需人工解析等）会在此列出；`heuristic_adoption=true` 时该提示也进入 `result.json` 的 `uncertainties`。
- `reference_style` 为参考样式推断来源（case 的 `reference_style` 类字段或输入目录中匹配 `reference/ref-/ref_/styleref/参考` 的 SVG/PNG/JPG 文件），`reference_warnings` 记录推断告警。

### style
- 读取 case 中样式容器（`style_requirements` / `style` / `style_config` / `样式要求` 等别名，见 `gs_style._collect`），兼容扁平与嵌套写法（如 `font.sizes.title`、`stroke.width`、`stroke.width_emphasis`、`icon.size`、`rules.direction`）。
- 基底复用：默认在 case 中查找既有样式引用（`style_config`、`style_config_path`、`base_style`、`prior_style`、`confirmed_style`、`previous_style`、`existing_style` 等键，或在 `prior/previous/confirmed/base/reuse/existing` 容器内），也可用 `--base-style FILE` 显式指定；既可是样式对象也可是文件路径（相对路径相对 case 所在目录解析）。`build_style_from_case` 先按 case 推导，再把 case 显式给出的令牌（`sources` 非 `default/override/derived...`）叠加到基底的规范令牌上，最后应用 `--set` 并校验；`--no-reuse` 关闭自动复用。case 引用文件不存在时只告警并继续，显式 `--base-style` 不存在则报错退出 2。
- `--set` 支持 9 角色颜色、字体家族与三档字号、线宽/强调线宽/圆角、图标尺寸、画布宽高、全局方向、`palette_slots`；未知键或越界值直接报错退出 2。
- 样式生成后立即 `validate_style`，失败即退出 2（正常情况不会失败：含给定色的对比对被跳过，派生角色会被自动微调）。
- 文字要求解析：`style_requirements` 可为对象或字符串/字符串列表（`task.md` 中的样式文字也会作为额外文本传入）；样式对象与顶层样式文字要求同时存在时 `style_raw_from_case` 合并两者后解析（仅并入字符串或以字符串为元素的样式文本列表，含对象元素的列表如参考图列表不并入样式原始数据）。`parse_style_text` 按颜色前的关键词窗口（主色/辅助色/强调色/背景/文字色等）分配角色，并解析字体家族、标题/标签/图注字号、线宽、强调线宽、圆角、图标尺寸、画布宽高、方向与色位，除 `key: value` 形式外也识别自然表述（如“字体统一使用 Arial/无衬线字体 Arial/字体（Arial）”“标题 24px”“标题字号 28”“label 16”“note 12”“标签 16”“注释 12px”“stroke 2.5px”“radius 12px”“图标 64px”“palette slots primary,secondary,accent”）；字体回退仅识别常见字体名且要求同一行前文有字体提示语，避免把普通英文/中文说明误当字体名；来源路径写入 `sources`（如 `style_requirements[0].palette.primary`）。
- 参考样式推断：`parse_reference_svg` 由填色/描边频次、明度与饱和度启发式推出背景/面板/文字/边框/主辅强调色、字体家族、字号（最大=标题、最小=图注、中位或最小=标签）、线宽众数、圆角众数与画布；`parse_reference_raster` 需 Pillow，按 64px 缩略图 16 级量化取色（仅配色）。令牌合并顺序：参考样式 < 基底样式 < case 显式令牌 < `--set`；参考来源与告警写入 `style.reference` 并进入 `notes`/`uncertainties`。
- case/覆盖显式给出的颜色一律原样保留；对比度不足时记入 `style.contrast_warnings`（`{token, value, background, reason}`）并进入 `result.json` 的 `uncertainties`（`item='contrast warning'`）。仅默认推导/派生角色被微调时 `style.adjustments` 记录 `{token, from, to, reason}`（`item='contrast adjustment'`）。

### adopt
- 将中英文字段别名、不同 `figures` 写法（列表/字典 `{id: {...}}`）、`objects` 列表、`edges`（`from/to`、`source/target`、`起点/终点` 等）归一化为统一 scene；对象/图对象内层字段优先按直接键名（含英文与中文别名）查找，避免嵌套同名键误取。
- 对象字段：`id`、`label`（缺省用 id）、`note`、`count`（归一化 1–12，超出加 `clamped` 警告）、`asset`（可选显式绑定）、`icon`/`icon_hint`、`palette_slot`，以及位置别名 `position/pos/center/centre/xy/coords/coord/位置/坐标/中心`（列表 `[x, y]`、对象 `{x, y}` 或字符串 `x,y`）以及 `left`/`top`/`cx`/`cy` 归一化为 `x`/`y`。
- 图字段：`id`、`title`、`caption`、`layout`（`flow` / `row` / `grid` / `free`，也可为对象：`type/mode/kind/layout/name/类型/模式/布局`，并支持 `cols/columns/n_cols/grid_cols/列数/列` 与 `direction/orientation/flow/方向`）、`direction`（缺省继承全局）、`cols`（grid 列数）、`action`（`action/operation/change/status/state/操作/变更/状态/任务`）、`stem`（`stem/output_file/output/filename/输出文件名` 等，渲染时作为输出文件名）；图上的 `source`/SVG 文件路径字段（如 `file/path/source_file/svg_file/input_file/原文件/输入图` 等）或内联 SVG 字符串也保留在 scene 中备用。
- 多容器合并：素材与图稿可分散在 `assets`/`additional_assets`/`extra_assets`/`new_assets`/`新增素材` 与 `figures`/`existing_figures`/`new_figure(s)`/`figures_data` 等多个别名容器中，按出现顺序合并；重复图 id 会合并对象/连线并告警。
- 仅有 SVG 的图：当图没有对象列表但提供内联 SVG 或可读的 `source` SVG 文件时，`extract_svg_texts` 解析 XML（含 `transform="translate(...)"` 偏移），跳过 `defs/style/script/metadata/desc/title` 以及 `gs-title/gs-caption/gs-edge` 节点，提取其余 `<text>` 文本与坐标（拼接 `<tspan>`、规范空白、最多 48 条、不去重），按 `o1..oN` 生成对象；有坐标时按画布宽高（`width/height/viewBox`）换算为 0–1 的 `x/y`，并据坐标跨度推断方向（纵向跨度 > 1.5 倍横向为 `tb`，反之为 `lr`），警告文本带 `with positions`。
- 边字段：`from`、`to`、`label`（可选）。

### map
- 匹配顺序（`gs_case.match_assets`）：既有映射复用（`method='reuse'`，得分 100；来自 `prior_assets` 或 `prior_pairs`/既有 `mappings`，无显式 `asset` 时按 `(figure, object)` 命中，并继承其 `palette_slot`/`icon`）→ 显式 `asset` id → 显式素材名/别名（`explicit_name`）→ 素材名/别名精确匹配（`exact`）→ 角色/类型匹配（`role`）→ 名称包含（`contain`/`role_contain`）→ 字符重叠（`overlap`）→ 关键词（`keyword`）→ 图标提示回退（`icon`/`icon+text`，阈值 48）；均不命中才进入 `unresolved`。中文单字素材名允许参与包含匹配。
- 既有映射来源：case 中 `base_mapping`、`base_mapping_path`、`prior_mapping`、`confirmed_mapping`、`previous_mapping`、`existing_mapping`、`asset_mapping_path`、`mapping_file`、`asset_mapping` 等键（或 `--base-mapping FILE`）；值为对象（含 `mappings`/`assets`）或文件路径，路径相对 case 所在目录解析；引用文件缺失只告警并继续。
- 素材台账缺失时：若对象带 `icon_hint`/`asset` 等提示则按提示合成素材；否则按对象标签合成 `auto-01...` 素材，并写 `scene has no assets catalog or hints; synthesized N assets from object labels (verify mapping manually)` 告警。
- 图标回退：文本匹配失败时用 `gs_icons.match_icon(label + role)` 推断图标；若台账中恰有一个同图标候选则绑定为 `icon`（得分 50），多个候选时取词法得分唯一最高且 >0 者为 `icon+text`（得分至少 48），否则仍进 `unresolved`。
- 每件素材首次绑定后固定图标键 `icon`、指纹 `glyph`（`gs_icons.icon_fingerprint`）与色位 `palette_slot`（按 `style.palette_slots` 轮转），系列各图复用同一素材时沿用同一组图标/色位。
- 统计 `used_total`、`used_by_figures`；`used_total=0` 的素材标 `unused=true`；`used_total > available` 时写 `warnings`（`asset X used N times > available M; quantity conflict flagged`），不删减实例。
- `--set`/`--case-id` 仅在未传 `--style`、现场从 `--case` 构建样式时生效（保证色位与样式一致）；`--base-style` 同上；`--no-reuse` 同时关闭样式与映射的自动复用。

### render
- 逐图渲染 `figures/<stem>.svg`（stem 由 `figure_stems` 生成：优先图对象的 `stem` 字段，否则 `<sanitized id>`，冲突加序号）与 `figures/<stem>.png`，并写清单：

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

- `--png` 后端：`auto` 依次尝试 `pillow` → `external` → `native`；`pillow` 用系统字体（优先中文可用字体；候选列表后追加对 `/usr/share/fonts`、`/usr/local/share/fonts`、`/System/Library/Fonts`、`/Library/Fonts` 及 `SystemRoot/Fonts` 的确定性扫描，按中文字体优先排序并缓存）；`external` 依次查找 `rsvg-convert`、`inkscape`、`magick`、`convert`；`native` 为纯标准库 SDF 光栅器 + 5×7 ASCII 点阵字（非 ASCII 以方框占位并写入 `png_notes`）；`none` 只出 SVG。要求某个具体后端但不可用时回退到 `native` 并把原因写入 `png_notes`/`png_error`。
- `--naive`：对同一 scene/style/mapping 的**每一张图按图序 i** 施加 `apply_drift(style, i)`：调色板 primary/secondary/accent/neutral/surface/border 向 `DRIFT_TINTS[i%6]` 混合 0.4、字体栈换成 `DRIFT_FONTS[i%4]`、线宽取 `[1.25, 2.5, 3.25, 1.75][i%4]`（强调线宽 = 1.5×）、圆角取 `[8, 18, 10, 22][i%4]`、图标变体 `v{i%3}` 并把图标整体旋转 `(i*30)%360` 度。仅用于对照，不写 `style_config.json`/`asset_mapping.json`，清单名为 `naive_manifest.json`。
- 布局（`build_figure`）：对象按 `count` 展开为实例（顺序即 `objects` 顺序）；`layout` 为 `free`（或全部对象都带 `x`/`y` 且未指定 layout）时用对象自带坐标定位：若存在越出 `[0,1]` 的坐标且全部点落在画布像素范围 `[0,W]×[0,H]` 内，则按 `x/W, y/H` 归一化；否则若仍越界，则按所有点的最小/最大坐标做跨度归一化；最后钳制到 `[0,1]`。卡片约 96–156 宽、110–190 高；其余为网格排版：`grid` 按 `cols`（1–8，缺省取 `ceil(sqrt(n))` 且上限 4）排列；`row` 在水平方向排成一行（≤5 个），超过 5 个自动分成多行，垂直方向则是单列（≤5 个）再分列；`flow` 为通用的“每行≤5 个（水平）/ 每列≤4 个（垂直）”分块排布。列距在多列时 48，行距在多行时 30（行数≥4 时收紧为 22）；卡片宽上限 156、高上限 196，标称下限 88×72；若显式 `cols`/`rows` 超出画布容量，按最小卡片 88×72 与最小间距 4 计算可容纳列/行（列容量 floor((内容宽+4)/92)、行容量 floor((内容高+4)/76)）并自动收紧（`layout clamped columns/rows ... to fit canvas`）；容量内若标称间距/卡片超界则只收紧间距（最低 4）与卡片尺寸（最低 24×24）而不改变行列方向，分别写 `layout gaps tightened to fit canvas`、`layout tiles shrunk below nominal size` / `layout ... exceeds content area` 告警；`rl` 反向列序，`bt` 反向行序；整体在内容区居中。超长标签/说明自动换行，纵向溢出会在 `warnings` 提示但不截断文字；标签/标题/图注中的换行、制表符与 XML 非法控制字符先归一为空格再换行与转义。
- 连线：对象中心连线扣除两端卡片边界外偏 5；箭头长 12、半宽 6.5；自环/零长度/引用缺失会被跳过并记入 `edge_skips`。
- 边的 `label` 绘制为药丸底标签（宽度按文本单位估算 `units*size_note+12`，高 `size_note+8`），水平连线标签在中点上方偏移 `高/2+6`，垂直连线标签在中点右侧偏移 `宽/2+6`。

### verify
- 读 `render_manifest.json`（或 `--manifest` 指定文件），校验清单存在、图数量、SVG 可解析、`svg_sha256` 与磁盘一致、SVG 卫生（`svgscan`：无 `<script>`、`on*` 事件属性、`javascript:`、外链 `href`/`xlink:href` 到 http(s)）、标题存在、PNG 预览存在且签名/大小/`png_sha256` 有效（`require_png`）、调色板/字体/线宽/圆角/图标/数量/标签/素材解析全部达标；`counts_preserved` 还要求 `extra_instances == 0`。
- 检查项命名：`manifest_present`、`figures_rendered`、`svg_xml_valid`、`svg_hashes`、`svg_hygiene`、`titles_present`、`png_previews`、`palette_locked`、`fonts_locked`、`strokes_locked`、`radii_locked`、`icons_consistent`、`counts_preserved`、`labels_preserved`、`assets_resolved`（`--no-png` 时省略 `png_previews`，共 15 项或 14 项）。任一 `ok=false` 时该项进入 `failed`、`status='failed'`。`result`/`run` 组装时再追加 `contract_fields`，契约列出必需文件时追加 `contract_files`（共 16 或 17 项）。
- `--out-json` 保存完整报告；`--no-png` 跳过 PNG 存在性要求；`--allow-fail` 不因失败返回 1。

### audit
- `audit --style S --svg f1.svg f2.svg … [--mapping M] [--scene SC] [--out report.json]`：对任意 SVG（包括非本流水线生成的）按同一口径计算 5 项风格指标；给出 `--scene` 时再计算标签与数量保留；给出 `--mapping` 时用素材规范图标指纹作为期望。

### svgscan
- 检查每个 SVG 是否含脚本、事件属性或外部引用；有命中时退出码 1。

### contract
- `contract --case case.json [--result result.json] [--outdir DIR] [--out FILE]`：打印解析出的契约（`found`、`path`、`required`、`files`、`raw`、`warnings`）；给出 `--result` 时检查字段与必需文件（`--outdir` 用于补充实际输出目录文件），输出 `check.required_count/present/missing/files_required/files_present/files_missing/ok`；任一缺失则退出码 1。

### run
- `run [--case /input/case.json] [--out /app/output] [--work /app/work] [--png auto] [--no-png] [--scene FILE] [--style-file FILE] [--mapping-file FILE] [--set KEY=VALUE ...] [--direction lr|rl|tb|bt] [--base-style FILE] [--base-mapping FILE] [--no-reuse] [--allow-partial]`：一步执行 adopt → style → map → render → verify → result，复用逻辑与 `style`/`map` 相同（case 自动检测既有样式/映射，显式 `--base-style`/`--base-mapping` 优先）；把 `scene.json`/`style_config.json`/`asset_mapping.json` 写入 `--work`，图件、清单与 `result.json` 写入 `--out`，复用与采纳提示写入 `result.notes`。
- 恢复参数：`--scene FILE` 读取人工修订的 scene（须为含 `figures` 列表的对象，跳过启发式采纳）；`--style-file FILE` 读取已确认样式（经 `validate_style` 校验；若同时给 `--set` 则叠加到该样式后重新 finalize）；`--mapping-file FILE` 读取含 `mappings` 列表的映射。三者都不依赖 case 中的内容，产生 `scene loaded from`/`style loaded from`/`asset mapping loaded from` 备注。契约中的 SVG 文件名若与图名不匹配，`_apply_contract_stems` 会按字母数字规范化相等匹配或按顺序回填 `stem`。
- 契约文件复制：render 后（以及 `result` 命令开始时）调用 `ensure_contract_files`，对展开后的契约文件路径（如 `previews/{figure_id}.png`、`previews/fig1-flow.svg`、`export/style_config.json`）若目标不存在，则从生成产物或输出目录中的 `style_config.json`/`asset_mapping.json`/`render_manifest.json` 复制（`figures/*` 通配路径不做复制，只参与核对）；复制清单写入 `render_manifest.contract_copies`。
- 任一阶段异常（如 case 不存在、`--set` 取值非法、渲染/校验抛错）都会被捕获：向 `--out` 写出结构完整的失败结果 `result.json`（`status='failed'`、`verification.failed=['run_exception']`、`uncertainties` 含 `run failure`、`contract` 字段按别名/case 标量/`null` 补齐），stderr 输出 `error: run aborted during <stage>: ...`，退出码 1。正常完成后若 `result.status` 非 `completed` 也返回 1（`--allow-partial` 时返回 0）。

### demo
- 一键跑通全流程：读取 `assets/case_demo.json`（自造虚构样例），渲染统一版到 `--out`（默认当前目录 `graphics-series-demo/`）、渲染漂移基线到 `<out>/naive-baseline/`，写出 `scene.json`、`style_config.json`、`asset_mapping.json`、`result.json`、`demo_report.json`（含 `"synthetic_sample": true` 与 `comparison` 对照表）。可带 `--png` 与 `--set`。
- `demo_report.json` 的 `comparison` 逐项给出 `{unified, naive, delta}`：`palette_adherence_pct`、`font_adherence_pct`、`stroke_adherence_pct`、`radius_adherence_pct`、`glyph_consistency_pct`、`label_preservation_pct`、`count_preservation_pct`、`consistency_index`。

### version
- 打印 `version`、Python 版本、全部 schema 标识、内置图标数与 PNG 后端列表。

## 4. 复用流程（新增/替换图稿或素材）

1. 在 `case.json` 中追加新图或新对象，沿用已有素材 id/名称；新素材给出 `name`、`icon_hint` 或 `aliases` 以便命中；可把已确认的样式/映射以 `style_config`/`style_config_path`/`base_style` 与 `base_mapping`/`asset_mapping` 等键（或文件路径）写入 case，或直接把 `style_config.json`/`asset_mapping.json` 放在输入目录（自动发现），或用 `--base-style FILE`/`--base-mapping FILE` 指定。参考样式可放 `reference_style.svg` 等文件，或通过 `--style-file` 传入已确认样式。
2. 先跑 `inspect` 查看 `prior_style`/`prior_mapping`/`prior_warnings` 与 `contract_files`；再跑 `map`：新对象若未命中会出现在 `unresolved`，按提示补充 `asset` 或 `aliases` 后重跑。case 显式令牌覆盖基底样式，未给出的令牌沿用基底；已有映射按 `(figure, object)` 复用其素材/图标/色位。
3. 若需调整已确认的风格（如品牌主色），用 `--set palette.primary=#XXXXXX` 生成新 `style_config.json`；所有图共享同一份配置，角色色位与字体自动沿用；给定颜色不会被自动改写，低对比度告警需人工确认。
4. 重新 `render → result`（或直接 `run`）；`verify` 的 `icons_consistent` 会保证同一素材跨图仍是同一图标指纹，`palette_locked`/`fonts_locked`/`strokes_locked`/`radii_locked` 保证新图不引入漂移；`contract_fields`/`contract_files` 保证契约字段与必需文件齐全。
5. 仅检查外部来件（如合作者交付的 SVG）是否仍符合系列风格时，直接 `audit --style style_config.json --svg …` 即可得到同样口径的指标。

## 5. 错误与退出码

| 退出码 | 场景 |
| --- | --- |
| 0 | 成功（`verify` 通过；`result`/`run` 为 `completed`；`svgscan` 无命中；`contract --result` 无缺失） |
| 1 | 校验未通过（`verify` 有 `failed`；`result`/`run` 状态非 `completed`；`svgscan` 有命中；`contract` 字段或必需文件缺失）；`run` 任一阶段异常也会先写失败结果再返回 1——可用 `--allow-fail` / `--allow-partial` 覆盖 |
| 2 | 输入/参数错误（`run` 之外）：文件不存在/JSON 无法解析、缺必填参数、`--set` 键或取值非法、样式校验失败、未知子命令（stderr 以 `error:` 开头） |

常见处置：JSON 解析失败时先检查 case 编码（要求 UTF-8，可带 BOM）；`--set palette.xxx` 颜色非法会直接提示 `bad --set color`；`render` 找不到 manifest 时先确认 `--out` 与 `verify/result` 的 `--out` 指向同一目录。
