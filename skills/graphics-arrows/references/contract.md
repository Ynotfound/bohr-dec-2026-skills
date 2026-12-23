# 契约、字段与命令行

## 1. 输入 `case.json`（宽容解析）

脚本先定位同时含节点与关系键的子对象（自动下钻 `case/input/task/data/payload/material/materials/figure/diagram/content`，最多 3 层），再按下列候选键取值（去空白后首个非空值）：

| 概念 | 候选键 |
| --- | --- |
| 节点清单 | `nodes, node_list, nodes_list, 节点, 节点清单`（列表：字符串或含 `id/node_id/key/name/编号` 与 `label/text/title/显示文字/标签/文字` 的对象；字典：`id -> 标签` 或 `id -> {label: ...}`） |
| 关系清单 | `relations, relation_list, relations_list, expected_relations, correct_relations, corrected_relations, edges_expected, edges, 关系, 关系清单, 连线清单` |
| 原图观测连线 | `observed_edges, observed, current_edges, image_edges, observed_relations, 图中连线, 现有连线, 原图连线` |
| 目标版面 | `target_layout, target, layout, target_layout_spec, 版面, 目标版面`（或 `orientation/target_orientation/target_format/版面方向`） |
| 标题/案例号 | `title/name/caption`、`case_id/id` |
| 输出契约 | `output_contract/contract` |

关系对象键：源 `source/src/from/start/tail/起点/源/上游`；目标 `target/tgt/to/dst/end/head/终点/目标/下游`；方向 `direction/dir/arrow/箭头/方向/arrow_direction/kind`（缺省 `forward`）；标注 `label/text/作用/含义/meaning/relation/name/title`；编号 `id/relation_id/编号`。

观测连线对象键：源/目标同上；箭头位置 `arrow/arrow_at/arrowhead/direction/dir/箭头/方向/arrow_end`（缺省 `target`）；可选的 `ref/relation_id/id` 用于把连错对象的线与清单关系对齐。

版面对象键：方向 `orientation/direction/mode/版面/版式/目标版面`（`landscape/横版/横向/wide`、`portrait/竖版/纵向/tall`、`square/方形`）；尺寸 `width/canvas_width/宽/宽度`、`height/canvas_height/高/高度`（仅给宽高时按大小自动判定横竖版）。

原图连线单独存放时用 `--observed <path>` 传入，支持任意层级包含 `observed_edges/observed/current_edges/image_edges/edges` 的 JSON。

## 2. `plan` 产物

| 文件 | 内容 |
| --- | --- |
| `layout.json` | 规范化版面：`orientation, flows, canvas, title, margin, title_band, lane_reserve, canvas_expanded, scaled_to_target, nodes[]（含虚拟路点 dummy）, layers, waypoints, edges[]（points 折线、marker_start/end、dir、label）, reversed_for_cycles, audit_summary` |
| `diagram.svg` | 可直接查看的文本参考图：节点框、折行文字、带箭头的折线（marker-start/end 对应双向）、带白底的连线标注 |
| `prompt.txt` | 给生图模型的中文重绘指令：目标版面与尺寸、节点与位置百分比、逐条连线与箭头方向/标注、相对原图必须修正的问题、排版要求与禁止事项 |
| `report.txt` | 审计结论、版面指标对照（朴素单列直连布局 vs 分层走线）、复核结果 |
| `result.json` | 符合平台约定、含 `case_id` 的结果元数据 |

## 3. `result.json` 字段

- `case_id`：原样保留输入案例号。
- `status`：`completed` 或如实说明的状态。
- `summary`：节点数、关系数、观测连线条数、修复数、问题码计数、版面方向与画布。
- `corrected_relations`：按关系清单顺序给出 `relation_id/source/target/direction/label`（即修正后的权威连线表）。
- `arrow_fixes`：每条 finding 的 `code/fix/message/expected/observed/relation_id/candidate` 等，即修改说明。
- `layout`：方向、流向、画布、每个真实节点的 `x/y/w/h`、是否扩画布/缩放。
- `readability`：`node_overlaps, out_of_bounds, min_box_gap, edge_node_hits, edge_crossings, marker_mismatch, orientation_ok` 等复核指标。
- `comparison_with_naive`：同一输入下朴素布局与分层布局的指标对照。
- `artifacts`：实际生成的文件（图片文件名请用真实路径补入）。
- `uncertainties`：缺观测、人工核对项、扩画布/缩放说明等。
- `verification`：`{"ok": bool, "issues": [...]}`。
- `contract_required_fields` / `contract_missing_fields`：输入 `output_contract` 声明的必填字段中，本工具尚未自动生成的字段名。平台案例如有额外必填字段（如修改后的图片路径、修改说明字段），必须按 `output_contract` 增补并二次核对后再交付。

## 4. 命令行与退出码

```sh
python3 -B scripts/relgraph.py inspect <case.json> [--observed obs.json]
python3 -B scripts/relgraph.py audit <case.json> [--observed obs.json] [--out audit.json]
python3 -B scripts/relgraph.py plan <case.json> <outdir> [--observed obs.json] [--result /app/output/result.json] [--quiet]
python3 -B scripts/relgraph.py verify <layout.json> <case.json> [--observed obs.json] [--json]
python3 -B scripts/relgraph.py demo <new-outdir>
```

退出码：`0` 成功/复核通过；`1` `verify` 未通过；`2` 输入无法读取或缺少节点；`3` `plan` 已写出物料但复核未通过（见 `report.txt` 的 issues）。`demo` 使用随附虚构样例 `assets/sample_case.json` 与 `assets/sample_observed.json`，需传入不存在的输出目录。

## 5. 复核判据（`verify_layout`）

1. 真实节点集合与输入一致、数量一致、标签未改动（顺序可变）。
2. 关系条数一致，每条 `relation_id` 恰好一条边，`source/target/dir/label` 完全一致。
3. 目标方向、给定宽高与输出一致。
4. `node_overlaps = 0`、`out_of_bounds = 0`、`edge_node_hits = 0`、`marker_mismatch = 0`、`orientation_ok = true`。

## 6. 限制

- 布局为分层网格，不追求最小交叉数；极稠密多对多关系可能仍有少量交叉（会在指标中如实报告）。
- 无法读取图片像素内容；原图连线必须由执行 Agent 目视转录或由输入直接给出。
- 不调用生图模型本身；`prompt.txt` 与 `diagram.svg` 是给模型与人工的交付物。
- 字体度量按字符宽度估算（CJK 双宽），不等同于真实排版引擎的像素宽度。
