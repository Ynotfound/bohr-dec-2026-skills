# 样式规则（style-rules）

本文件说明 `graphics-series` 如何把 `style_requirements` 固化为一份**样式令牌**（`style_config.json`，schema `graphics-series.style/1`），这些令牌如何写进 SVG 属性，以及一致性审计的计算口径。

## 1. 九个调色板角色

| 角色 | 用途 | 默认推导（当 case 未给出时） |
| --- | --- | --- |
| `background` | 画布底色 | `#FFFFFF` |
| `surface` | 对象卡片底色、标题底 | `mix(background, primary, 0.06)` |
| `border` | 对象卡片描边 | `mix(secondary, background, 0.62)` |
| `primary` | 主色位（对象 #1、描边、标题） | `#1F4E79`；若 case 提供了其他具名颜色而缺 primary，取第一个作为 primary |
| `secondary` | 副色位（对象 #2） | `mix(primary, #FFFFFF, 0.38)` |
| `accent` | 强调色位（对象 #3、箭头/离子标记） | `hue_shift(primary, 180)` |
| `neutral` | 中性色（对象 #0 及连线） | `mix(primary, #595959, 0.8)` |
| `text` | 正文/标题文字 | `mix(neutral, #111111, 0.6)` |
| `muted` | 图注、标签说明文字 | `mix(text, background, 0.32)` |

颜色写法统一归一化为大写 `#RRGGBB`：支持 `#RGB`、`#RRGGBB`、`#RRGGBBAA`（丢弃 alpha）、`0xRRGGBB`、`rgb(r,g,b)` / `rgb(r%,g%,b%)`，以及常见英文色名和中文色名（红/蓝/绿/橙/紫/黑/白/灰/黄/青及其“X色”写法，按 matplotlib tab10 或常用值映射）。case 中若带有额外的调色板条目（全字母数字的键），会保留进 `palette` 并记录在 `sources`。

`palette_slots` 默认 `['primary', 'secondary', 'accent']`，渲染与素材映射时按素材顺序循环取用；也可在 case 中或用 `--set palette_slots=primary,accent,secondary` 指定（只保留在调色板中存在的角色；全空时回退到 `['primary']`）。

## 2. WCAG 对比度约束、给定色保真与派生微调

对比度用 WCAG 2.1 相对亮度公式：`contrast(a,b) = (L_hi + 0.05) / (L_lo + 0.05)`，其中 `L = 0.2126*lin(R) + 0.7152*lin(G) + 0.0722*lin(B)`，`lin(v)` 为 sRGB 线性化。

最低对比度要求（`validate_style` 复核同一组，但跳过任一方为给定色的对比对）：

| 前景 | 背景 | 最低比值 |
| --- | --- | --- |
| `text` | `background`、`surface` | 4.5 |
| `muted` | `background`、`surface` | 4.5 |
| `primary`、`secondary`、`accent` | `background`、`surface` | 3.0 |
| `neutral` | `background` | 3.0 |

区分“给定颜色”和“派生角色”：9 个调色板角色中凡由 case/`--set`/基底样式显式给出（`sources['palette.<role>']` 非 `default`/`override`/`derived...`）的颜色一律原样保留，即使低于上表阈值也不改动，只把 `{token, value, background, reason: 'given color contrast X < Y against #BG; kept verbatim'}` 追加到 `style.contrast_warnings`（并进入 `result.json` 的 `uncertainties`，`item='contrast warning'`）；只有默认推导或派生的角色不达标时，`build_style` 才把它向对比目标（背景较亮时取 `#000000`，较暗时取 `#FFFFFF`）以 5% 步长最多混合 20 步，取第一个达标的颜色替换，并在 `style.adjustments` 记录 `{token, from, to, reason: 'contrast X < Y against #BG'}`（`item='contrast adjustment'`）。调整只影响配色，**不改变线宽、字号、圆角或图标**。

例：自造样例中 `palette.secondary=#E08A2C` 对 `#FFFFFF` 对比度 2.68 < 3.0、对 `surface=#F2F6FA` 为 2.47 < 3.0，因是 case 给定颜色而原样保留，两条告警记入 `contrast_warnings`，`adjustments` 为空。

## 3. 字体与字号

- `font.family`：case 指定主字体，缺省 `Noto Sans SC`；`font.stack` 由 `font_stack(family)` 生成规范回退栈（主字体 → Noto Sans SC / Source Han Sans SC / 微软雅黑 / PingFang SC / DejaVu Sans / sans-serif 等，去重）。
- `font.size_title`（默认 20）、`font.size_label`（16）、`font.size_note`（12），均取整数 8–72。
- `font.weight_normal = 400`，`font.weight_emphasis = 600`。
- 判定“字体一致”时不是字符串相等，而是比较主字体家族（`canonical_font` 取回退栈第一个字体名做归一化）；同一份回退栈下的字体属性只有一种规范值。

## 4. 线宽、圆角、图标与画布

- `stroke.width`（默认 2.0，范围 0.5–12），`stroke.width_emphasis` 默认 `1.5 × width`（范围 0.5–16），`linecap = linejoin = round`。
- `stroke.corner_radius`（默认 14，整数 0–40）：对象卡片 `rx=ry=corner_radius`。
- `icon.size`（默认 72，整数 24–120），`icon.mode = flat-tint`，`tint_opacity = 0.15`：图标为扁平单色线条，另叠一层 15% 透明度的同色底衬。
- `canvas.width`（默认 960，320–2400）、`canvas.height`（默认 540，240–2400）、`canvas.margin = 40`。
- `rules.direction`（`lr`/`rl`/`tb`/`bt`，默认 `lr`）、`rules.show_edges = true`、`rules.show_captions = true`。

每个令牌在 `style.sources` 中带来源标注：`default`、`derived:...`、case 中的字段路径、或 `override`（来自 `--set`）。当样式以 case 引用的既有 `style_config` 或 `--base-style` 为基底构建时，基底令牌保留原有来源路径，case 显式给出的令牌覆盖基底并记录为 case 字段路径。

### 4.1 文字要求解析与参考样式推断

- **文字要求（`parse_style_text`）**：`style_requirements` 允许为对象或整段文字/字符串列表（`task.md` 中的样式文字同样传入）；样式对象与顶层文字要求同时存在时合并解析。对每个颜色（`#RGB`/`#RRGGBB`/`rgb(...)` 或英文/中文色名），取紧邻其前 32 个字符的窗口，用 `ROLE_HINT_WORDS`（主色/辅助色/强调色/背景/文字色/边框/面板等）中最后出现的关键词决定角色，无关键词时按 `primary→secondary→accent→neutral→background→surface→border→text→muted` 顺序取第一个未占用角色。另按正则解析字体家族（`字体/font` 等 `key: value` 形式，需命中字体提示词或纯 ASCII/中文短名）、标题/标签/图注字号（`标题字号/标签字号/图注字号` 等）、线宽（`线宽/line_width/stroke_width`，避开“强调线宽”）、强调线宽、圆角、图标尺寸、画布 `WxH`、方向短语（`从上到下/从左到右/...`）与色位（`色位/palette_slots`）。自然表述回退：字体名（常见英文/中文字体名，要求同一行前文出现字体/无衬线/sans-serif 等提示，避免把普通说明误当字体）支持“字体统一使用 Arial / 无衬线字体 Arial/Helvetica / 字体（Arial）”；字号支持 `title 24px`、`标题 26px`、`label 16`、`note 12`、`标签 16`、`注释 12px`（纯数字需落在 8–72）；线宽支持 `stroke 2.5px` / `描边 2px`（要求 px/pt 单位）；圆角支持 `radius 12px`；图标支持 `图标 64px` / `icon 48px`（落在 24–120）；色位支持 `palette slots primary,secondary,accent` 等无冒号写法。来源路径写入 `sources`（如 `style_requirements[0].palette.primary`、`style_requirements[2].rules.direction`）。
- **参考 SVG（`parse_reference_svg`）**：扫描全部元素的 `fill`/`stroke` 频次，明度 ≥ 0.72 且出现最多的颜色作 `background`，矩形填充中明度 ≥ 0.55 且非背景的作 `surface`，`<text>` 填充出现最多者作 `text`，矩形描边（其次任意描边）中出现最多且非背景/文字者作 `border`；其余颜色里取明度 0.06–0.92 且饱和度 ≥ 0.18 的前三个作 `primary`/`secondary`/`accent`，其中低饱和者作 `neutral`。字体取 `<text>` 的 `font-family` 首项，字号去重排序后最大为标题、最小为图注、3 个以上取中位否则同最小为标签；线宽/圆角取众数（圆角仅 `<rect rx/ry>`）；画布取根 `width/height` 或 `viewBox`。来源路径为 `reference:<文件名>.palette.<role>` 等。
- **参考位图（`parse_reference_raster`）**：需要 Pillow，将图片缩到 ≤64px 后按 16 级量化统计颜色（占比 ≥ 2%），明度 ≥ 0.72 作背景、≤ 0.35 作文字、高饱和中间色前三个作主/辅/强调色；不推断字体、线宽与圆角。
- **层合并**：`merge_token_layers` 按“参考样式 < 基底样式 < case 显式令牌 < `--set`”顺序后者覆盖前者；参考来源与告警写入 `style.reference={source, warnings}`，并在 `result.notes` 与 `uncertainties`（`item='reference style'`）标注。所有进入合并结果的调色板角色都按“给定色”处理：低对比度只记 `contrast_warnings`，不改写。

## 5. 样式如何锁定在 SVG 中

渲染器 `gs_scene.build_figure` 把样式令牌落实为结构约定：

1. 根 `<svg>` 有明确 `width/height/viewBox`（画布令牌），`data-schema="graphics-series.figure/1"`、`data-figure`、`data-case` 标识，`<title>` 为图标题，`<desc>` 说明可编辑约定。
2. 顶层 `<g class="gs-figure" font-family="<规范回退栈>" data-style-lock="1">` 给出整图字体与锁定标记；背景 `<rect class="gs-background">` 用 `background` 填充、无描边；标题 `<text class="gs-title">` 用 `text` 色、`size_title` 字号、`weight_emphasis` 字重；标题下的分隔线 `<line class="gs-header-rule">` 用 `primary` 色、`stroke.width`。
3. 对象卡片：`<g class="gs-object" data-object data-asset data-palette-slot data-instance>` 内，卡片 `<rect class="gs-tile">` 的 `fill` 取 `surface`、`stroke` 取 `border`、`stroke-width` 取 `stroke.width`、`rx=ry=corner_radius`；标签 `<text class="gs-label">` 用 `text` 色、`size_label`、`weight_emphasis`；可选说明 `<text class="gs-note">` 用 `muted` 色、`size_note`；图标组 `<g class="gs-icon" data-glyph data-palette-slot>` 内所有形状用该素材色位角色色（`pal[slot]`）与 `stroke.width`，并叠一层 15% 透明度的同色底衬（`icon.tint_opacity`）。
4. 连线组 `<g class="gs-edge">`：路径与箭头用 `neutral` 色与 `stroke.width`；边标签放在圆角药丸底（`background` 填充、`border` 描边、`rx = corner_radius`、`stroke.width`），文字用 `muted` 与 `size_note`；水平连线的标签沿垂直方向偏离连线 `药丸高/2 + 6`，垂直连线的标签沿水平方向右偏 `药丸宽/2 + 6`，避免遮挡箭头。
5. 图注 `<text class="gs-caption">` 用 `muted` 色与 `size_note`。多行文本（标题、标签、说明、图注）用单个 `<text xml:space="preserve">` 内嵌多个 `<tspan>`，紧凑序列化（tspan 之间不插空白），保证在 SVG 阅读器里不出现多余空格且文本内容与原标签逐字一致。

说明：`data-asset` 为绑定素材 id（未解析时为空串并记录 `unresolved`）；`data-instance` 为同一对象在 `count>1` 时的实例序号（从 1 起）。

外部使用者若手改 SVG：请保持上述 `class`、`data-*` 属性、字体栈与令牌值；`verify`/`audit` 依据它们计算一致率。

## 6. 审计口径（`audit` 与 `verify` 共用）

审计函数（`gs_verify.audit_raws` / `audit_svg_list` / `audit_files`）对任意 SVG 文本解析统计，统一流水线与“漂移基线”用**完全相同**的计算方式，保证对比公平：

| 指标 | 计算方式 |
| --- | --- |
| `palette_adherence_pct` | 所有 `fill`/`stroke` 属性（忽略空值与 `none`）中，归一化后属于样式调色板（9 角色 + 额外保留色）的占比；`url(...)`、`currentColor` 等非十六进制值计为不达标 |
| `font_adherence_pct` | `font-family` 属性的字体令牌（去重、规范化的家族名集合）与样式 `font.stack` 的令牌集合完全相同的占比 |
| `stroke_adherence_pct` | `stroke-width` 属性值属于允许集合 `{stroke.width, stroke.width_emphasis}`（容差 0.011）的占比 |
| `radius_adherence_pct` | `rx` 属性（`gs-icon` 组内部除外）等于 `stroke.corner_radius`（容差 0.011）的占比 |
| `glyph_consistency_pct` | 所有 `gs-icon` 组中，`data-glyph` 非空且等于期望指纹的占比：期望指纹优先取 `asset_mapping` 中该对象所绑素材的规范图标指纹，素材不在映射中时回退到同一素材在本次 SVG 集合里出现次数最多的 `data-glyph`（众数，并列取字典序最小） |
| `label_preservation_pct` | 每个期望对象实例（含 `count` 展开）在对应 `gs-object` 组内的 `gs-label` 文本与对象标签逐字相等（`<tspan>` 拼接后比较）的比例 |
| `count_preservation_pct` | 每图每个对象 id 的期望实例数（`count` 归一化到 1–12）与实际渲染的 `gs-object` 组数取 `min(实际, 期望)` 求和后除以期望总数；实际多于期望时多出部分记入 `extra_instances` |
| `consistency_index` | 前五项（调色板、字体、线宽、圆角、图标）的算术平均，四舍五入 2 位 |

说明：分母为 0 的属性类别按 100.0 计（`_pct` 约定），因此空类别的“100%”不代表有观测样本，具体样本量见 `counts`。

`audit` 额外给出 `counts`（对象组数、图标组数、各类属性数、期望/命中实例、期望/命中标签、多余实例、跳过连线）便于复核。`verify` 在指标之外还产出 `checks`（每项含 `name`、`ok`、`detail`）和 `failed` 列表。

## 7. 图标指纹

`gs_icons.icon_fingerprint(icon_key, variant='')` 对图标几何（路径/形状序列）做规范化哈希，取 12 位十六进制作为“形状指纹”。内置图标键共 32 个：`droplet electrode battery molecule crystal catalyst reactor membrane pump valve laser detector computer database vial microscope heat magnet charge wave process document coating beaker cell wafer gear user cloud chart plate generic`（其中 `beaker cell wafer gear user cloud chart plate` 为较新补充的科研/设备图标，`generic` 为无匹配时的回退图标）。同一素材在系列各图中复用同一图标键即得到同一指纹；`apply_drift` 基线会按 `v{i%3}` 轮换图标变体并旋转，导致 `glyph_consistency_pct` 归零，以模拟“图标被改形”的常见漂移。
