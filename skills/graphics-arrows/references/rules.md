# 核对与排版规则

本文件是 `scripts/arrowlib.py` 与 `scripts/routing.py` 的规则依据。关系清单（authoritative relations）是唯一权威；原图观测（observed edges）只描述现状。

## 1. 方向语义

| 关系 `dir` | 含义 | 图上画法 | marker_start | marker_end |
| --- | --- | --- | --- | --- |
| `forward` | 源 → 目标 | 仅在目标端一个箭头 | 否 | 是 |
| `both` | 双向 | 两端各一个箭头 | 是 | 是 |
| `none` | 无向/无箭头关联 | 无箭头连线 | 否 | 否 |

输入词归一化（大小写不敏感、子串匹配）：

- `forward`：`forward, ->, →, 正向, 单向, s2t, source_to_target, fwd, right, down`
- `reverse`：`reverse, <-, ←, 反向, 逆向, t2s, target_to_source, rev, back, left, up`；解析时交换源与目标并视为 `forward`
- `both`：`both, <->, ↔, 双向, bidirectional, two_way, two-way, mutual`
- `none`：`none, --, —, 无, undirected, 无向, plain, line, no_arrow`

原图观测 `arrow` 取值：`target`（箭头在终点，语义 from→to）、`source`（箭头在起点，语义 to→from）、`both`、`none`。兼容词：`forward/end/->/→/终点`→`target`；`source/start/back/<-/←/反向/起点`→`source`。

## 2. 端点匹配与别名

- 端点先按节点 `id` 精确匹配，再按 `label`（去首尾空格、合并空白、小写）匹配；匹配成功后统一使用节点 id。
- 关系两端无序配对后与观测连线配对：`{src,tgt}` 相同即同一对象对。每个期望关系最多匹配一条观测连线，按观测顺序先到先得。
- 端点无法解析为已有节点 → `unreadable_edge`；`src == tgt` → `self_loop`（清单不含自环，建议删除）。

## 3. 错误码与修复动作

| code | 触发条件 | 修复 `fix` | 提示词写法 |
| --- | --- | --- | --- |
| `reversed_arrow` | 对象对正确，但观测语义方向与清单相反 | `reverse_direction` | 翻转箭头，按 `draw_from → draw_to` 画 |
| `missing_arrowhead` | 期望单向却无箭头；期望双向只画了一端/无箭头 | `add_arrowhead_at_target` / `add_arrowhead_both_ends` | 补箭头或补双向 |
| `extra_arrowhead` | 期望单向却画成双向 | `keep_only_target_arrowhead` | 去掉多余箭头 |
| `unexpected_arrowhead` | 期望无向却画了箭头 | `remove_arrowhead` | 去掉箭头 |
| `wrong_target` | 观测对象对不在清单中 | `rewire_endpoint`（有唯一候选）或 `manual_check` | 改接候选关系，或人工核对/删除 |
| `missing_relation` | 清单关系未被任何观测连线匹配 | `add_edge` | 补画完整连线 |
| `self_loop` / `unreadable_edge` | 自环 / 端点不可解析 | `remove_edge` / `manual_check` | 分别标注删除或人工核对 |

`wrong_target` 的候选来源：观测连线自带 `ref` 字段等于某条未匹配关系 id；否则在未匹配关系中找与观测任一端点共享节点的关系，唯一时才给出 `rewire_endpoint` 与候选。候选仅作提示，最终仍以清单为准：无论原图如何，重绘目标是清单本身，`corrected_relations` 永远等于清单。

## 4. 常见边界

- **缺观测**：未提供 `observed_edges` 时审计为空（`ok: true`），结果里注明"仅依据关系清单，需人工确认"。
- **重复观测连线**：同一对象对只匹配一次，多余的那条进入 `unmatched_observed`（`wrong_target` 不在其中时不会出现）。
- **多关系同对象对**（如 A→B 与 B→A 并存）：按输入顺序匹配；后一条视为独立关系，需在核对时人工确认。
- **循环关系**：分层前用 DFS 去掉回边（记录在 `reversed_for_cycles`），被去掉的回边按"回指边走外侧通道"绘制，不丢关系。
- **孤立节点**：放在最后一层，按输入顺序参与均分，不删除。
- **多行/长标签**：按显示宽度（CJK 记 2、其他记 1）每 14 单位折行，框宽 96–280 px，高度随行数增加。
- **清单引用不存在的节点**：`inspect/audit/plan` 以退出码 2 打印"关系引用了不存在的节点"，不生成臆造结果。

## 5. 版面与走线规则

1. **阅读轴**：`portrait` 从上到下（层沿 y），`landscape` 从左到右（层沿 x），`square` 同竖版规则但默认 1200x1200。
2. **分层**：最长路径分层（`rank[v] = max(rank[u]+1)`）；`both`/`none` 关系双向加边参与分层；同层内用 3 轮重心法排序、输入顺序破平局，保证确定性。
3. **长边**：跨越超过一层的前向关系在每个中间层插入 14x14 虚拟路点（`~w{ri}_{layer}`），不渲染、不计入节点和指标。
4. **走廊走线**：相邻层连线从源层出口侧（竖版底边/横版右边）出发，经两层之间自由的走廊折向目标层入口侧（竖版顶边/横版左边）；端口按数量在线边均分，偏移上限 18 px。
5. **回指/同层边**：走外侧预留通道（竖版右侧、横版底部），预留宽度 `50 + 14 × 条数`；连线的出入口与水平/垂直段都落在层间走廊或画布外通道内，不穿过任何节点框。
6. **画布**：默认 1600x900 / 900x1600；超出时先扩画布，若明确给定宽高则整体等比缩放（记录 `scaled_to_target`）并保持非重叠。
7. **复核指标**（`verify_layout` 与 `measure_layout`）：节点框重叠数、越界节点数、连线穿过非端点节点框的条数、不同对象对连线的交叉点数、节点最小间距、箭头标记与 `dir` 一致性、横竖版方向、节点集合与标签、关系集合与方向、目标宽高。全部为 0/一致才 `PASS`。
