# 输出契约与 result.json（output-contract）

`result.json` 写到 `--out` 目录（平台上即 `/app/output/result.json`），由 `gs_result.build_result` 生成、`write_result` 落盘，同时写出 `style_config.json` 与 `asset_mapping.json`（与 `result.json` 内嵌副本一致）。不含时间戳与随机数。

## 1. 顶层字段（schema `graphics-series.result/1`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema` | string | 固定 `graphics-series.result/1` |
| `case_id` | string | 取自 scene / style / mapping 的 `case_id` |
| `status` | string | `completed`（全部校验通过且契约字段齐全）或 `partial`（有失败检查或契约缺字段） |
| `figures` | list | 每图一条：`{id, title, caption, svg, png, png_backend, objects, edges, assets_used}`；`objects` 为去重后的对象条目 `{id, label, asset, icon, palette_slot, count}`（`count` 归一化 1–12；`asset`/`icon`/`palette_slot` 来自映射，未解析时可为 null）；`assets_used` 为对象字典：`{<asset_id>: {asset, icon, glyph, palette_slot, occurrences}}`，记录该图实际使用的素材、图标指纹、色位与出现次数（未映射对象键为 `_unmapped`） |
| `figure_files` | list | 所有 SVG 相对路径，如 `["figures/fig1-flow.svg", ...]`（按 scene 图序） |
| `preview_files` | list | 所有 PNG 相对路径；某图 PNG 渲染失败时该图缺项并在 `verification.warnings` 与 `uncertainties` 记录 |
| `assets` | list | 素材复用台账（同 `reuse.assets`）：`{id, name, type, icon, glyph, palette_slot, used_total, used_by_figures, unused}`；`glyph` 为 12 位十六进制规范图标指纹，`palette_slot` 为固定角色色位，`unused=true` 表示台账中未被任何对象使用 |
| `style_config` | object | 完整样式配置（同 `style_config.json`，schema `graphics-series.style/1`），见 `style-rules.md` |
| `style_config_path` | string | 固定 `style_config.json` |
| `asset_mapping` | object | 完整素材映射（同 `asset_mapping.json`，schema `graphics-series.assets/1`）：`threshold`、`assets`（含 `available`/`source` 等台账字段）、`mappings`（每条 `{figure, object, label, asset, icon, palette_slot, score, reason, count, ...}`）、`unresolved`、`warnings`、`summary` |
| `asset_mapping_path` | string | 固定 `asset_mapping.json` |
| `reuse` | object | `{style_schema, style_tokens, assets, unused_assets, apply_rules}`：`style_tokens` 抽取可复用的 `palette/palette_slots/font/stroke/icon/canvas/rules`；`unused_assets` 为未用素材 id 列表；`apply_rules` 为四条复用规则（新图逐字沿用令牌、复用素材 id/icon/glyph、保留 `gs-object`/`gs-icon` 分组与 `data-*` 属性、改动后重跑 render 与 verify） |
| `verification` | object | 校验报告（schema `graphics-series.verify/1`，见下） |
| `uncertainties` | list | `{item, detail}` 列表，见第 4 节 |
| `limits` | list | 5 条英文限制说明，见第 5 节 |
| `notes` | list | 中文/英文运行说明：渲染数量与校验状态、契约字段与缺失项、启发式采纳提示等 |
| `summary` | object | `{figures, svg_files, png_files, objects, mapped, unresolved, assets_total, assets_used, assets_unused, verification_status, consistency_index, png_backends}` |
| `contract` | object/null | `{found, path, required, missing, ok}`；case 无契约时为 `found=false`（或整块为 null 的情况仅当未传 `--case`） |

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
  "counts": {"objects": 13, "icons": 13, "color_attributes": 146, "font_attributes": 3,
             "stroke_width_attributes": 78, "radius_attributes": 18,
             "expected_instances": 13, "matched_instances": 13, "expected_labels": 13, "matched_labels": 13,
             "extra_instances": 0},
  "figures": [{"figure": "fig1-flow", "svg": "figures/fig1-flow.svg", "png": "figures/fig1-flow.png", "png_backend": "pillow", "stem": "fig1-flow"}],
  "warnings": [],
  "unresolved": []
}
```

- `checks` 元素为 `{id, ok, detail}`；`failed` 是 `ok=false` 的 `id` 列表；`status` 为 `passed` 当且仅当 `failed` 为空。`add_check` 对同名 `id` 覆盖更新，因此 `contract_fields` 会追加在末尾。
- `figures` 每项含实际找到的 svg/png 相对路径与 `png_backend`（渲染后端：`pillow`/`external`/`native`）。
- `warnings` 合并渲染清单的告警与 SVG 解析问题；`unresolved` 来自 `asset_mapping.unresolved`。

## 3. 契约解析（`gs_case.parse_contract`）

1. **定位契约块**：在 case 顶层键中按规范化键名（忽略大小写、空格、下划线、连字符）查找以下任一别名：`output_contract`、`output_requirements`、`result_contract`、`contract`、`deliverables`、`输出契约`、`输出要求`、`交付要求`、`结果契约`。未找到时 `found=false`、`required=[]`，`notes` 记录“未找到契约，按默认字段集输出”。
2. **抽取必需字段清单**：
   - 若契约对象中出现必需清单键（`required_fields`、`required`、`必须字段`、`必需字段`、`result_fields`）且值为列表：逐项取字符串；元素为对象时取 `name`/`field`/`key`/`字段`/`名称`。此时不再把同层其他键当字段名。
   - 否则若存在包裹键（`result`、`result_json`、`output`、`outputs`、`fields`、`properties`、`contract`、`result_schema`、`schema_fields`、`output_fields`、`契约`、`字段`、`deliverables`）：递归进入包裹值（不把包裹键本身当字段名）。
   - 其余情况：把同层每个“看起来像字段名”的键（非 `_` 开头、非元信息键 `description/desc/note/notes/type/types/schema/version/format/formats/example/examples/filename/path/comment/说明/备注/格式/文件名/是否必需/title/name/kind/hint/hints/purpose`）收入清单。
   - 字符串列表里的元素若为字段名样式（长度≤60，仅字母数字、`_`、`.`、`-` 或非 ASCII 字符）也直接收入；支持点路径（如 `reuse.style_tokens`）。
3. **字段校验（`gs_case.check_contract`）**：对每个必需名用 `_has_path(result, name)` 检查顶层键或点路径是否存在（值为 `null`/空列表也算“存在”）。返回 `{parsed, required: <数量>, present, missing}`。

`check_contract` 的 `required` 是**数量**（int），而 `parse_contract` 的 `required` 是字段名列表；`build_result` 使用后者并据此写 `result.contract` 与 `contract_fields` 检查。

## 4. 字段补位与 `status`

- 契约缺失字段先尝试别名补位：`style`→`style_config`、`style_rules`→`style_config`、`mapping`→`asset_mapping`、`previews`→`preview_files`（`assets` 本身已在结果中）。补位后重新检查。
- 若仍有缺失：`contract.ok=false`，追加检查 `contract_fields`（`ok=false`，`detail='missing: a, b'`），`verification.status='failed'`、`failed` 含 `contract_fields`，`result.status='partial'`；对应项也进入 `uncertainties`（`item='failed check'`）。`result` 命令此时退出码 1（`--allow-partial` 时仍写文件并返回 0）。
- 契约齐全且所有渲染检查通过：`status='completed'`，`notes` 记录字段清单与 `missing: none`。
- 未传 `--case`：`contract` 为 `null`，不追加 `contract_fields`，其余与正常一致。

## 5. `uncertainties` 来源

| `item` | 触发条件 |
| --- | --- |
| `case adoption` | `adopt_report.heuristic=true`（case 结构靠启发式识别，提示核对标签）；或 `adopt_report.warnings` 每条（如数量被钳制、字段缺失） |
| `contrast adjustment` | `style.adjustments` 每条（case 给定颜色对比度不足被自动微调） |
| `unresolved object` | `mapping.unresolved` 每个对象（未匹配到任何素材） |
| `asset mapping` | `mapping.warnings` 每条（如素材用量超过可用数量） |
| `edge skipped` | 渲染清单中 `edge_skips`（未知对象 id、零长度连线） |
| `png preview` | `png_notes` 含 `native` 或 `fallback` 的条目（如非 ASCII 字形以方框占位、后端回退）；或 `png_error` |
| `layout` | 渲染清单 `warnings`（如文本块溢出卡片高度） |
| `output contract` | 契约解析告警 |
| `failed check` | `verification.checks` 中每个 `ok=false` 的检查 |

同一 `{item, detail}` 组合去重保序。

## 6. `limits` 五条（逐字写入 `result.json`）

1. `SVG is the authoritative editable deliverable; PNG is a preview rendered from the same ops tree.`
2. `The native stdlib PNG rasterizer embeds a 5x7 ASCII bitmap font: non-ASCII glyphs become boxes unless Pillow or an external converter is available.`
3. `Asset matching is deterministic and heuristic (explicit id, exact name, role, containment, bigram similarity, keyword cues) with threshold 48; unmatched objects stay unresolved instead of being guessed.`
4. `Canvas defaults to 960x540; figures with many objects or very long labels may trigger overflow warnings but are still rendered.`
5. `SVG text is never rasterized: labels stay live text nodes, wrapped with tspans that preserve every character.`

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
| 不确定性与限制 | `uncertainties`、`limits`、`notes` |

若平台契约使用其他命名，优先在 `output_contract` 中显式写出字段名；命中上述别名或默认真实字段即可自动补齐，否则会在 `missing` 中如实报告，便于人工在 `result.json` 顶层补一个同义字段后重跑 `contract --case … --result …` 复核。
