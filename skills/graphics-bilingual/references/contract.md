# 契约 · 输入别名、计划格式与 result.json

## 1. 输入 case.json 的别名映射

`gb_plan.py` 先读顶层对象，并向下查找一层 `case / input / task / spec / request` 子对象。未知字段忽略，缺失字段给默认值并写入 `warnings`。

| 规范字段 | 接受的键（不区分大小写，中英混排） |
|---|---|
| 案例编号 | `case_id`, `caseId`, `id`, `案例编号` |
| 目标语言 | `output_language`, `target_language`, `language_version`, `language`, `lang`, `语言版本`, `目标语言`, `输出语言`, `语言`（值可为 `zh/cn/中文`、`en/English/英文`、`bilingual/zh_en/中英双语/双语/both`；也可是含 `target/order` 的对象） |
| 双语顺序 | `order`, `label_order`, `bilingual_order`, `语言顺序`, `排列顺序`（`zh_first`/`en_first`/`en-zh`/`英上中下` 等） |
| 画布 | `canvas`, `image_size`, `figure_size`, `canvas_size`, `尺寸`, `画布`（对象 `width/height`、列表 `[w,h]` 或字符串 `1200x800`）；也接受顶层 `image_width/image_height` |
| 字体 | `fonts`, `font`, `字体`（对象 `zh/en` 或字符串）；默认 zh=`Noto Sans CJK SC`，en=`Arial` |
| 排版参数 | `style`, `layout`, `排版`：`line_height`(1.25)、`min_ratio`(0.65)、`hard_min_ratio`(0.55)、`width_scale`(1.0)、`en_scale`(1.0)、`gap_ratio`(0.25)、`pad`(4) |
| 标签列表 | `labels`, `targets`, `text_labels`, `annotations`, `items`, `label_corrections`, `labels_to_fix`, `replacements`, `目标标签`, `标签`（列表，或 `{id: 内容}` 映射） |
| 标签 id | `id`, `label_id`, `name`, `tag`, `编号`；缺省 `L1..Ln` |
| 原文字 | `original_text`, `original`, `old_text`, `current_text`, `wrong_text`, `ocr_text`, `原文字`, `原文`, `误写`, `旧文字`, `text` |
| 给定替换文字 | 对象：`required`, `required_text`, `correct_text`, `new_text`, `replace_with`, `替换文字`, `准确文字`, `正确文字`, `target_text`, `text_fix`（可为 `{zh, en}` 或字符串）；分语言：`zh_text/text_zh/chinese/中文/zh/cn` 与 `en_text/text_en/english/英文/en/eng`；另一组对象：`required_texts`, `texts`, `translation`, `translations`, `中英对照` |
| 标签框 | `box`, `bbox`, `rect`, `region`, `text_box`, `position`, `text_region`, `位置`, `区域`, `文字区域`；支持 `{x,y,w,h}`、`{x,y,width,height}`、`{left,top,right,bottom}`、`{x1,y1,x2,y2}`、`[x,y,w,h]`；当所有值在 0–1 且画布已知时按归一化坐标换算像素 |
| 引线端点 | `anchor`, `anchor_point`, `arrow_tip`, `leader_end`, `pointer`, `leader_to`, `指向点`, `箭头指向`（`{x,y}` 或 `[x,y]`，同样支持 0–1 换算） |
| 字号/行数/对齐 | `base_font_size`, `font_size`, `font_px`, `size`, `字号`；`max_lines`, `max_line_count`, `行数`；`align`, `alignment`, `对齐` |
| 中英对照表 | `glossary`, `translations`, `terminology`, `term_pairs`, `中英对照`（`{zh,en}` 列表、`[zh,en]` 列表或 `{zh: en}` 映射）；仅在标签给定文字与词条完全相等时用于补齐缺失的另一半语言，绝不做部分匹配翻译 |
| 障碍/保护区 | `obstacles`, `keep_clear`, `do_not_cover`, `protected_regions`, `forbidden_regions`, `图形保护区`, `保护区域`（带 `box/bbox/rect/位置` 的对象列表或映射） |

缺省与告警：未给目标语言时沿用原文字语言并记 `language_not_specified_assumed_original`；未给画布时按所有框的并集外扩 25% 推断并记 `canvas_inferred`；未给替换文字时沿用原文字并记 `no_replacement_text_assumed_unchanged`；带旋转的标签记 `rotated_label_manual_check`（脚本不做旋转排版）。

## 2. 规范计划 plan.json（schema `gb-plan/1`）

```json
{
  "schema": "gb-plan/1", "case_id": "...", "challenge_id": "challenge-f2630d48",
  "language": "zh|en|bilingual", "order": "zh_first|en_first",
  "canvas": {"width": 1200, "height": 800, "unit": "px"},
  "fonts": {"zh": "...", "en": "..."}, "style": {"...": 0},
  "labels": [{
    "id": "L1", "original_text": "...", "required": {"zh": "...", "en": "..."},
    "text": "第一行\n第二行", "lines": ["第一行", "第二行"],
    "line_groups": [{"lang": "zh", "font_size": 26, "lines": ["..."], "n_lines": 1, "max_line_px": 420.5}],
    "font_family": {"zh": "...", "en": "..."},
    "base_font_size": 26, "font_size": 22, "size_ratio": 0.846,
    "original_box": {"x": 0, "y": 0, "w": 0, "h": 0}, "box": {"x": 0, "y": 0, "w": 0, "h": 0},
    "shift": {"dx": 0, "dy": 0}, "align": "center", "anchor": {"x": 0, "y": 0}, "anchor_dir": "below",
    "max_lines": 3, "total_lines": 2, "text_height_px": 60.0, "max_line_px": 310.0,
    "actions": ["wrap", "shrink", "expand", "move"], "warnings": ["..."]
  }],
  "obstacles": [{"id": "O1", "box": {"x": 0, "y": 0, "w": 0, "h": 0}}],
  "anchors": [{"x": 0, "y": 0}],
  "violations": [{"id": "L1", "code": "..."}],
  "summary": {"labels": 5, "kept": 0, "wrapped": 2, "shrunk": 1, "moved": 0, "below_min_ratio": 0, "violations": 0, "min_size_ratio": 0.727},
  "text_warnings": [{"id": "L1", "code": "..."}],
  "naive": {"labels": 5, "overflow_w": 4, "overflow_h": 4, "problem_labels": 5, "unreadable": 1, "max_overflow_ratio": 1.55},
  "warnings": ["..."]
}
```

`actions` 含义：`keep`（原框原字号单行/正常）、`wrap`（发生换行）、`shrink`（字号低于原字号）、`expand`（放宽/放高文本框）、`move`（平移文本框）；可同时出现。

## 3. 回读报告 render_report.json

```json
{"labels": [{"id": "L1", "observed_text": "实际显示的全部文字（换行用 \n）", "observed_box": {"x": 0, "y": 0, "w": 0, "h": 0}}]}
```

- 也接受 `label_readback/readback/items/observed_labels` 键、纯列表、或 `{id: 文字}` 映射；文字键可用 `observed_text/text/rendered_text/readback/observed/ocr_text/actual_text`，行列表用 `observed_lines/lines`；缺 `id` 时按顺序对应计划标签。
- `observed_box` 可选。给出时会检查：不越出计划框（容差 6px）、在画布内、不覆盖障碍、不覆盖任何 anchor、标签间不重叠。回读文字必须是真实观察结果，不得“按预期修正”。

## 4. verify.json（schema `gb-verify/1`）

```json
{"ok": true, "checked": 5, "passed": 5, "failures": [],
 "per_label": [{"id": "L1", "ok": true, "checks": {"present": true, "text": true}, "issues": []}]}
```

CLI：`verify` 通过退出 0，存在失败退出 2；`failure.check` 取值：`present`、`text`、`fits_box`、`in_canvas`、`covers_obstacle`、`covers_anchor`、`label_overlap`。

## 5. result.json 契约

`result` 子命令按以下顺序组装：
1. 基础字段：`schema`（`gb-result/1`）、`case_id`（原样）、`challenge_id`、`status`、`status_reason`、`language_version`、`order`、`labels`、`label_checks`、`checks`（`text_accuracy`、`language_compliance`、`layout`、`graphics_preserved`）、`artifacts`、`naive_baseline`、`plan_summary`、`text_warnings`、`uncertainties`、`limitations`、`skill`。
2. 状态：`blocked`（无计划）；`partial`（无 verify、verify 未通过、无产物、或产物只有文本预览 `layout_preview`/`vector_preview`、或仅有 `--extra` 补充）；`completed`（verify 通过且至少一个真实图像产物存在于 `--output-dir`）。仅当产物文件实际存在才计入 `artifacts`，否则记入 `uncertainties`（`missing_artifact:<路径>`）。
3. 契约字段复制：从 `output_contract`（或 `outputContract` / `contract`）的 `required_fields / fields / required / keys / field_list / required_keys` 列表，或该对象去除元信息键后的全部键，或顶层 `required_fields / output_fields` 读取字段名（字符串或含 `name/key/field` 的对象）。默认字段缺失时按别名填入：

   | 契约字段名（小写） | 映射到 |
   |---|---|
   | `labels`, `label_results`, `text_corrections`, `corrections`, `labels_checked` | `labels` |
   | `images`, `output_images`, `updated_images`, `output_files`, `files`, `artifacts` | `artifacts` |
   | `verification`, `label_check`, `label_check_result`, `check_result` | `label_checks` |
   | `checks` | `checks` |
   | `language`, `output_language`, `language_version` | `language_version` |
   | `notes`, `uncertainties` | `uncertainties` |
   | `status` / `summary` | `status` / `plan_summary` |

   仍缺失的字段置 `null` 并把 `contract_field_unfilled:<字段>` 写入 uncertainties，由执行 Agent 按 `task.md` 手填。`--extra extra.json` 的对象做顶层深合并，但不允许覆盖 `case_id`；若 `--extra` 为这些字段提供了非 null 值，对应的 `contract_field_unfilled:<字段>` 会从 uncertainties 中移除。
4. 没有 `output_contract` 时写出上述超集字段，并在 uncertainties 注明 `contract_fields_not_declared_used_superset`。

## 6. CLI 行为与退出码

- 文件不存在 / JSON 非法 / case 中找不到标签 → stderr 输出 `error: ...`，退出 1；verify 未通过退出 2；其余成功退出 0（stdout 为 JSON 摘要，UTF-8 无 BOM，`\n` 换行）。
- 所有输出确定性：同输入逐字节相同（字典顺序固定、无时间戳、无随机数）。
