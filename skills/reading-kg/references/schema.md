# claims.json 字段与守卫参考

配合 `scripts/kg.py` 与 `scripts/kgbuild.py` 使用；字段名区分大小写，拼写须精确。

## 顶层结构

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `topic` | string | 图谱主题（一句话） |
| `entity_types` | list[str] | 允许的实体类型；节点 `type` 不属于其中会被拒绝（`unknown_entity_type`） |
| `relation_types` | list[str] | 允许的关系类型；边类型不属于其中会被拒绝（`unknown_relation_type`） |
| `nodes` | list | 节点提及声明（见下） |
| `merges` | list | 合并 / 不合并 / 待定判定 |
| `relations` | list | 关系边声明 |
| `not_established` | list | 原文未建立或明确否认的关系 |
| `conflicts` | list | 原文自相矛盾或跨来源不一致的陈述声明（见下）；原样保留不裁决 |
| `queries` | list | 查询规格（至少 3 个） |

## nodes[]：节点提及

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `key` | 是 | 声明内唯一标识（如 `n_vxgel`）；合并与关系都用它引用 |
| `name` | 是 | 实体名称，优先用原文写法 |
| `type` | 是 | 属于 `entity_types` |
| `source_id` | 是 | 论文来源（语料中的 `source_id`，如 `S1`、`S2`；段落索引条目按 `source_id`、DOI、文件名/词干或角色键 `primary`/`secondary`、`paper1`/`paper2` 归属到来源） |
| `paragraph_id` | 是 | 语料索引中的 JATS 段落编号（如 `S1-p04`），**不是** PDF 页码 |
| `quote` | 是 | 该段原文的连续短片段，交由绑定器校验 |
| `preferred` | 否 | 合并后优先展示的名称 |
| `aliases` | 否 | 其他写法列表（如 `["VX"]`）；仅当别名能在所引论文段落原文找到时并入节点 `aliases`，否则列入节点 `dropped_aliases` 并在 `report.md` 提示 |
| `notes` | 否 | 备注 |

同一实体的每次出现写一条节点提及。拒绝原因：`invalid_node_entry`、`missing_key`、`duplicate_key`、`missing_name`、`unknown_entity_type`、`evidence_unverified`。

字段名兼容（规范字段存在时以规范字段为准）：`src`/`paper_id`/`paper` → `source_id`，`para_id`/`paragraph`/`pid` → `paragraph_id`，`evidence_quote`/`text`/`excerpt` → `quote`，`entity`/`label`/`surface` → `name`，`entity_type`/`node_type` → `type`。

## merges[]：合并判定

| 字段 | 说明 |
| --- | --- |
| `id` | 判定编号（如 `M1`） |
| `members` | 成员 `key` 列表（至少 2 个已接受节点） |
| `decision` | `merge` / `keep_separate` / `ambiguous`，其他值 → `unknown_decision` |
| `basis_kind` | 仅 `merge` 需要：`definition_in_text`、`cross_reference`、`metadata_identifier`、`same_paper_context` |
| `basis` | 合并依据文字说明（必填，否则 `missing_basis`） |
| `qualified` | 可选布尔；未置真的合格合并进入 `pending_merges` |
| `source_id` / `paragraph_id` / `quote` | 支持合并的原文证据（`merge` 必填并绑定） |
| `notes` | 备注 |

守卫顺序与拒绝原因（写入 `refused_merges`）：

1. `invalid_merge_entry`、`unknown_decision`、`unknown_member`（成员未通过节点校验）、`too_few_members`。
2. `type_mismatch`：成员实体类型不一致。
3. `merge_basis_not_evidence`：`basis_kind` 不在白名单（例如 `name_similarity`）。
4. `missing_basis`：缺少依据文字。
5. `metadata_identifier_not_shared`：按共享 DOI 合并但成员论文并不共享同一 DOI。
6. `evidence_unverified` / `merge_evidence_mismatch`：证据引文绑定失败，或引文没有提及任何成员名称。
7. `conflicts_with_keep_separate`：成员对已被某条 `keep_separate` 锁死。
8. 合格但未 `qualified` 的合并、以及 `decision: ambiguous`，进入 `pending_merges`（不合并）。
9. `keep_separate` 写入 `non_merges`，文字依据放在 `reason`；若带 `source_id`/`paragraph_id`/`quote` 则绑定为 `non_merges[].evidence` 并记 `evidence_status`，未验证时原引文移到 `claimed_quote` 且不进入 `evidence` 索引。

自动判定（构建器生成，无需手写）：

- `AUTO-N###-##`：同论文、同类型、同指称（名称/别名规范化一致）的节点自动归并。
- `AUTO-ACR-*`：同一缩略语在不同论文展开为不同名称（缩略语冲突）→ 自动列为不合并对象。
- 合并后的节点沿用最小成员序号对应的 `N###` 编号；成员、依据、证据保留在 `graph.json.merges`。

## relations[]：关系边

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 关系声明编号（如 `r1`） |
| `type` | 是 | 属于 `relation_types`（大小写不敏感，输出统一大写） |
| `source` / `target` | 是 | 节点 `key`（或合并后的 `N###`） |
| `source_id` / `paragraph_id` / `quote` | 是 | 关系被陈述处的来源与原文短引文 |
| `attribution` | 否 | 仅 `author`（默认）或 `other`（原文明示为他人工作） |
| `condition` | 否 | 工况/条件文字（温度、浓度、电解液等） |
| `condition_evidence` | 否 | 对象 `{source_id, paragraph_id, quote}`，条件文字的证据；`verify` 会重绑，未验证时原引文移到 `claimed_quote`、`quote` 清空，所在边标 `condition_evidence_unverified` 且该证据不进入 `evidence` 索引 |
| `direction_check` | 否 | 布尔或短说明，表示已核对主谓方向 |
| `notes` | 否 | 备注 |

拒绝原因（写入 `rejected`）：`invalid_relation_entry`、`duplicate_key`、`unknown_relation_type`、`dangling_ref`（端点不存在）、`self_loop_after_merge`（合并后成自环）、`unsupported_attribution`（如 `inferred`、`cooccurrence`）、`evidence_unverified`。提示性措辞（suggest、indicate 等）只给 warning，不拒绝。

## not_established[]：未建立的关系

字段：`id`、`a`、`b`（端点 `key` 或编号）、`source_id`、`paragraph_id`、`quote`（说明“未做/未知”的原文）、`reason`（缺省为 `relation not established by the cited text`）。若 `quote` 在所指段落中定位不到，构建结果标记 `evidence_status: unverified` 与 `flags: [evidence_unverified]`，原引文移到 `claimed_quote`、`quote` 清空且不进入 `evidence` 索引，同时保留 `diagnostics` 与 `suggested_source`/`suggested_paragraph`/`suggested_quote`/`fuzzy_suggestion` 供回原文修正。`keep_separate` 不合并证据与边 `condition_evidence` 采用同一处置（见上文）。

## conflicts[]：源冲突声明（原样保留）

用于原文自相矛盾、或转述他人结果与本文结果不一致等需要“明确保留不裁决”的场景；不合并、不改写数值，逐条记录陈述并绑定引文。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 否 | 冲突编号（缺省 `CF1`…） |
| `kind` | 否 | 冲突类别（缺省 `source_conflict`，如 `source_internal_conflict`、`reported_result_conflict`） |
| `topic` | 否 | 冲突主题（一句话） |
| `a` / `b` | 否 | 涉及节点：`key` 或唯一节点名称；解析到节点写 `N###`，否则保留原文并标 `subject_ref_unresolved` / `object_ref_unresolved` |
| `reason` | 否 | 冲突说明（别名 `description`/`basis`/`why`）；缺省为 `conflicting statements kept unreconciled` |
| `statements` | 是 | 陈述列表，每条 `{source_id, paragraph_id, quote}`（也接受 `evidence` 单对象或列表；引文字段别名同上） |
| `notes` | 否 | 备注 |

输出写入 `graph.json.source_conflicts` 与 `result.json.source_conflicts`（同时并入 `conflicts` 记录，`decision: kept_unresolved`）：

- 每条 `statements[]` 含 `index`、`source_id`、`paragraph_id`、`quote`、`char_start`、`char_end`、`match`、`status`；已验证引文进入 `evidence` 索引（`kind: source_conflict`），未验证时原引文移到 `claimed_quote`、`quote` 清空并排除证据索引，同时置 `statement_unverified` 标志。
- `scope`：已验证陈述全属同一篇 → `same_source`；跨两篇 → `cross_source`；没有已验证陈述 → `unknown`。`sources` 列出已验证陈述来源。
- `conflicts` 查询的 `result.source_conflicts` 返回全部源冲突，`evidence` 收录已验证陈述引文（去重、不含 `claimed_quote`）；`verify` 重绑这些陈述并计入 `checks.rebind_evidence.source_conflict_evidence`，篡改记为 `source_conflict_quote_unverified`。

## queries[]：查询规格

字段：`id`、`ask`（自然语言问题）、`type`、`params`。

| `type` | `params` | 用途 |
| --- | --- | --- |
| `neighbors` | `node`（或 `name`）、`direction`（`out`/`in`/`both`）、`relation_types` 可选、`source_id` 可选 | 某实体的全部邻边（含方向、证据、条件） |
| `search` | `text` 或 `terms`、`types`（`node`/`edge` 子集）、`match`（`all`/`any`） | 关键词检索节点与边 |
| `cross_paper` | `name` 或 `node` | 同名/同缩略语对象在两篇论文的分布、`distinct_works`、`cross_paper` |
| `undetermined` | 无 | 汇总 `not_established`、待定合并、跨论文候选 |
| `evidence` | `edge` 或 `node`（也可 `kind`） | 某条边/节点的完整证据链与条件证据（`condition_evidence` 已验证时纳入 `evidence`） |
| `node` | `node` 或 `name`、`type` 可选、`source_id` 可选 | 节点详情 |
| `path` | `from`、`to`、`max_hops`、`relation_types`、`directed` | 两实体间路径 |
| `conflicts` | 无 | 不合并、源冲突与缩略语冲突汇总；`result.source_conflicts` 列出源冲突；`evidence` 附带各条不合并证据、缩略语展开引文与源冲突已验证陈述引文（按来源/段落/引文去重；未验证的 `claimed_quote` 不列入） |
| `sources` | 无 | 来源论文与统计 |

结果状态 `status`：`answered`（有结果）、`no_result`（合法但为空）、`ambiguous_ref`（引用匹配到多个对象，附候选）、`error`（未知类型或执行失败，`notes` 说明原因）。查询必须**实际执行**：`build` 调用 `kgquery.run_queries` 计算并写入 `queries.json`，`verify` 会重算比对。

## 输出文件（`kg.py build --out DIR`）

| 文件 | 内容 |
| --- | --- |
| `graph.json` | 完整图谱：`sources`、`paragraphs`、`nodes`、`edges`、`merges`、`non_merges`、`refused_merges`、`pending_merges`、`acronym_conflicts`、`cross_paper_candidates`、`not_established`、`source_conflicts`、`rejected`、`queries`、`stats`、`limitations`、`uncertainty`、`update` 等 |
| `queries.json` | `{"schema": "reading-kg-queries/1", "queries": [...]}`；每条含 `id`、`ask`、`type`、`params`、`status`、`result`、`evidence`、`undetermined`、`notes` |
| `nodes.csv` | 列：`id,name,type,aliases,sources,mention_count,degree,first_source,first_paragraph,flags` |
| `edges.csv` | 列：`id,type,subject,object,subject_name,object_name,source_id,paragraph_id,quote,char_start,char_end,match,attribution,strength,condition,flags,claim_ids` |
| `report.md` | 人读报告：来源、计数、节点、边、已应用合并、不合并/冲突、源冲突（kept unresolved）、被拒合并、待定合并、跨论文候选、开放问题、被拒声明、各类型查询、限制 |
