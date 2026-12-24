# 输出契约与 result.json（output-contract）

`result.json` 写到 `--out` 目录（平台上即 `/app/output/result.json`），由 `gs_result.build_result` 生成、`write_result` 落盘，同时写出 `style_config.json` 与 `asset_mapping.json`（与 `result.json` 内嵌副本一致）。不含时间戳与随机数。

## 1. 顶层字段（schema `graphics-series.result/1`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema` | string | 固定 `graphics-series.result/1` |
| `case_id` | string | 取自 scene / style / mapping 的 `case_id` |
| `status` | string | `completed`（全部校验通过，契约必填字段全部有值或已按规则补位/置 `null`，且契约列出的必需文件齐全）或 `partial`（有失败检查，或契约必需文件缺失） |
| `figures` | list | 每图一条：`{id, title, caption, layout, direction, svg, png, png_backend, svg_file, png_file, objects, edges, assets_used}`（`svg_file`/`png_file` 与 `svg`/`png` 相同）；`objects` 为去重后的对象条目 `{id, label, asset, icon, palette_slot, count}`（`count` 归一化 1–12；`asset`/`icon`/`palette_slot` 来自映射，未解析时可为 null）；`assets_used` 为对象字典：`{<asset_id>: {asset, icon, glyph, palette_slot, occurrences}}`，记录该图实际使用的素材、图标指纹、色位与出现次数（未映射对象键为 `_unmapped`） |
| `figure_files` | list | 所有 SVG 相对路径，如 `["figures/fig1-flow.svg", ...]`（按 scene 图序） |
| `preview_files` | list | 所有 PNG 相对路径；某图 PNG 渲染失败时该图缺项并在 `verification.warnings` 与 `uncertainties` 记录 |
| `output_files` | list | 结果声明的输出文件相对路径（`figure_files` + `preview_files` + `style_config.json` + `asset_mapping.json` + `render_manifest.json` + `result.json`，排序去重），用于契约必需文件核对 |
| `assets` | list | 素材复用台账（同 `reuse.assets`）：`{id, name, type, icon, glyph, palette_slot, used_total, available, used_by_figures, unused}`；`glyph` 为 12 位十六进制规范图标指纹，`palette_slot` 为固定角色色位，`unused=true` 表示台账中未被任何对象使用 |
| `style_config` | object | 完整样式配置（同 `style_config.json`，schema `graphics-series.style/1`），见 `style-rules.md` |
| `style_config_path` | string | 固定 `style_config.json` |
| `asset_mapping` | object | 完整素材映射（同 `asset_mapping.json`，schema `graphics-series.assets/1`）：`threshold`、`assets`（含 `available`/`source` 等台账字段）、`mappings`（每条 `{figure, object, label, asset, icon, palette_slot, score, reason, count, ...}`）、`unresolved`、`warnings`、`summary` |
| `asset_mapping_path` | string | 固定 `asset_mapping.json` |
| `reuse` | object | `{style_schema, style_tokens, assets, unused_assets, apply_rules, asset_index, object_bindings}`：`style_tokens` 抽取可复用的 `palette/palette_slots/font/stroke/icon/canvas/rules`；`unused_assets` 为未用素材 id 列表；`asset_index` 为 `{asset_id: {icon, glyph, palette_slot}}` 速查表；`object_bindings` 为每图每对象的绑定摘要 `{figure, object, label, asset, icon, palette_slot, method}`；`apply_rules` 为四条复用规则（新图逐字沿用令牌、复用素材 id/icon/glyph、保留 `gs-object`/`gs-icon` 分组与 `data-*` 属性、改动后重跑 render 与 verify） |
| `verification` | object | 校验报告（schema `graphics-series.verify/1`，见下） |
| `metrics` | object | 与 `verification.metrics` 相同的顶层副本（一致性指标） |
| `checks` | list | 与 `verification.checks` 相同的顶层副本（含 `contract_fields` / `contract_files`） |
| `uncertainties` | list | `{item, detail}` 列表，见第 4 节 |
| `limits` | list | 7 条英文限制说明，见第 6 节 |
| `notes` | list | 中文/英文运行说明：渲染数量与校验状态、契约字段与补位/缺失项、基底样式或既有映射复用提示、启发式采纳提示等 |
| `summary` | object | `{figures, svg_files, png_files, objects, mapped, unresolved, assets_total, assets_used, assets_unused, verification_status, consistency_index, png_backends}` |
| `contract` | object/null | `{found, path, required, missing, unfilled, filled, ok}`，契约列出必需文件时另含 `{files_required, files_present, files_missing}`；`missing` 为补位后仍不存在的字段（正常为空），`unfilled` 为写为 `null` 的必填字段，`filled = len(required) - len(unfilled)`；case 无契约时为 `found=false`（未传 `--case` 时为 `null`） |

## 2. `verification` 结构

```json
{
  "schema": "graphics-series.verify/1",
  "status": "passed",
  "mode": "unified",
  "checks": [{"id": "manifest_present", "ok": true, "detail": "render_manifest.json"}],
  "failed": [],
  "metrics": {
    "palette_adherence_pct": 100.0, "font_adherence_pct": 100.0, "stroke_adherence_pct": 100.0,
    "radius_adherence_pct": 100.0, "glyph_consistency_pct": 100.0,
    "label_preservation_pct": 100.0, "count_preservation_pct": 100.0, "consistency_index": 100.0
  },
  "counts": {"objects": 13, "icons": 13, "color_attributes": 162, "font_attributes": 3,
             "stroke_width_attributes": 96, "radius_attributes": 18,
             "expected_instances": 13, "matched_instances": 13, "expected_labels": 13, "matched_labels": 13,
             "extra_instances": 0},
  "figures": [{"figure": "fig1-flow", "svg": "figures/fig1-flow.svg", "png": "figures/fig1-flow.png", "png_backend": "pillow", "stem": "fig1-flow"}],
  "warnings": [],
  "unresolved": []
}
```

- `checks` 元素为 `{id, ok, detail}`；`failed` 是 `ok=false` 的 `id` 列表；`status` 为 `passed` 当且仅当 `failed` 为空。`add_check` 对同名 `id` 覆盖更新。`verify` 本身产出 15 项（`--no-png` 时 14 项）；`result`/`run` 组装时在末尾追加 `contract_fields`（空值补位仍算通过，`detail` 注明 null-filled），契约 `files` 非空时再追加 `contract_files`。渲染文本先做归一（换行/制表符与 XML 非法控制字符转空格），`titles_present` 与 `labels_preserved` 用同一归一函数比较期望值与渲染值；`svg_hygiene` 扫描单引号或双引号形式的 `href/src` 外链、脚本、事件属性、`<image>`、实体声明与 `file://`。
- `figures` 每项含实际找到的 svg/png 相对路径与 `png_backend`（渲染后端：`pillow`/`external`/`native`）。
- `warnings` 合并渲染清单的告警与 SVG 解析问题；`unresolved` 来自 `asset_mapping.unresolved`。

## 3. 契约解析（`gs_case.parse_contract`）

1. **定位契约块**：在 case 顶层键中按规范化键名（忽略大小写、空格、下划线、连字符）查找以下任一别名：`output_contract`、`output_requirements`、`result_contract`、`contract`、`deliverables`、`输出契约`、`输出要求`、`交付要求`、`结果契约`。未找到时 `found=false`、`required=[]`，`notes` 记录“未找到契约，按默认字段集输出”。
2. **抽取必需字段清单与文件清单**（`parse_contract` 用 `add`/`add_file`/`add_required_value`/`add_files_value`/`walk_spec` 遍历）：
   - 文件清单键（规范化后匹配 `required_files`、`required_outputs`、`required_artifacts`、`required_deliverables`、`output_files`、`files`、`artifacts`、`file_list`、`deliverable_files`、`输出文件`、`必需文件`、`交付文件`、`文件清单`）：值可为字符串（按逗号/分号/中文逗号/换行拆分）、列表或对象（对象取 `path/file/name/文件/路径/名称`，也识别以 `.svg/.png/.json` 等结尾的键名）；看起来像文件路径（不含空格，含 `/`、路径分隔符或 `.svg/.png/.json/.pdf/.md/.csv/.txt/.tif/.tiff/.jpg/.jpeg/.eps` 后缀）的项收入 `files`，非路径短串按字段名处理；这些键不会再被当作必需字段名。
   - 必需清单键（`required_fields`、`required`、`must_include`、`mustinclude`、`requirements`、`requirement`、`expected_fields`、`field_list`、`result_fields`、`必须字段`、`必需字段`、`必须包含`、`包含字段`）：值可为列表、对象或以逗号/分号/换行分隔的字符串。列表逐项取字符串；元素为对象时按描述符取 `name`/`field`/`key`/`field_name`/`字段`/`字段名`/`名称` 的值作为字段名（字段名须为短标识符且不能是 `string`/`array`/`object` 等类型词，`type`/`description`/`required`/`items` 等元信息键不当作字段名；嵌套 `items`/`properties` 不展开为顶层字段；若对象是“字段→说明”映射而非描述符则取各字段键名）；对象值把每个键名收入字段（长描述文本再经 `_scan_prose_fields` 扫描点路径与别名）。字段名保留方括号下标与通配（`figures[0].id`、`figures[*].objects[*].id`、`figures[].id`）。出现必需清单键时不再把同层其他键当字段名。
   - 自然语言要求键（`instructions`、`instruction`、`guidance`、`criteria`、`rubric`、`checklist`、`expectations`、`expectation`、`constraints`、`要求`、`约束`）：扫描文本中根植于已知结果字段（`case_id/style_config/figures/figure_files/preview_files/output_files/assets/asset_mapping/verification/summary/contract` 等）的点路径，以及 `case id`、`style config`、`asset mapping`、`figure files`、`preview files`、`output files`、`warnings/uncertainties` 等英文别名；若契约块本身是纯文本或只靠文本抽出字段，`contract.warnings` 记录 `output contract is plain text; ...` 提示人工复核。
   - 包裹键（`result`、`result_json`、`resultjson`、`output`、`outputs`、`fields`、`properties`、`contract`、`result_schema`、`schema_fields`、`output_fields`、`契约`、`字段`、`deliverables`）：递归进入包裹值（不把包裹键本身当字段名；包裹层里的文件清单与自然语言要求同样处理）；若已出现必需清单键，只扫描剩余点路径键后返回。
   - 其余情况：把同层每个“看起来像字段名”的键收入清单。字段名判定拒绝含空白字符的键；允许字母数字、`_`、`.`、`-`、方括号与 `*`/`?` 通配；排除 `_` 开头与元信息键（`description/desc/note/notes/type/types/schema/version/format/formats/example/examples/filename/path/comment/说明/备注/格式/文件名/是否必需/title/name/kind/hint/hints/purpose`、目录/编码/大小/格式/可选字段/权重等配置键）；像文件路径的键名（如 `result.json`、`figures/*.svg`）归入 `files`。
   - 字符串列表里的元素若为字段名样式（长度≤80，仅字母数字、`_`、`.`、`-`、`[]*?` 或非 ASCII 字符）收入 `required`；看起来像文件路径的字符串则收入 `files`；支持点路径（如 `reuse.style_tokens`）。
   - 另外收集 `case_scalars`：case 顶层的字符串/数字/布尔标量（`str(v)` 长度≤300），供字段补位时按规范化键名匹配。
3. **字段与文件校验（`gs_case.check_contract`）**：对每个必需名用 `_has_path(result, name)` 检查是否存在——先查字面顶层点路径键，再支持顶层键、点路径、方括号下标（`figures[0].id`）、`[]` 宽松列表查找与通配段（`*`/`?`/`**` 匹配任意字典值或列表项，如 `figures[*].id`、`figures[*].objects[*].id`），字典键按原名/规范化名/通配依次匹配，列表按下标或宽松向下查找（值为 `null`/空列表也算“存在”）。必需文件先经 `expand_contract_files` 把 `<...>`/`{...}` 占位替换为各图 id（如 `previews/{figure_id}.png` 展开为 3 条），再用 `_file_known` 在 `result.json`、`figure_files`、`preview_files`、`output_files`、`style_config_path`/`asset_mapping_path`/`manifest_path` 以及 `--outdir`/`outdir` 目录遍历结果中做相对路径/后缀匹配（忽略大小写与开头的 `./`、`/`，如契约写 `/app/output/figures/a.svg` 可匹配 `figures/a.svg`）；含 `*`/`?` 的路径按 `fnmatch` 通配匹配（如 `figures/*.svg`）。返回 `{parsed, required: <字段数量>, present, missing, files_required: <文件数量>, files_present, files_missing}`。

`check_contract` 的 `required` 是**数量**（int），而 `parse_contract` 的 `required` 是字段名列表；`build_result` 使用后者并据此写 `result.contract` 与 `contract_fields` 检查。

## 4. 字段补位与 `status`

`build_result` 对契约要求的每个字段名按以下顺序补位（已存在于 `result` 的字段直接命中）：

1. **别名补位**：从 `gs_result._ALIASES` 取值（含点路径时按就地嵌套写入，见第 5 条），如 `style`/`style_rules`/`style_guide`/`theme`/`样式配置` → `style_config`，`mapping`/`asset_map`/`素材映射` → `asset_mapping`，`previews`/`png_files`/`预览图` → `preview_files`，`svg_files`/`图稿文件` → `figure_files`，`deliverables`/`outputs`/`output_files` → `output_files`，`verify`/`verification_report` → `verification`，`reuse_rules` → `reuse`，`case_no`/`caseId` → `case_id`，`limitations` → `limits`，`note`/`说明` → `notes`，`summary`/`摘要` 等。
2. **case 标量补位**：`parse_contract` 收集的 `case_scalars` 中存在同名（规范化键名）条目时取其值，如契约要求 `title` 而 case 顶层有 `title`。
3. **语义目标补位**：`_smart_target` 按字段名中的关键词映射到已有字段（仅用于非嵌套顶层字段名；点路径/方括号字段不会写入容器值，避免自引用或循环引用），如含 `overview/summary/摘要` → `summary`，`style/风格/palette` → `style_config`，`mapping/映射` → `asset_mapping`，`preview/png` → `preview_files`，`figurefile/svgfile` → `figure_files`，`outputfile/files/交付文件` → `output_files`（`output_manifest` 也走别名 → `output_files`），`limit` → `limits`，`asset/素材` → `assets`，`reuse/复用` → `reuse`；优先于泛化的 `figure` → `figures`。
4. **计数补位**：字段名含 `count/num/total/数量/总数/个数` 时由 `_count_value` 从 `summary` 取值（如 `figure_count`→`summary.figures`、`svg_count`/`png_count`/`object_count`/`asset_count`/`unresolved_count`/`mapped_count`）。
5. **嵌套补写与空值补位**：`gs_result._set_field` 按点/方括号路径逐段创建或写入嵌套字典/列表（如 `style_config.palette.primary`、`figures[0].id`）；通配段（`*`/`?`/`**`）遍历列表项或字典值，把值写入每个匹配容器；点路径的别名/标量/计数补位值若为 dict/list（容器）会被拒绝并列入 `contract.unfilled`，且禁止把容器自身对象写为自身成员。仍无值写 `null`（嵌套路径写为末端 `null`），并把字段名加入 `contract.unfilled`；同时向 `uncertainties` 追加 `{item: 'output contract', detail: "required field 'x' has no mapped value; emitted as null for manual completion"}`，`notes` 记录 `null-filled`。无法写入的路径（越界下标、非容器中间节点等）同样列入 `contract.unfilled`。

补位后重新用 `check_contract` 检查：字段全部存在即 `contract_fields` 检查通过（`detail` 注明 `null-filled for manual completion: ...`），成功写入的空值补位**不会**导致 `status=partial`（越界下标等未能写入的字段仍留在 `missing`，`contract_fields` 失败并使 `status=partial`），但提醒人工在 `result.json` 补全或改名为真实字段。`contract` 结构为 `{found, path, required, missing, unfilled, filled, ok}`（`filled = len(required) - len(unfilled)`）。

契约列出必需文件时（`files` 非空），再追加 `contract_files` 检查：先按 `result.figures` 展开 `{figure_id}` 等占位，再用 `result.output_files`、`figure_files`、`preview_files`、契约复制产物（`manifest.contract_copies`）与输出目录实际文件做相对路径/后缀/`fnmatch` 通配匹配，命中项写入 `contract.files_present`，未命中写入 `contract.files_missing`；有缺失时该项 `ok=false`、`contract.ok=false`、`verification.status='failed'`、`result.status='partial'`，`result` 命令退出码 1（`--allow-partial` 时仍写文件并返回 0）。

**契约文件复制（`gs_case.ensure_contract_files`）**：渲染后（`run`）以及 `result` 命令开始时，对每个展开后的契约文件路径（跳过 `figures/*` 这类通配路径与含 `..` 的越界路径）：若目标不存在，则按以下顺序找来源并复制：① 扩展名为 `.svg`/`.png` 时按文件名（含去连字符/下划线规范化相等、basename 相等、仅一张图时的唯一回退）匹配渲染清单条目；② `.json` 目标文件名（basename）为 `style_config.json`/`asset_mapping.json`/`render_manifest.json`/`result.json` 且输出目录同名文件存在时直接复制；③ 其他文件名不复制。复制记录 `{target, from, bytes}` 写入 `render_manifest.contract_copies`，目标路径追加进 `result.output_files` 并在 `result.notes` 说明。`run` 在复制前已把 `style_config.json`/`asset_mapping.json` 写入输出目录，故 `export/style_config.json` 之类的导出路径可被复制。契约中出现的 SVG 文件名还会经 `_apply_contract_stems` 按名称匹配或按顺序回填为图对象的 `stem`（输出文件改名）。

契约字段与必需文件都齐全且所有渲染检查通过：`status='completed'`，`notes` 记录字段清单与 `missing: none`。`contract.missing` 表示补位后仍不存在的字段名（正常为空）。未传 `--case`：`contract` 为 `null`，不追加 `contract_fields`/`contract_files`，其余与正常一致。`run` 在异常中止时写出的失败结果中 `status='failed'`，`verification.failed=['run_exception']`，契约字段仍按别名/case 标量/`null` 规则补齐后放入顶层。

## 5. `uncertainties` 来源

| `item` | 触发条件 |
| --- | --- |
| `case adoption` | `adopt_report.heuristic=true`（case 结构靠启发式识别，提示核对标签）；或 `adopt_report.warnings` 每条（如数量被钳制、字段缺失、SVG-only 标签抽取、素材自动合成） |
| `contrast adjustment` | `style.adjustments` 每条（默认推导/派生角色对比度不足被自动微调） |
| `contrast warning` | `style.contrast_warnings` 每条（case/覆盖/参考/文字显式给出的颜色对比度不足但原样保留，格式为 `token: reason`） |
| `reference style` | `style.reference.warnings` 每条（参考样式推断告警，如参考文件不可解析或无可用颜色） |
| `unresolved object` | `mapping.unresolved` 每个对象（未匹配到任何素材） |
| `asset mapping` | `mapping.warnings` 每条（如素材用量超过可用数量） |
| `edge skipped` | 渲染清单中 `edge_skips`（未知对象 id、零长度连线） |
| `png preview` | `png_notes` 含 `native` 或 `fallback` 的条目（如非 ASCII 字形以方框占位、后端回退）；或 `png_error` |
| `layout` | 渲染清单 `warnings`（如文本块溢出卡片高度、网格列数/行数按画布容量收紧、间距收紧、卡片缩放到低于标称尺寸、内容仍超界提示） |
| `output contract` | 契约解析告警（`contract.warnings`），以及每个空值补位字段（`contract.unfilled`，提示该必填字段写为 `null` 需人工补全） |
| `failed check` | `verification.checks` 中每个 `ok=false` 的检查 |
| `run failure` | `run` 中止时生成的失败结果（`detail` 为异常消息） |

同一 `{item, detail}` 组合去重保序。

## 6. `limits` 七条（逐字写入 `result.json`）

1. `SVG is the authoritative editable deliverable; PNG is a preview rendered from the same ops tree.`
2. `The native stdlib PNG rasterizer embeds a 5x7 ASCII bitmap font: non-ASCII glyphs become boxes unless Pillow or an external converter is available.`
3. `Asset matching is deterministic and heuristic (explicit id, exact name, role, containment, bigram similarity, keyword cues) with threshold 48; unmatched objects stay unresolved instead of being guessed.`
4. `Canvas defaults to 960x540; figures with many objects or very long labels may trigger overflow warnings but are still rendered.`
5. `SVG text is never rasterized: labels stay live text nodes, wrapped with tspans that preserve every character.`
6. `Explicitly provided palette colors are kept verbatim; low-contrast given colors are reported as contrast_warnings instead of being altered.`
7. `Reference styles are inferred deterministically from SVG files or prose style rules; raster references are sampled to 64px and need Pillow, so review inferred values before reuse.`

## 7. 常见契约与对应字段

| 契约要求 | 满足位置 |
| --- | --- |
| 案例标识 | `case_id` |
| 交付图件列表 / 可编辑 SVG | `figures[].svg`、`figure_files`（`figures/*.svg`，文本为 `<text>/<tspan>`，对象、图标、连线可编辑） |
| PNG 预览 | `preview_files`（`figures/*.png`）与 `figures[].png_backend` |
| 可复用样式配置 | `style_config` 与 `style_config.json`；摘要 `reuse.style_tokens` |
| 可复用素材映射 | `asset_mapping` 与 `asset_mapping.json`；台账 `assets`、`reuse.assets`、`reuse.unused_assets` |
| 风格统一与内容保留的验证 | `verification`（`checks`、`metrics`、`counts`、`status`） |
| 整体状态 | `status`（`completed`/`partial`）与 `summary` |
| 必需输出文件清单 | `output_files` 与磁盘实际文件（`figures/*.svg`、`figures/*.png`、`style_config.json`、`asset_mapping.json`、`render_manifest.json`、`result.json`），由 `contract_files` 检查与 `contract.files_present`/`files_missing` 报告 |
| 不确定性与限制 | `uncertainties`、`limits`、`notes` |

若平台契约使用其他命名，优先在 `output_contract` 中显式写出字段名；命中上述别名、case 顶层标量或默认真实字段即可自动补齐，无法映射的字段会写为 `null` 并在 `contract.unfilled`、`uncertainties` 与 `notes` 中如实标注，便于人工在 `result.json` 顶层补全后重跑 `contract --case … --result … --outdir /app/output` 复核；必需文件缺失则明确判为失败（`status=partial`）。
