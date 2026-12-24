# SUBMISSION · graphics-series

- 挑战：`challenge-c6011c12` 科研绘图·系列图的素材与风格统一（G01 系列图的素材与风格统一）
- 技能目录：`/skills/weekly-skill/`（仓库路径 `skills/graphics-series/`）
- 运行环境：Python 3 标准库；Pillow 为可选增强（用于 PNG 预览渲染中文系统字体），无 Pillow 时回退纯标准库光栅器或外部 SVG 转换器
- 声明：本文“好效果”中的数值全部来自本技能自带的自造样例 `assets/case_demo.json`（**自造样例，不代表官方评分**）

## 好任务

题目给定一份 `case.json`：一组已确认的素材台账（id、名称、类型、图标提示、可用数量）、若干张系列图（每张图有标题、对象、对象数量、标签、连线、布局与方向）、样式要求（配色角色、字体与字号、线宽、圆角、图标尺寸、画布、方向、色位）以及输出契约。要求把这组图按统一的素材与风格重绘，并交付：

1. **可编辑 SVG**（权威交付物）与 PNG 预览；
2. **可复用的样式配置**与**素材映射表**（含未用素材）；
3. 满足输出契约的 `result.json`。

评分关注三点：指定的对象/素材/数量是否正确；系列图的风格、图标、配色、字体是否统一；原始科学内容（对象数量、方向朝向、标签文字）是否完整保留。

这是一道好任务：输入与验收点都能从 `case.json` 客观读出，交付物既要求“好看统一”又能用确定指标核验；同时它直击科研绘图的真实痛点——同一素材在多张图里被画成不同图标、颜色、圆角、线宽，或重绘时把标签和数量弄丢。

## 好作品

技能包结构（均在 `/skills/weekly-skill/` 下）：

| 路径 | 职责 |
| --- | --- |
| `SKILL.md` | 入口说明：触发条件、七步工作流、命令示例、`--set` 覆盖、输出契约、失败恢复与人工复核、限制与异常处置 |
| `references/style-rules.md` | 9 角色调色板、WCAG 对比度阈值、给定色原样保留与派生角色微调、字体/线宽/圆角/画布令牌、文字要求解析与参考样式推断、令牌层合并、SVG 属性锁定约定、审计指标口径 |
| `references/workflow.md` | 命令与参数参考、清单结构、布局与连线规则、复用流程、`run --scene/--style-file/--mapping-file` 恢复流程、退出码 |
| `references/output-contract.md` | `result.json` 字段定义、契约解析（字段/文件清单）与别名/标量/空值补位、`verification` 结构、`status` 语义 |
| `scripts/series.py` | CLI：`inspect / style / adopt / map / render / verify / audit / svgscan / contract / result / run / demo / version` |
| `scripts/gs_style.py` | 样式令牌收集与分层合并（参考样式 < 基底 < case < `--set`）、`style_requirements` 自然语言解析（配色角色、字体、字号、线宽、圆角、图标尺寸、画布、方向、色位）、参考 SVG/PNG 样式推断、默认推导、对比度校验（给定色原样保留并告警，派生角色自动微调）、校验（schema `graphics-series.style/1`） |
| `scripts/gs_icons.py` | 32 个扁平图标（化学反应器、泵、光源、传感器、阀门、电极、加热、分子、电池，以及新增的烧杯、培养皿、齿轮、细胞、晶圆、用户、云、图表等）与 12 位几何指纹 |
| `scripts/gs_case.py` | 案例归一化（中英文字段别名、位置别名、多容器合并、输出文件名 `stem`、SVG-only 标签抽取与归一化坐标/方向推断、`layout` 字符串/对象形态与空图/位图源告警）、素材匹配（既有映射复用 → 显式 id → 显式素材名 `explicit_name` → 精确名 → 角色 → 包含 → 二元组相似度阈值 48 → 关键词 → 图标提示回退）、用量台账、契约解析与核对（必需字段列表（含 `name`/`field`/`key`/`字段` 描述符对象）/对象/分隔字符串/自然语言要求、字段通配与方括号路径、文件通配与 `{figure_id}` 占位、必需文件复制 `ensure_contract_files`） |
| `scripts/gs_scene.py` | 确定性 SVG 渲染器（flow/row/grid/free 布局、四方向、连线避让药丸标签、多行文本 `<tspan>` 保字、控制字符归一、网格按最小卡片 88×72 与最小间距 4 计算的画布容量自动收紧列/行，再按需收紧间距/卡片尺寸并告警）与漂移基线 |
| `scripts/gs_png.py` | PNG 后端：`pillow` → `external`（rsvg-convert/inkscape/magick）→ `native`（标准库 SDF 光栅器）级联与回退记录；自动扫描常见字体目录并按中文优先排序 |
| `scripts/gs_verify.py` | SVG 审计（调色板/字体/线宽/圆角/图标指纹/标签/数量，文本比对前归一换行/控制字符）、卫生扫描（含单/双引号 href/src 外链）、15 项 `verify` 检查；`result` 追加 `contract_fields`（契约列文件时再追加 `contract_files`） |
| `scripts/gs_result.py` | `result.json` 组装：图件与输出文件清单、复用令牌与规则（素材台账含 `available`）、不确定性、7 条限制说明、契约字段就地嵌套补写（别名/标量/语义目标/计数/空值，支持点路径、方括号下标与通配且避免自引用）与必需文件核对、契约复制产物与参考样式提示写入 `notes` |
| `assets/case_demo.json` | 自造虚构样例：8 件虚构素材、3 张虚构图稿（流程 / 电极 / 步骤）、虚构契约 |
| 仓库 `tests/test_graphics_series_skill.py` | 36 个 `unittest` 用例，覆盖包结构、样式数学与给定色保真、对比度、图标库、案例采纳（含 SVG-only 标签抽取与位置别名、拆分容器、归一化坐标与方向推断）、映射与数量冲突（含既有映射复用/显式素材名/图标回退/自动素材）、渲染确定性、PNG 后端与字体发现、篡改检测、漂移基线、契约（字段/文件/空值补位、嵌套/通配/占位、对象/描述符对象/字符串/自然语言要求解析、嵌套补写与防自引用、文件复制）、文字样式与参考 SVG 推断（含自然表述无冒号解析与样式对象/文字合并）、布局对象与空图告警、控制字符归一与网格自适应（含 5 行纵向布局不误重排）、图标别名扩展、`--scene/--style-file` 重跑、既有样式/映射自动发现、CLI 退出码、`run` 成功与失败路径、端到端演示 |

设计要点：

- **一份配置锁全局**：所有图共享同一 `style_config.json`；case 显式给出的颜色原样保留，对比度不足时记入 `contrast_warnings`（不擅自改动），仅默认推导/派生角色按 WCAG 自动微调并留痕（`adjustments`）；SVG 中以 `class` 与 `data-*` 属性标注对象组、图标组、色位与实例号，外部审计可按同一口径复核。
- **素材复用可追溯**：每件素材固定图标键、指纹与角色色位，映射表记录每图每对象的绑定依据与得分（含复用既有映射 `reuse` 与图标回退 `icon`/`icon+text`）；用量超过 `available` 会显式告警，未用素材标 `unused`，仍无法确认才进入 `unresolved`；case 无素材台账时由对象标签合成 `auto-*` 素材并提示核对。
- **科学内容不丢**：标签与说明作为可编辑 `<text>/<tspan>` 保留逐字原文；对象 `count` 展开为实例；连线引用未知对象或零长度时跳过并记录；校验对期望实例数与标签逐项比对。
- **可复核的对照**：`render --naive` 用同一渲染器注入典型漂移（混色、换字体、变线宽、变圆角、换图标变体并旋转），再用同一审计函数与统一流水线对比，证明指标能区分“统一”与“漂移”。
- **一键与可续作**：`run` 一步完成 adopt → style → map → render → verify → result（默认读 `/input/case.json`、写 `/app/output` 与 `/app/work`）；任一阶段异常仍写出 `status=failed` 的诚实 `result.json`（退出码 1）。case 引用已确认的样式/映射、传入 `--base-style`/`--base-mapping`，或输入目录直接放有 `style_config.json`/`asset_mapping.json` 时自动作为基底复用，case 显式令牌覆盖基底；需要人工修订时用 `run --scene FILE --style-file FILE --mapping-file FILE` 替换采纳/样式/映射结果后重跑。
- **文字与参考样式可解析**：`style_requirements` 允许整段自然语言或字符串列表，`parse_style_text` 按关键词窗口确定性解析配色角色、字体、三档字号、线宽、圆角、图标尺寸、画布、方向与色位，并覆盖常见自然写法（`字体统一使用 Arial`、`标题 24px`、`label 16`、`stroke 2.5px`、`radius 12px`、`图标 64px`、`palette slots primary,secondary,accent` 等）；样式对象与顶层文字要求同时存在时合并解析（仅并入字符串或以字符串为元素的样式文本列表，含对象元素的参考图列表不并入）；参考 SVG（或 Pillow 可用的 PNG/JPG）由参考文件或输入目录中的 `reference*` 文件推断配色、字体、字号、线宽与圆角，令牌按“参考 < 基底 < case 显式 < `--set`”分层合并，来源逐项记入 `sources`。
- **契约与交付硬化**：契约必需字段清单支持列表（含 `name`/`field`/`key`/`字段` 描述符对象，不把 `type`/`description` 等元信息当字段）/对象/逗号分号换行分隔字符串、`must_include`/`requirements`/`instructions` 等别名与自然语言要求、方括号路径与字段通配（`figures[0].id`、`figures[*].id`）；文件清单支持对象与 `{figure_id}` 占位/文件通配；缺失字段依次尝试别名、case 标量、语义目标与计数（如 `figure_count`→`summary.figures`）后就地补入嵌套结构（通配段写入各匹配项，越界下标等无法写入者列入 `unfilled`，点路径不补容器值以避免自引用）；契约给出的预览/导出路径若不在渲染输出中，会从已生成图件与样式 JSON 复制到位并在 `render_manifest.contract_copies`、`result.notes` 与 `output_files` 留痕；图稿可用 `stem` 指定输出文件名，契约中的 SVG 文件名也会匹配到图 id/stem。
- **确定性**：无时间戳、无随机数；相同输入重复渲染得到字节一致的 SVG（及同后端 PNG），整个技能纯标准库、离线可跑。

## 好效果

以下为自造样例 `assets/case_demo.json` 的实测结果（**自造样例，不代表官方评分**）：

```bash
SK=/skills/weekly-skill
python3 $SK/scripts/series.py demo --out /tmp/gs-demo --png auto
```

样例包含 3 张图、11 个对象定义（按数量展开为 13 个实例）、8 件素材（7 件使用、1 件未用：`asset-vial-unused`）、13 条对象标签与 7 条连线（其中 5 条带标签）。运行结果（PNG 后端 `pillow`，使用系统中文无衬线字体）：

| 指标 | 统一流水线 | 故意漂移基线 |
| --- | --- | --- |
| 校验状态 `verification.status` | `passed`（15 项 `verify` 检查 + `contract_fields`，共 16 项全部通过） | `failed`（`palette_locked`、`fonts_locked`、`strokes_locked`、`radii_locked`、`icons_consistent` 未通过） |
| `palette_adherence_pct` | 100.0 | 19.75 |
| `font_adherence_pct` | 100.0 | 0.0 |
| `stroke_adherence_pct` | 100.0 | 0.0 |
| `radius_adherence_pct` | 100.0 | 0.0 |
| `glyph_consistency_pct` | 100.0 | 0.0 |
| `label_preservation_pct` | 100.0 | 100.0 |
| `count_preservation_pct` | 100.0 | 100.0 |
| `consistency_index` | **100.0** | **3.95**（差值 96.05） |

统一版的观测样本量：13 个对象组、13 个图标组、162 个颜色属性、3 个字体属性、96 个线宽属性、18 个圆角属性；期望/命中实例 13/13、期望/命中标签 13/13、多余实例 0。漂移基线的色板、字体、线宽、圆角、图标全部偏离但对象与标签未丢，说明五项风格指标确实在测“风格统一”，而标签与数量指标在测“内容保留”，互不混淆。

素材复用结果（`asset_mapping.json` / `result.json` 的 `assets` 与 `reuse`）：

| 素材 | 图标键 | 指纹（前 12 位） | 色位 | 使用次数 | 用于图 |
| --- | --- | --- | --- | --- | --- |
| 反应器 `asset-reactor` | reactor | `b2985c68e039` | primary | 4 | fig1-flow、fig2-electrode、fig3-steps |
| 循环泵 `asset-pump` | pump | `059e7324c762` | secondary | 2 | fig1-flow、fig3-steps |
| 光源 `asset-lamp` | laser | `7da978177b2a` | accent | 2 | fig1-flow、fig3-steps |
| 传感器 `asset-sensor` | detector | `15dd59a253c3` | primary | 1 | fig1-flow |
| 阀门 `asset-valve` | valve | `f11d45b62b65` | secondary | 1 | fig2-electrode |
| 电极 `asset-electrode` | electrode | `f4eaa9e796c8` | accent | 2 | fig2-electrode |
| 加热模块 `asset-heater` | heat | `9abc53546e4e` | primary | 1 | fig2-electrode |
| 样品瓶 `asset-vial-unused` | vial | `fe2df8b85c76` | secondary | 0 | （未用，已标注） |

其中反应器素材在 3 张图中出现 4 次（流程图中 1 个反应器、电极图中 2 个反应池实例、步骤图中 1 步“装配反应器”），每次都沿用同一 `reactor` 图标指纹与 primary 色位；循环泵与光源也各在两张图中复用同一指纹与色位。`asset-vial-unused` 零使用，被如实列入 `unused_assets`。

其他实测结果：

- 样式对比度：样例给出的 `palette.secondary=#E08A2C` 原样保留（`style_config.adjustments` 为空）；它与 `#FFFFFF` 对比度为 2.68、与 `surface=#F2F6FA` 为 2.47（均低于 3.0），两条告警记入 `style_config.contrast_warnings` 并进入 `result.uncertainties`，由人工决定是否调整。
- `result.json` 状态为 `completed`，`contract.ok=true`（契约要求的 8 个字段全部命中），`summary` 为：图 3、SVG 3、PNG 3、对象 11（映射 11、未解析 0）、素材 8（使用 7、未用 1）、`consistency_index=100.0`，`output_files` 列出 10 个输出文件；`uncertainties` 共 3 条（1 条启发式采纳提示、2 条 `contrast warning`）；若环境无 Pillow 而回退原生光栅器，每张图另加 3 条 `png preview` 说明（实测 native 后端共 12 条）。
- 单元测试：`tests/test_graphics_series_skill.py` 共 36 个用例全部通过，覆盖包结构、样式（含给定色保真与基底叠加）、32 个图标（含扩展别名）、采纳（含 SVG-only 标签抽取、归一化坐标/方向推断、拆分容器与布局对象）、映射（含复用/显式素材名/图标回退/自动素材）、渲染确定性、PNG 后端与字体发现、校验与篡改、契约（字段/文件/空值补位、嵌套/通配/占位、对象/描述符对象/字符串/自然语言要求解析、嵌套补写与防自引用、文件复制）、文字样式与参考 SVG 推断（含给定色覆盖参考色、自然表述解析与样式对象/文字合并）、控制字符归一与网格自适应（含 5 行纵向布局不误重排）、`--scene/--style-file` 重跑、既有样式/映射自动发现、CLI `run` 成功与失败路径、端到端演示。
- 新增能力实测（自造样例，不代表官方评分）：文字要求“主色 #1F77B4、辅助色 #FF7F0E、强调色 #2CA02C、字体 Source Han Sans SC、标题/标签/图注字号 24/16/12、线宽 2.5px、圆角 12px、图标尺寸 64、画布 1200x640、方向从上到下、色位 primary,secondary,accent”可完整解析且 `sources` 指向原文路径；参考 SVG 推断出背景 `#FAFAFA`、面板 `#FFFFFF`、文字 `#1A1A1A`、边框 `#D0D7DE`、主色 `#2A6FBB`、辅色 `#D9822B`、字体 DejaVu Sans、线宽 3、圆角 16、画布 1000x600，case 显式主色 `#123456` 覆盖参考主色且其余参考令牌保留；契约 `previews/{figure_id}.png`、`previews/fig1-flow.svg`、`export/style_config.json` 等目标均由渲染产物复制到位，`contract.files_missing` 为空且 `contract_files` 检查通过；自然表述“字体统一使用 Arial，标题 24px，标签 16，注释 12px，stroke 2.5px，radius 12px，图标 64px，palette slots primary,secondary,accent”解析后与样式对象合并；结构化契约中的对象/分隔字符串/`requirements` 文本、`figures[*].id` 等字段通配，以及 `figures[0].id` 缺失时的就地补写均通过；含换行/控制字符的标签与标题归一后保持 100% 标签保留；`cols=8` 的 8 对象网格在 960×540 画布上自动收紧并写入布局告警；`required_fields` 使用 `name`/`field`/`key`/`字段` 描述符对象时只抽取字段名（不生成 `type`/`description` 等伪字段），5 对象纵向布局在 960×540 画布上保持单列并写入间距收紧告警，含对象元素的参考图列表不并入样式原始数据。
- 说明：以上结果来自本机以自造样例运行 `demo`；平台隐藏用例的 `case_id`、素材、图稿与契约均不同，会走同一流水线按实际输入生成，**自造样例，不代表官方评分**。
