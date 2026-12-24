# 工作流：从 `/input/case.json` 到 `/app/output/result.json`

本文档给出执行 Agent 的完整操作顺序、命令与失败处置。假定 skill 安装于 `/skills/weekly-skill`，只读；所有命令加 `-B` 避免生成缓存。

## 0. 目录与约定

| 位置 | 用途 |
| --- | --- |
| `/input/case.json` | 题面输入与 `output_contract` |
| `/input/...` | 语料文件（`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json` 或题面等价命名；可能另有 `secondary-publisher.xml` 一类原样 XML 副本，仅用于核对段落文本） |
| `/app/work` | `claims.json`、备份、试验输出 |
| `/app/output` | `graph.json`、`queries.json`、`nodes.csv`、`edges.csv`、`report.md`、`result.json` |
| `/tmp/...` | 一次性试验目录（如 `/tmp/reading-kg-demo`） |
| `/skills/weekly-skill` | `scripts/kg.py` 及各模块、`references/`、`assets/` |

工具链：`kgcorpus.py`（语料/哈希/缩略语）→ `kgbind.py`（引文绑定）→ `kgbuild.py`（守卫式构图与导出）→ `kgquery.py`（查询执行）→ `kgverify.py`（自检与 `result.json`）→ `kgbaseline.py`（朴素对照，仅自测）。

## 1. 读输入，先跑 inspect

```sh
python -B /skills/weekly-skill/scripts/kg.py inspect --corpus /input
```

- 省略 `--corpus` 时若 `/input` 存在会自动采用；`bind`/`build` 省略 `--claims` 时采用已存在的 `/app/work/claims.json`；`build`/`verify`/`emit` 的 `--out` 默认 `/app/output`。默认路径不存在时给出可读错误（退出码 2），仍建议显式写出路径。
- 清单、`material.json` 或 case 根级给出 DOI/title/authors 时，只补给 primary（第一篇）来源并记入 warning；paper 文件自带的标题/DOI/作者优先并补齐清单缺失字段，绝不把第一篇元数据复制到第二篇。
- 若语料在子目录或由 `case.json` 引用其它文件，可先 `inspect --corpus /input/case.json` 或指向具体目录；`build` 时加 `--case /input/case.json` 让 `load_corpus` 同时加载 case 引用的材料。
- 当 `material.json` 的段落索引按角色键分组或引用（如 `primary`/`secondary`、`paper1`/`paper2`）或直接列文件名时，`kgcorpus` 会按 `source_id`、DOI、manifest 的 `role`、文件名/词干解析到对应来源；若 `warnings` 出现来源归属不明，按 `inspect` 输出的 `sources`/`paragraph_ids` 在 `uncertainty` 中说明。
- 核对输出里的 `sources`（`source_id`、`role`、`doi`、`title`、`authors`、`hash_match`、`paragraph_ids`）、`stats`、`acronym_definitions`、`acronym_conflicts`、`warnings`。
- `hash_match: false` 或 warnings 提示哈希/文件不一致时，在 `uncertainty` 中如实记录，不要假装材料完整。
- 记下两篇论文各自真实的 `source_id` 与全部 `paragraph_id`；之后写的每一条 `paragraph_id` 都必须来自这里。
- `inspect` 的 `files.auxiliary` 列出未计入来源的原样副本（如 `secondary-publisher.xml`）：它们不算第三篇论文、不新增段落、不产生跨篇证据；`matched_paragraphs` 与 `text_mismatch_count` 给出与段落索引的核对结果，有差异时以索引文本为准并写入 `uncertainty`。

## 2. 起草 `/app/work/claims.json`

按 `references/schema.md`。建议顺序：

1. 先列 `entity_types` 与 `relation_types`（只放你确实需要的）。
2. 通读两篇论文，把每个实体**每次出现**写成一条 `nodes` 记录（`key`、`name`、`type`、`source_id`、`paragraph_id`、`quote`）。同一实体跨段出现多次就写多条；只有原文确实给出定义、交叉引用或同文同指称时才写 `merges`。
3. 把原文明确陈述的关系写成 `relations`（含条件与 `condition_evidence`、`direction_check`）。只靠同段出现或常识推断的关系不写，或改写成 `not_established`。
4. 对原文说“未比较/尚不清楚/未报告”的内容写 `not_established`；原文自相矛盾、或转述他人结果与本文结果不一致时写 `conflicts`（每条陈述带 `source_id`/`paragraph_id`/`quote`，保留双方引文与 `decision: kept_unresolved`，不裁决）。
5. 设计至少 3 个 `queries`，覆盖不同形状：例如一个 `neighbors`（跨论文共享方法/材料）、一个 `cross_paper`（检验同名/同缩略语是否跨论文，允许返回 `ambiguous_ref`）、一个 `search`、一个 `undetermined`、一个 `evidence`。
6. 先写小份、跑通全链路（bind → build → verify → emit），再增量补全。

## 3. 证据体检（bind）

```sh
python -B /skills/weekly-skill/scripts/kg.py bind --corpus /input --claims /app/work/claims.json
```

- `counts.verified / repaired / unverified` 一目了然；逐条看 `rows[*].diagnostics`、`suggested_source`、`suggested_paragraph`、`fuzzy_suggestion`、`repaired_from`。
- 对 `unverified`：回原文确认该引文是否真的存在，改 `paragraph_id` 或改引文；跨来源提示说明引文在另一篇论文里，不得把两篇论文的证据混用。
- 故意保留的错误演示（见 `assets/demo_claims.json`）：一条错段引文展示 `repaired`，一条伪造引文展示拒绝。

## 4. 构建（build）

```sh
python -B /skills/weekly-skill/scripts/kg.py build --corpus /input --claims /app/work/claims.json --out /app/output --case /input/case.json
```

- 写出 5 个文件（`graph.json`、`queries.json`、`nodes.csv`、`edges.csv`、`report.md`），并打印 `stats` 与 `files`；claims 的 `conflicts` 写入 `graph.json.source_conflicts`（`stats.source_conflicts`、`uncertainty.source_conflicts` 与 `report.md` 的 Source conflicts 小节同步列出），节点声明的 `aliases` 未在所引论文原文出现时记入 `dropped_aliases`。
- 被拒绝的节点/关系/合并都在 `graph.json` 的 `rejected`、`refused_merges`，原因与诊断可读；修正声明后重跑 `build`，不要手改输出文件。
- 增量更新：`--previous /app/work/graph.prev.json`（或上一轮输出目录里的 `graph.json`）会为同一实体/边保留原 `N###` / `E###` 编号，并写 `update` 变更记录（`kept`、`added`、`dropped` 等）。

## 5. 自检（verify）

```sh
python -B /skills/weekly-skill/scripts/kg.py verify --out /app/output --corpus /input --claims /app/work/claims.json
```

检查项：必需文件存在；`schema`；节点/边编号格式与唯一性；端点存在且无自环；`source_id` 属于语料来源；引文、段落编号、字符偏移齐全；边有 `claim_id` 且类型在 `relation_types` 内；统计一致；合并/不合并引用的编号存在；查询数与重算结果一致（`queries.json` 与图内一致，且 ≥3 个非 `error` 查询）；CSV 行与图一致；`report.md` 必要小节存在；给出 `corpus` 时比对语料摘要、重绑全部提及与边（偏移不符、未验证、跨来源记为错误）、同时重绑合并/不合并/缩略语展开/`not_established`、边 `condition_evidence` 与源冲突陈述 `source_conflicts[].statements` 的证据（计数见 `checks.rebind_evidence`，含 `source_conflict_evidence`；条件证据篡改记为 `condition_evidence_quote_unverified`，源冲突陈述篡改记为 `source_conflict_quote_unverified`）并重跑构建检查字节一致（`rebuild_identical`）。可加 `--case /input/case.json` 让语料加载与 `build --case` 完全一致。`ok: true` 才进入下一步；退出码 0/1。

## 6. 落盘结果（emit）

```sh
python -B /skills/weekly-skill/scripts/kg.py emit --out /app/output --case /input/case.json
```

- `--out` 默认 `/app/output`，`--case` 可省略：依次在输出目录、输出目录父目录、父目录下 `input/` 与 `/input` 查找 `case.json`，都找不到时以可读错误退出（退出码 2，不写空结果）；建议仍显式传 `--case /input/case.json`。
- 默认写到 `--out` 目录下 `result.json`（`--out` 默认 `/app/output`，即 `/app/output/result.json`），可用 `--dest` 改写；`--corpus`、`--claims` 可显式给定，省略时自动探测（`case.json` 同目录、其子目录或 `/input` 中含 `corpus-manifest.json`/`material.json` 的目录；`/app/work/claims.json` 或输出目录旁的 `work/claims.json`）。多个候选时按阶梯逐个验证，取第一个通过的结果。
- `emit` 先做自检再定状态：自检通过写 `status: completed`；`graph.json` 存在但自检报错写 `partial`（`status_detail.verification.errors` 给出原因与条数）；`graph.json` 缺失或损坏时仍写出带全部契约字段的诚实结果，`status: failed`、`graph: null`、各列表为空、失败原因写入 `uncertainty.items` 与 `change_record`，绝不编造节点或证据。`partial`/`failed` 也可先落盘供人工接管。验证依据记录在 `status_detail.verification.basis`：`full` = 语料与 claims 重建字节一致且全部检查通过；`without_rebuild` = claims 在 build 后被改动（或无法定位 claims）导致无法重建比对，但结构、引文、查询检查全部通过，`notes` 说明原因，状态仍为 `completed`；`failed` = 存在真实错误。`status_detail.verification` 还含 `corpus_checked`、`claims_checked`、`case_attached` 与 `notes`。
- 保留 `output_contract` 声明的全部字段（字段列表、字段字典或含 `fields`/`required_fields`/`properties` 的嵌套对象/JSON Schema，均展开为声明字段），先按 `FIELD_ALIASES` 精确映射（如 `input_id -> case_id`、`main_result -> graph`、`node_types -> entity_types`、`edge_types -> relation_types`），再做保守的整词匹配（如 `kg_summary -> stats`，记入 `_contract.fuzzy`）；无法映射的字段置 `null` 并列入 `_contract.unmapped`；`_contract.mapping` 列出每个声明字段对应的规范字段。
- 始终写入全部核心字段：`case_id`、`status`、`topic`、`schema`、`entity_types`、`relation_types`、`sources`、`nodes`、`aliases`、`edges`、`merges`、`non_merges`、`conflicts`、`source_conflicts`、`refused_merges`、`pending_merges`、`acronym_conflicts`、`cross_paper_candidates`、`not_established`、`uncertainty`、`rejected`、`queries`、`evidence`、`stats`、`limitations`、`report`、`artifacts`、`change_record`、`approach`。
- `conflicts` 是显式冲突列表（缩略语冲突 `ACR-*` + 每条 `keep_separate` 判定 + 源冲突 `decision: kept_unresolved`），`source_conflicts` 保留源冲突双方名称、`scope` 与逐条陈述（已验证引文带偏移，未验证只在 `claimed_quote`）；`aliases` 汇总带别名的节点；`uncertainty` 为结构化对象（`pending_merges`、`not_established`、`source_conflicts`、`cross_paper_candidates`、`refused_merges`、`rejected_claims`、`flags`，以及可读 `items` 与 `count`）；`status_detail` 记录状态、自检摘要与计数；`artifacts` 列出输出目录中除 `result.json` 自身外的文件与字节数。
- `case_id` 依次取 `case.json` 的 `case_id`、`id`、`slug` 或文件名主干。`evidence` 为 `EV###` 索引（节点提及、边、边条件证据 `condition_evidence`、合并/不合并/缩略语冲突、not_established、源冲突陈述，各带来源 DOI/标题/作者；未验证的引文只留 `claimed_quote`，不进入索引）。

## 7. 单独复算查询

```sh
python -B /skills/weekly-skill/scripts/kg.py query --out /app/output --spec '{"id": "qx", "type": "neighbors", "params": {"node": "N004", "direction": "both"}}'
```

`--spec` 可接文件或内联 JSON（对象或数组）。用于抽查证据链、条件证据、`ambiguous_ref` 候选或 `no_result` 是否合理。

## 8. 失败排查

| 现象 | 处置 |
| --- | --- |
| `kg.py` 退出码 2，`reading-kg error: ...` | 语料/输入错误（JSON 行列出错位置、缺文件、哈希不符等）；按信息修输入或换正确路径，不要跳过 |
| `verify` 返回 `ok: false` | 读 `errors` 列表定位：引文不符改 `claims.json`；查询数不足补查询；CSV/报告不一致重跑 `build`；`rebuild_mismatch` 说明输出被手改 |
| `unmapped` 非空 | 该 `output_contract` 字段暂无对应产物：确认拼写或别名，仍无法映射则在 `uncertainty` 与最终答复中说明 |
| 查询 `ambiguous_ref` | 表面词对应多个不同对象时的**正确**结果，附候选；不要为凑唯一答案强行合并 |
| 合并被 `conflicts_with_keep_separate` 拒绝 | 已有不合并锁；若确需合并，先删除或修改对应 `keep_separate` 判定并补足证据 |
| 合并进 `pending_merges` | 合格但未 `qualified: true`，或 `decision: ambiguous`；确认后再定夺 |
| 关系被 `unsupported_attribution` 拒绝 | 推断/共现不是原文陈述；删除该边或改为 `not_established` |
| `emit` 输出 `status: partial` | 图已生成但自检有错（`basis: failed`）：读 `status_detail.verification.errors`，修 `claims.json` 或重跑 `build` 后再 `verify`/`emit` |
| `basis: without_rebuild` | 结构、引文与查询已全部通过，只是 claims 在 build 后被改或找不到：想更严格就重跑 `build --claims` 再 `emit`；`notes` 已说明原因，可据此在答复中交代 |
| 边带 `condition_evidence_unverified` 或 `non_merges[].evidence_status: unverified` | 条件/不合并引文未在所指段落找到：按 `diagnostics` 与 `suggested_*` 回原文修正后重跑 `build`/`verify`；未修正时原引文只在 `claimed_quote`，不会进入证据索引 |
| `emit` 输出 `status: failed` | 没有可读的 `graph.json`：按 `uncertainty.items` 的原因先修语料或重跑 `build`，再 `emit`；已写出的 `result.json` 保留全部契约字段，可先作为诚实结果交付 |
| `emit` 报 `case.json was not found` | 传 `--case /input/case.json`，或把 `case.json` 放到输出目录、输出目录父目录、父目录下 `input/`；不会盲目写空结果 |
| 源冲突陈述引文未验证（`statement_unverified` / `source_conflict_quote_unverified`） | 按 `diagnostics` 与 `suggested_*` 回原文修正 `conflicts[].statements` 引文；未修正时该陈述只在 `claimed_quote`、不进入证据索引，其余已验证陈述不受影响 |
| `inspect` 出现 `auxiliary XML` warning | 语料目录里的原样 XML 副本仅用于核对：查看 `files.auxiliary` 的 `matched_paragraphs`/`text_mismatch_count`，以段落索引文本为准并在 `uncertainty` 说明差异；它不是第三篇来源 |

## 9. 自造示例与对照（仅自测）

```sh
python -B /skills/weekly-skill/scripts/kg.py demo --out /tmp/reading-kg-demo
python -B /skills/weekly-skill/scripts/kg.py compare --corpus /skills/weekly-skill/assets/demo_corpus --claims /skills/weekly-skill/assets/demo_claims.json --gold /skills/weekly-skill/assets/demo_gold.json --out /tmp/reading-kg-compare
```

`assets/` 全部是虚构示例（合成论文 S1/S2、演示 claims 与 gold 答案），用于验证流水线与对照朴素做法，不代表真实文献或官方评分。`assets/demo_result_excerpt.json` 是 `demo` 输出的裁剪示意（`example_only: true`、`synthetic: true`），仅用于展示接口与证据结构，不是官方案例结果。
