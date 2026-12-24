---
name: graphics-series
description: 为科研系列图统一素材与风格：读取 case.json 的素材台账、图稿对象/连线/数量、样式要求与输出契约，生成经过 WCAG 对比度校验的样式配置，按确定性规则绑定素材、图标与角色色位，渲染可编辑 SVG 与 PNG 预览，并输出素材映射、一致性校验报告与 result.json。适用于系列图风格统一、素材复用、图标/配色/字体一致性检查、批量重绘科研图件，以及新增或替换图稿时沿用已确认的素材与样式规则 (figure series, style unification, asset reuse, icon consistency, palette, font, editable SVG, PNG preview, scientific figures, research diagrams)。
---

# graphics-series：科研系列图的素材与风格统一

给定一份 `case.json`（素材台账 + 系列图 + 样式要求 + 输出契约），本技能用一条**确定性流水线**把外观风格锁进一份配置文件，把每个对象绑定到已确认的素材、图标与角色色位，渲染出**可编辑 SVG** 和 **PNG 预览**，并用同一套审计指标证明“风格统一、科学内容未丢”，最后按输出契约写出 `result.json`。

适用挑战：`challenge-c6011c12`（科研绘图·系列图的素材与风格统一）。

## 何时使用（触发条件）

- 任务涉及“系列图 / 多张图 / 图 1 图 2 图 3”的**风格统一**（配色、字体、线宽、圆角、图标一致）。
- 需要在新增、替换或重绘图稿时**复用已确认的素材与样式规则**，并给出素材映射表。
- 需要交付**可编辑 SVG**、PNG 预览、样式配置、验证报告与 `result.json`。
- 需要检查或修复已有 SVG 的配色越界、字体混乱、线宽/圆角漂移、图标变形、标签丢失。
- 英文关键词：figure series, style unification, asset mapping, icon consistency, palette adherence, editable SVG, PNG preview。

## 输入与输出

平台隐藏用例把 `case.json` 放在 `/input/case.json`，工作目录 `/app/work`，技能挂载在 `/skills/weekly-skill/`，最终把 `result.json` 写到 `/app/output/result.json`。

| 输入 | 说明 |
| --- | --- |
| `case.json` | `case_id`、`assets`（素材台账：id/name/type/icon_hint/count/palette_slot_hint）、`figures`（每图 `objects`、`edges`、`layout`、`direction`）、`style_requirements`、`output_contract`。中英文字段别名均可识别 |
| `task.md` | 题目说明，用于人工复核契约与验收点 |

| 输出（写到 `/app/output/`） | 说明 |
| --- | --- |
| `result.json` | 含 `case_id`、`status` 与输出契约要求的全部字段，以及 `figures`、`figure_files`、`preview_files`、`output_files`、`style_config`、`asset_mapping`、`reuse`、`verification`、`metrics`、`checks`、`uncertainties`、`limits`、`notes`、`summary`、`contract` |
| `figures/<stem>.svg` | 权威交付物：可编辑矢量图，文字保留为 `<text>/<tspan>`，对象/图标带 `data-*` 标记 |
| `figures/<stem>.png` | 由同一棵绘制树渲染的预览图（backend 记录在 `render_manifest.json`） |
| `style_config.json` / `asset_mapping.json` / `render_manifest.json` | 样式配置、素材映射与渲染清单（均确定性，无时间戳） |

## 工作流（七步）

1. **inspect**：采纳 `case.json`，输出结构摘要（图数、对象数、素材数、契约字段、启发式采纳标记）。
2. **style**：从 `style_requirements` 提取配色/字体/字号/线宽/圆角/图标尺寸/画布/方向/色位并补全缺失角色；case 显式给出的颜色原样保留，低于 WCAG 阈值时只记入 `contrast_warnings`，仅默认推导/派生角色自动微调并记入 `adjustments`。case 引用既有样式配置或传 `--base-style` 时以它为基底，case 显式令牌覆盖基底（`--no-reuse` 关闭自动复用）。可用 `--set KEY=VALUE` 覆盖。
3. **adopt**：把案例归一化为 `scene`（图 → 对象 → 连线），逐字保留标签、数量（1–12）、方向与布局；识别 `position/位置/坐标` 等位置别名以及 `action/source/svg` 字段，只有 SVG（内联或 `source` 文件）的图会从 `<text>` 提取标签并按序生成占位对象；记录启发式采纳警告。
4. **map**：把每个对象绑定到素材（既有映射复用 → 显式 id → 精确名 → 角色 → 包含 → 二元组相似度 → 关键词 → 图标提示回退，阈值 48；仍不命中才进 `unresolved`），每件素材固定一个图标键与角色色位，供跨图复用；case 未给素材台账时可从对象标签合成 `auto-*` 素材并提示人工核对；检查用量与可用数量冲突、未用素材。
5. **render**：按统一 style 令牌渲染 SVG + PNG。对象组 `gs-object` 带 `data-object/data-asset/data-palette-slot/data-instance`，图标组 `gs-icon` 带 `data-glyph`（规范图标指纹），连线组 `gs-edge`；标签/图注自动换行且逐字不丢。
6. **verify**：解析生成的 SVG，计算调色板/字体/线宽/圆角/图标指纹/标签/数量/素材解析等检查项与指标；任一失败则 `status=failed`。
7. **result**：按 `output_contract` 组装 `result.json`：缺失字段依次尝试别名补位与 case 顶层标量同名补位，仍无值则写 `null` 并列入 `contract.unfilled`/`uncertainties`；契约列出必需文件时追加 `contract_files` 检查；并生成 `style_config.json`、`asset_mapping.json`。

全部步骤都在 `scripts/series.py` 中，纯 Python 标准库；PNG 后端 `auto` 依次尝试 Pillow（可渲染中文）→ 外部 SVG 转换器（rsvg-convert/inkscape/magick）→ 内置标准库光栅器。

## 命令示例

```bash
SK=/skills/weekly-skill
OUT=/app/output

# 0) 环境与版本（可选）
python3 $SK/scripts/series.py version

# 1) 采纳与摘要
python3 $SK/scripts/series.py inspect --case /input/case.json --out /app/work/summary.json

# 2) 样式配置（可用 --set 改单个令牌，例如 --set palette.primary=#B03A2E）
python3 $SK/scripts/series.py style --case /input/case.json --out /app/work/style.json

# 3) 归一化图稿场景
python3 $SK/scripts/series.py adopt --case /input/case.json --out /app/work/scene.json

# 4) 素材与图标映射
python3 $SK/scripts/series.py map --scene /app/work/scene.json --style /app/work/style.json --out /app/work/mapping.json

# 5) 渲染 SVG + PNG 到输出目录
python3 $SK/scripts/series.py render --scene /app/work/scene.json --style /app/work/style.json \
  --mapping /app/work/mapping.json --out $OUT --png auto

# 6) 校验（如需机器可读报告可加 --out-json /app/work/verify.json）
python3 $SK/scripts/series.py verify --out $OUT --scene /app/work/scene.json --style /app/work/style.json \
  --mapping /app/work/mapping.json

# 7) 组装 result.json（契约取自 case.json）
python3 $SK/scripts/series.py result --out $OUT --scene /app/work/scene.json --style /app/work/style.json \
  --mapping /app/work/mapping.json --case /input/case.json

# 一键流水线（默认读 /input/case.json，产物写 /app/output，工作文件写 /app/work）
python3 $SK/scripts/series.py run --case /input/case.json --out $OUT --work /app/work --png auto

# 一键演示（自造虚构样例，不代表官方评分）
python3 $SK/scripts/series.py demo --out /tmp/gs-demo --png auto
```

常用附加命令：`audit --style S --svg A.svg ...`（对任意 SVG 计算一致性指标）、`svgscan --svg A.svg`（检查脚本/事件/外链）、`contract --case case.json --result result.json --outdir /app/output`（核对输出契约字段与必需文件）、`style/map/run --base-style FILE --base-mapping FILE`（指定已确认的样式/映射作为基底复用，`--no-reuse` 关闭自动复用）、`render --naive`（渲染“故意漂移”的基线，仅用于对比）。

## 样式覆盖（`--set`）

| 键 | 示例 | 说明 |
| --- | --- | --- |
| `palette.<role>` | `palette.primary=#B03A2E` | 9 个角色：primary secondary accent neutral text muted border surface background |
| `font.family` | `font.family=Source Han Sans SC` | 主字体（自动补全回退栈） |
| `font.size_title` / `font.size_label` / `font.size_note` | `font.size_label=16` | 字号 8–72 |
| `stroke.width` / `stroke.width_emphasis` / `stroke.corner_radius` | `stroke.width=2.0` | 线宽/强调线宽/圆角 |
| `icon.size` | `icon.size=72` | 图标基准尺寸 24–120 |
| `canvas.width` / `canvas.height` | `canvas.width=960` | 画布尺寸 |
| `rules.direction` | `rules.direction=tb` | 全局方向 lr/rl/tb/bt |
| `palette_slots` | `palette_slots=primary,accent` | 素材循环使用的角色色位 |

## 输出契约

`parse_contract` 兼容 `output_contract` / `output_requirements` / `交付要求` 等键，`required_fields` / `required` / `必须字段` 等字段清单（含对象元素 `{name/field/key}`），`required_files` / `required_outputs` / `files` / `输出文件` 等文件清单，以及 `result` / `outputs` / `fields` 等包裹层；看起来像文件路径（带目录或以 `.svg/.png/.json` 等结尾）的字符串会归入 `files` 而不是必需字段。`build_result` 总会写出 `case_id`、`status`、`figures`、`figure_files`、`preview_files`、`output_files`、`assets`、`style_config`、`asset_mapping`、`reuse`、`verification`、`metrics`、`checks`、`uncertainties`、`limits`、`notes`、`summary`、`contract`；契约要求的字段若不在默认集合，会依次尝试别名补位（如 `style`→`style_config`、`mapping`→`asset_mapping`）与 case 顶层标量同名补位，仍无值则写 `null` 并记入 `contract.unfilled` 与 `uncertainties`；`contract.ok` 仅由必填字段是否存在及必需文件是否存在决定，缺文件时 `contract_files` 检查失败、`status=partial`。详见 `references/output-contract.md`。

## 校验与复核

`verify` 的检查项：`manifest_present`、`figures_rendered`、`svg_xml_valid`、`svg_hashes`、`svg_hygiene`、`titles_present`、`png_previews`、`palette_locked`、`fonts_locked`、`strokes_locked`、`radii_locked`、`icons_consistent`、`counts_preserved`、`labels_preserved`、`assets_resolved`（`result` 组装时追加 `contract_fields`，契约列出必需文件时再追加 `contract_files`）；指标包括 `palette_adherence_pct`、`font_adherence_pct`、`stroke_adherence_pct`、`radius_adherence_pct`、`glyph_consistency_pct`、`label_preservation_pct`、`count_preservation_pct`、`consistency_index`（前五项均值）。

自造虚构样例（`assets/case_demo.json`，3 张图、13 个对象实例、8 件素材）实测：统一流水线 `consistency_index=100.0`、16 项检查全部通过；同一渲染器的“故意漂移”基线 `consistency_index=4.38`（调色板 21.92%、字体/线宽/圆角/图标指纹 0%），两者标签与数量保留均为 100%。样例给定的 `palette.secondary=#E08A2C` 原样保留，2 条低对比度告警写入 `style_config.contrast_warnings` 与 `result.uncertainties`。以上为自造样例，不代表官方评分；详见 `SUBMISSION.md`。

## 限制与异常处置

- **PNG 与中文**：内置原生光栅器仅含 ASCII 5×7 点阵字形，非 ASCII 字符以方框占位并在 `png_notes`、`uncertainties` 记录；Pillow 可用时使用系统字体（如微软雅黑 / Noto CJK）渲染完整 Unicode。SVG 始终是权威交付物。
- **给定颜色与对比度**：case/`--set`/基底样式中显式给出的颜色不会被改动；低于 WCAG 阈值只记入 `contrast_warnings`（同步进入 `uncertainties`），由人工决定是否调整；自动微调仅作用于默认推导/派生角色并记入 `adjustments`。
- **素材未解析**：对象未给素材且与台账相似度低于阈值 48，或显式写了不存在的素材 id → 进入 `unresolved`，`assets_resolved` 失败、`status=partial`（图标关键词可命中同图标候选时以 `icon`/`icon+text` 方法绑定；case 无素材台账时从对象标签合成 `auto-*` 素材并提示人工核对）。处置：在 case 或 scene 中补充 `asset`/`aliases`/`icon_hint`，回到 `map` 重跑 `render`、`verify`、`result`。
- **基底复用与 SVG-only 图**：case 引用的既有样式/映射文件不存在时只在 `notes`/`prior_warnings` 提示并继续，`--base-style`/`--base-mapping` 显式指定的文件不存在才报错。仅从 SVG 文本抽取的对象是按顺序编号 `o1..oN` 的占位对象，需人工核对标签、位置与素材绑定后再定稿。
- **素材数量冲突**：某素材使用次数超过 `count` 时在 `mapping.warnings` 与 `uncertainties` 标记 `quantity conflict`，图仍会完整画出所有对象实例，不擅自删减。
- **连线异常**：边引用不存在的对象或零长度时跳过并在 `render_manifest.json` 的 `edge_skips`、`uncertainties` 记录，不阻塞渲染。
- **数量与文本**：对象 `count` 归一化到 1–12（超出记录 clamped 警告）；超长标签/图注自动换行，`<tspan>` 拼接后与原文逐字一致，SVG 文本保持可编辑。
- **契约缺失与补位**：`case.json` 中没有可解析的输出契约时，`contract.found=false`，仍按默认字段集输出并在 `notes` 提示人工对照 `task.md`。契约字段无法映射时写 `null` 并列入 `contract.unfilled` 与 `uncertainties`；契约列出的必需文件缺失会使 `contract_files` 失败、`status=partial`。
- **CLI 退出码**：`0` 成功；`2` 输入/参数/样式错误（stderr 以 `error:` 开头）；`verify`/`result` 校验未通过返回 `1`（可用 `--allow-fail`/`--allow-partial` 仅输出报告）；`run` 任一阶段异常都会向 `--out` 写出 `status=failed` 的诚实 `result.json`（含 `run_exception` 检查与 `run failure` 不确定性）并返回 `1`，状态非 `completed` 时也返回 `1`（`--allow-partial` 改为 0）。
- **确定性**：所有输出不含时间戳与随机数，同一输入、同一 PNG 后端重复渲染得到字节级一致的 SVG 与 PNG（Pillow 渲染依赖系统字体版本，跨机器预览像素可能不同，SVG 不受影响）。

## 参考文件

- `references/style-rules.md`：样式令牌、对比度规则、SVG 属性锁定与审计口径。
- `references/workflow.md`：七步流水线、各命令参数、目录结构与复用流程。
- `references/output-contract.md`：`result.json` 字段、契约解析规则、校验检查项与 `status` 语义。
- `scripts/`：`series.py`（CLI）与 `gs_style.py`、`gs_icons.py`、`gs_case.py`、`gs_scene.py`、`gs_png.py`、`gs_verify.py`、`gs_result.py`。
- `assets/case_demo.json`：自造虚构样例（含 8 件虚构素材、3 张虚构图稿、虚构契约）。
